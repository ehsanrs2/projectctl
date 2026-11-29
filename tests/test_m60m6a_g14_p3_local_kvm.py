"""Pure controls and disposable ext4 parser smoke; never invoke real libvirt/sudo."""
import os
import shutil
import stat
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import m6a_g14_p3_local_kvm as lab
from test_m60m6a_g14_p1_image_bridge import _fixture_image


def test_vm_role_conflict_refused_before_any_vm_operation(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected VM observation")
    monkeypatch.setattr(lab, "state", forbidden)
    with pytest.raises(RuntimeError, match="VM_ROLES_MUST_DIFFER"):
        lab.prepare(tmp_path / "work", "same", "same")
    assert not (tmp_path / "work").exists()


def test_writer_and_observer_serial_role_refused_before_device_access(monkeypatch):
    monkeypatch.setattr(lab, "extra_disk", lambda *a: pytest.fail("unexpected device"))
    with pytest.raises(RuntimeError, match="WRITER_SERIAL_REQUIRED"):
        lab.writer("g14o0123456789ab", "bad")
    with pytest.raises(RuntimeError, match="OBSERVER_SERIAL_REQUIRED"):
        lab.observer("g14w0123456789ab", "bad", "", "", "", "")


def test_attachment_scan_rejects_same_inode_alias(tmp_path, monkeypatch):
    image = tmp_path / "source.raw"
    with image.open("xb") as f:
        f.truncate(lab.SIZE)
    alias = tmp_path / "alias.raw"
    alias.symlink_to(image)
    x = ET.Element("domain")
    devices = ET.SubElement(x, "devices")
    disk = ET.SubElement(devices, "disk")
    ET.SubElement(disk, "source", file=str(alias))
    monkeypatch.setattr(lab, "virsh", lambda *args: "fixture-vm")
    monkeypatch.setattr(lab, "xml", lambda *args: x)
    with pytest.raises(RuntimeError, match="IMAGE_ALIAS_ATTACHED"):
        lab.no_attachments(image)


def test_unresolved_disk_alias_fails_closed(tmp_path, monkeypatch):
    image = tmp_path / "source.raw"
    with image.open("xb") as f:
        f.truncate(lab.SIZE)
    x = ET.fromstring('<domain><devices><disk><source file="/nonexistent-g14-test"/></disk></devices></domain>')
    monkeypatch.setattr(lab, "virsh", lambda *args: "fixture-vm")
    monkeypatch.setattr(lab, "xml", lambda *args: x)
    with pytest.raises(RuntimeError, match="CONFIGURED_DISK_ALIAS_UNRESOLVED"):
        lab.no_attachments(image)


@pytest.mark.skipif(
    os.geteuid() == 0 or not hasattr(os, "O_NOATIME")
    or not all(shutil.which(x, path=lab.TOOLS) for x in ("mke2fs", "debugfs")),
    reason="G14 P3 synthetic ext4 tools / ordinary user required",
)
def test_exact_clone_membership_on_generated_fixture(tmp_path):
    image, _, *_ = _fixture_image(tmp_path)
    clone = tmp_path / "clone.raw"
    shutil.copyfile(image, clone)
    clone.chmod(0o600)
    lab.check_clone_membership(clone)
    # A disposable clone only. Unexpected leaf must refuse.
    lab.run(["/usr/sbin/debugfs", "-w", "-R", "mkdir /fixture/unexpected", clone])
    with pytest.raises(RuntimeError, match="IMAGE_MEMBERSHIP_MISMATCH"):
        lab.check_clone_membership(clone)
