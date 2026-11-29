#!/usr/bin/env python3
"""G14-P3 staged, operator-initiated synthetic KVM experiment.

Run as an ordinary user; sudo only for named libvirt operations, the new
image directory, and guest mount/read of the uniquely identified extra disk.
No system disk selection, snapshot operation, VM creation, or real data.
Host administrator remains trusted; this is not an independent attestation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

SIZE = 64 * 1024 * 1024
TOOLS = "/usr/sbin:/usr/bin:/sbin:/bin"
REPO = Path(__file__).resolve().parents[1]
ACK = "--synthetic-only"
LEAVES = ("state.sqlite", "context-manifest.json")
ENV = dict(os.environ, PATH=TOOLS, LC_ALL="C")
VIRSH = "/usr/bin/virsh"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def run(args, *, sudo=False, timeout=60, binary=False):
    p = subprocess.run(
        (["/usr/bin/sudo", "--"] if sudo else []) + [str(x) for x in args],
        env=ENV, capture_output=True, timeout=timeout, check=False,
    )
    require(p.returncode == 0, "COMMAND_FAILED: " + str(args[0]) +
            ": " + p.stderr.decode("utf-8", "replace")[-600:])
    return p.stdout if binary else p.stdout.decode("utf-8", "strict").strip()


def virsh(*args, write=False):
    return run([VIRSH, "-c", "qemu:///system"] +
               ([] if write else ["-r"]) + list(args), sudo=write)


def helpers():
    # Only existing synthetic fixture/diagnostic implementations.
    sys.path[:0] = [str(REPO), str(REPO / "tests")]
    from scripts import m6a_g14_h2_preflight as p0
    from test_m60bdiag_detached_input_gate import _source
    from test_m60m6a_g10_d1_wal_bridge import _preview
    from test_m60m6a_g14_p1_image_bridge import _extract_clone, _copy_fixture_image
    return p0, _source, _preview, _extract_clone, _copy_fixture_image


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def xml(vm, inactive=False):
    return ET.fromstring(virsh("dumpxml", vm, *(["--inactive"] if inactive else [])))


def state(vm):
    return virsh("domstate", vm)


def identity(vm):
    return virsh("domuuid", vm)


def check_guest(vm, expected=None):
    if expected is not None:
        require(identity(vm) == expected, "VM_IDENTITY_CHANGED")
    x = xml(vm, True)
    require(not x.findall("./devices/filesystem"), "SHARED_FILESYSTEM_PRESENT")
    require(not x.findall("./devices/hostdev"), "HOST_DEVICE_PRESENT")
    disks = x.findall("./devices/disk")
    require(len([d for d in disks if d.get("device") == "disk"]) == 1,
            "UNEXPECTED_PERSISTENT_DISK_LAYOUT")
    for d in disks:
        t = d.find("target")
        require(t is not None and t.get("dev") != "vdz", "VDZ_ALREADY_USED")


def load(work):
    require(work.is_dir() and not work.is_symlink() and
            work.stat().st_uid == os.geteuid() and
            stat.S_IMODE(work.stat().st_mode) == 0o700, "INVALID_PRIVATE_WORK")
    d = json.loads((work / "state.json").read_text())
    require(re.fullmatch(r"[a-f0-9]{12}", d["token"]) is not None, "BAD_TOKEN")
    root = Path("/var/lib/libvirt/images") / ("projectctl-g14-" + d["token"])
    require(root.is_dir() and not root.is_symlink() and
            root.stat().st_uid == os.geteuid(), "BAD_IMAGE_DIRECTORY")
    require(d["writer"] != d["observer"], "VM_ROLES_MUST_DIFFER")
    for role in ("writer", "observer"):
        check_guest(d[role], d[role + "_uuid"])
    return d, root


def save(work, data):
    tmp = work / "state.next"
    with tmp.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2)
    os.replace(tmp, work / "state.json")


def image_id(path):
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and
            s.st_size == SIZE, "UNEXPECTED_IMAGE")
    return [s.st_dev, s.st_ino]


def no_attachments(path):
    wanted = image_id(path)
    for vm in virsh("list", "--all", "--name").splitlines():
        if not vm:
            continue
        for inactive in (True, False):
            for src in xml(vm, inactive).findall("./devices/disk//source"):
                f = src.get("file") or src.get("dev")
                if not f:
                    continue
                require(os.path.abspath(f) != str(path), "IMAGE_STILL_ATTACHED")
                try:
                    s = os.stat(f)
                except OSError as exc:
                    raise RuntimeError("CONFIGURED_DISK_ALIAS_UNRESOLVED") from exc
                require([s.st_dev, s.st_ino] != wanted, "IMAGE_ALIAS_ATTACHED")


def no_open(path):
    # Snapshot diagnostic only, never called a continuous witness.
    p = subprocess.run(["/usr/bin/sudo", "--", "/usr/bin/lsof", "-t",
                        "--", str(path)], env=ENV, capture_output=True,
                       timeout=30, check=False)
    require(p.returncode == 1 and not p.stdout and not p.stderr,
            "OPEN_FD_OR_LSOF_UNCERTAINTY")


def reference(work, d):
    return json.loads((work / "reference.json").read_text())


def prepare(work, writer, observer):
    require(writer != observer, "VM_ROLES_MUST_DIFFER")
    for vm in (writer, observer):
        require(state(vm) == "shut off", "BOTH_VMS_MUST_BE_OFF")
        check_guest(vm)
    for tool in (VIRSH, "/usr/sbin/mke2fs", "/usr/sbin/debugfs", "/usr/bin/lsof"):
        require(os.access(tool, os.X_OK), "SYSTEM_TOOL_MISSING: " + tool)
    require(shutil.disk_usage("/var/lib/libvirt/images").free >= 2 * 1024**3,
            "INSUFFICIENT_IMAGE_STORAGE")
    require(shutil.disk_usage(work.parent).free >= 2 * 1024**3,
            "INSUFFICIENT_WORK_STORAGE")
    p0, fixture, preview, _, _ = helpers()
    work.mkdir(mode=0o700)
    token = uuid.uuid4().hex[:12]
    root = Path("/var/lib/libvirt/images") / ("projectctl-g14-" + token)
    require(not root.exists(), "IMAGE_DIRECTORY_ALREADY_EXISTS")
    print("PRIVATE_WORK=" + str(work), flush=True)
    print("NEW_IMAGE_DIRECTORY=" + str(root), flush=True)
    run(["/usr/bin/mkdir", "-m", "0711", "--", root], sudo=True)
    run(["/usr/bin/chown", f"{os.geteuid()}:{os.getegid()}", "--", root], sudo=True)
    d = {"token": token, "writer": writer, "observer": observer,
         "writer_uuid": identity(writer), "observer_uuid": identity(observer),
         "fs_uuid": str(uuid.uuid4()), "phase": "PREPARING"}
    save(work, d)

    generated = fixture(work / "generated")
    db = (generated / ".projectctl/state.sqlite").read_bytes()
    context = next((generated / ".projectctl/runs").glob("*/context-manifest.json")).read_bytes()
    require(db[18:20] == b"\x01\x01", "NOT_ROLLBACK_FIXTURE")
    expected = preview(db, context)[0]
    tree = work / "tree"
    (tree / "seed").mkdir(parents=True)
    (tree / "fixture").mkdir()
    for name, raw in zip(LEAVES, (db, context)):
        (tree / "seed" / name).write_bytes(raw)
        (tree / "seed" / name).chmod(0o644)
    image = root / "source.raw"
    with image.open("xb") as f:
        f.truncate(SIZE)
    image.chmod(0o600)
    run(["/usr/sbin/mke2fs", "-q", "-t", "ext4", "-F",
         "-U", d["fs_uuid"], "-d", tree, image])
    d["image_id"] = image_id(image)
    d["phase"] = "PREPARED"
    ref = {"serial_writer": "g14w" + token, "serial_observer": "g14o" + token,
           "fs_uuid": d["fs_uuid"], "db_sha256": sha(db),
           "context_sha256": sha(context), "g4_sha256": sha(expected)}
    (work / "reference.json").write_text(json.dumps(ref, sort_keys=True))
    save(work, d)
    print("G14_P3_PREPARED")
    print("PRECOMMIT_REFERENCE=" + json.dumps(ref, sort_keys=True))


def attach(work, role):
    d, root = load(work)
    phase = "PREPARED" if role == "writer" else "CAPTURED"
    require(d["phase"] == phase, "WRONG_PHASE")
    vm = d[role]
    require(state(vm) == "running", "TARGET_VM_MUST_BE_RUNNING")
    if role == "observer":
        require(state(d["writer"]) == "shut off", "WRITER_NOT_OFF")
    path = root / ("source.raw" if role == "writer" else "copy/clone.raw")
    require(image_id(path) == d["image_id" if role == "writer" else "clone_id"],
            "IMAGE_ID_CHANGED")
    no_attachments(path)
    no_open(path)
    x = xml(vm)
    require(not x.findall("./devices/filesystem") and not x.findall("./devices/hostdev"),
            "ACTIVE_UNEXPECTED_SHARING")
    require(not any(t.get("dev") == "vdz" for t in x.findall("./devices/disk/target")),
            "ACTIVE_VDZ_CONFLICT")
    disk = ET.Element("disk", type="file", device="disk")
    ET.SubElement(disk, "driver", name="qemu", type="raw", cache="none")
    ET.SubElement(disk, "source", file=str(path))
    ET.SubElement(disk, "target", dev="vdz", bus="virtio")
    ET.SubElement(disk, "serial").text = reference(work, d)["serial_" + role]
    if role == "observer":
        ET.SubElement(disk, "readonly")
    spec = work / (role + "-attach.xml")
    spec.write_text(ET.tostring(disk, encoding="unicode"))
    # Live-only: no persistent XML modifications. Shutdown removes attachment.
    virsh("attach-device", vm, str(spec), "--live", write=True)
    active = xml(vm)
    matches = [z for z in active.findall("./devices/disk") if
               z.findtext("serial") == reference(work, d)["serial_" + role]]
    require(len(matches) == 1 and matches[0].find("source").get("file") == str(path),
            "ATTACH_VERIFICATION_FAILED")
    require((matches[0].find("readonly") is not None) == (role == "observer"),
            "ATTACH_MODE_MISMATCH")
    d["phase"] = role.upper() + "_ATTACHED"
    save(work, d)
    print("G14_P3_" + d["phase"])


def check_clone_membership(clone):
    # Parse only the disposable clone, not the source. debugfs -R ls -p
    # returns /inode/mode/uid/gid/name/size/ records.
    for directory, expected in (
        ("/", {".": "04", "..": "04", "lost+found": "04", "fixture": "04"}),
        ("/fixture", {".": "04", "..": "04", LEAVES[0]: "10", LEAVES[1]: "10"}),
    ):
        listing = run(["/usr/sbin/debugfs", "-R", "ls -p " + directory, clone])
        seen = {}
        for line in listing.splitlines():
            if not line.strip():
                continue
            fields = line.split("/")
            require(len(fields) == 8 and fields[0] == fields[-1] == "",
                    "UNEXPECTED_DEBUGFS_LISTING")
            name, mode = fields[5], fields[2]
            require(name not in seen and re.fullmatch(r"[0-7]{6}", mode),
                    "UNEXPECTED_DIRECTORY_ENTRY")
            seen[name] = mode[:2]
        require(seen == expected, "IMAGE_MEMBERSHIP_MISMATCH")
    for name in LEAVES:
        output = run(["/usr/sbin/debugfs", "-R", "stat /fixture/" + name, clone])
        require(re.search(r"\bLinks:\s+1\b", output), "LEAF_LINK_COUNT_MISMATCH")


def writer_absent(serial):
    require(re.fullmatch(r"g14w[a-f0-9]{12}", serial), "BAD_WRITER_SERIAL")
    require(not os.path.lexists("/dev/disk/by-id/virtio-" + serial),
            "WRITER_DISK_STILL_VISIBLE")
    info = json.loads(run(["/usr/bin/lsblk", "-J", "-o", "SERIAL"]))
    def walk(nodes):
        for node in nodes:
            require(node.get("serial") != serial, "WRITER_SERIAL_STILL_VISIBLE")
            walk(node.get("children", []))
    walk(info["blockdevices"])
    print("G14_P3_RESTART_WRITER_DISK_ABSENT")


def capture(work):
    d, root = load(work)
    require(d["phase"] == "WRITER_ATTACHED", "WRONG_PHASE")
    require(state(d["writer"]) == "shut off", "WRITER_NOT_OFF")
    image = root / "source.raw"
    require(image_id(image) == d["image_id"], "SOURCE_ID_CHANGED")
    no_attachments(image)
    no_open(image)
    # Libvirt may have changed ownership for QEMU. Restore only this new file.
    if image.stat().st_uid != os.geteuid() or image.stat().st_gid != os.getegid():
        run(["/usr/bin/chown", f"{os.geteuid()}:{os.getegid()}", "--", image], sudo=True)
    image.chmod(0o400)
    # Old atime is a pre-cut challenge, not an unexplained capture mutation.
    os.utime(image, ns=(1_500_000_000_000_000_000, image.stat().st_mtime_ns))
    p0, _, preview, extract, copy = helpers()
    before = p0.image_sample(image)
    clone = copy(image, root / "copy", before["sha256"])
    check_clone_membership(clone)
    db, context = extract(clone)
    ref = reference(work, d)
    require([sha(db), sha(context), sha(preview(db, context)[0])] ==
            [ref["db_sha256"], ref["context_sha256"], ref["g4_sha256"]],
            "PRECOMMIT_MISMATCH")
    require(p0.image_sample(image) == before, "SOURCE_SAMPLE_CHANGED")
    no_open(image)
    no_attachments(image)
    # Only the clone will be attached to observer. Permit libvirt traversal.
    for name in LEAVES:
        (clone.parent / name).chmod(0o600)
    clone.parent.chmod(0o711)
    clone.chmod(0o400)
    d["clone_id"] = image_id(clone)
    d["source_sample"] = before
    d["phase"] = "CAPTURED"
    save(work, d)
    print("G14_P3_CAPTURED_G4_MATCH_SOURCE_SAMPLE_EQUAL")
    print("SOURCE_SHA256=" + before["sha256"])


def extra_disk(serial, fs_uuid, readonly):
    require(re.fullmatch(r"g14[wo][a-f0-9]{12}", serial), "BAD_SERIAL")
    require(str(uuid.UUID(fs_uuid)) == fs_uuid, "BAD_FS_UUID")
    link = Path("/dev/disk/by-id") / ("virtio-" + serial)
    require(link.is_symlink(), "EXTRA_DISK_SERIAL_NOT_PRESENT")
    disk = link.resolve(strict=True)
    require(re.fullmatch(r"/dev/vd[a-z]+", str(disk)), "UNEXPECTED_DEVICE_TYPE")
    # QEMU target vdz need not become guest kernel name vdz. The exact
    # unique serial, filesystem UUID, size and whole-disk checks are required.
    require(disk.name != "vda" and stat.S_ISBLK(disk.stat().st_mode),
            "SYSTEM_OR_NONBLOCK_DEVICE_REFUSED")
    info = json.loads(run(["/usr/bin/lsblk", "-b", "-J", "-o",
        "PATH,TYPE,SIZE,RO,SERIAL,FSTYPE,UUID,MOUNTPOINTS", disk]))
    devices = info["blockdevices"]
    require(len(devices) == 1, "UNEXPECTED_DEVICE_TREE")
    x = devices[0]
    require(x["path"] == str(disk) and x["type"] == "disk" and
            int(x["size"]) == SIZE and bool(int(x["ro"])) == readonly and
            x["serial"] == serial and not x.get("children") and
            not any(x.get("mountpoints") or []), "EXTRA_DISK_NOT_ISOLATED")
    # Probe only the already verified sacrificial extra block device.
    require(run(["/usr/sbin/blkid", "-s", "TYPE", "-o", "value", disk], sudo=True) == "ext4",
            "NOT_EXT4")
    require(run(["/usr/sbin/blkid", "-s", "UUID", "-o", "value", disk], sudo=True) == fs_uuid,
            "FILESYSTEM_UUID_MISMATCH")
    return disk


def writer(serial, fs_uuid):
    require(serial.startswith("g14w"), "WRITER_SERIAL_REQUIRED")
    disk = extra_disk(serial, fs_uuid, False)
    # Never recursively clean a mountpoint: if umount fails, retain it and
    # STOP so the operator can safely recover rather than deleting contents.
    mount = Path(tempfile.mkdtemp(prefix="g14-writer-"))
    mounted = False
    try:
        run(["/usr/bin/mount", "-t", "ext4", "-o", "nodev,nosuid,noexec", disk, mount],
            sudo=True)
        mounted = True
        require(run(["/usr/bin/findmnt", "-n", "-o", "SOURCE", "--mountpoint", mount])
                == str(disk), "MOUNT_IDENTITY_MISMATCH")
        seed, target = mount / "seed", mount / "fixture"
        require(seed.is_dir() and target.is_dir() and
                not seed.is_symlink() and not target.is_symlink(), "BAD_FIXTURE_TREE")
        require(set(z.name for z in seed.iterdir()) == set(LEAVES) and
                not list(target.iterdir()), "UNEXPECTED_FIXTURE_MEMBERSHIP")
        run(["/usr/bin/chown", f"{os.geteuid()}:{os.getegid()}", "--", target], sudo=True)
        for name in LEAVES:
            src = seed / name
            s = src.lstat()
            require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and
                    0 < s.st_size <= (16 if name == LEAVES[0] else 2) * 1024**2,
                    "BAD_SEED_LEAF")
            with (target / name).open("xb") as f:
                f.write(src.read_bytes())
                f.flush()
                os.fsync(f.fileno())
        # Remove only the two known synthetic seed leaves and empty directory.
        run(["/usr/bin/rm", "--", *(seed / name for name in LEAVES)], sudo=True)
        run(["/usr/bin/rmdir", "--", seed], sudo=True)
        run(["/usr/bin/sync", "-f", target])
    finally:
        if mounted:
            run(["/usr/bin/umount", "--", mount], sudo=True)
        mount.rmdir()  # empty only, never recursive
    print("G14_P3_WRITER_FILES_WRITTEN_AND_UNMOUNTED")

def observer(serial, fs_uuid, db_sha, ctx_sha, g4_sha, image_sha):
    require(serial.startswith("g14o"), "OBSERVER_SERIAL_REQUIRED")
    for value in (db_sha, ctx_sha, g4_sha, image_sha):
        require(re.fullmatch(r"[a-f0-9]{64}", value), "INVALID_REFERENCE")
    disk = extra_disk(serial, fs_uuid, True)
    p0, _, preview, extract, _ = helpers()
    with tempfile.TemporaryDirectory(prefix="g14-observer-") as directory:
        work = Path(directory)
        raw = run(["/usr/bin/dd", "if=" + str(disk), "bs=1048576",
                   "count=64", "iflag=fullblock", "status=none"],
                  sudo=True, binary=True, timeout=60)
        require(len(raw) == SIZE and sha(raw) == image_sha, "OBSERVER_IMAGE_MISMATCH")
        clone = work / "clone.raw"
        clone.write_bytes(raw)
        check_clone_membership(clone)
        db, context = extract(clone)
        require([sha(db), sha(context), sha(preview(db, context)[0])] ==
                [db_sha, ctx_sha, g4_sha], "OBSERVER_PRECOMMIT_MISMATCH")
    print("G14_P3_OBSERVER_EXACT_G4_MATCH")
    print("INDEPENDENT_ADMINISTRATION_AND_CONTINUOUS_NONMUTATION_NOT_ATTESTED")


def finish(work):
    d, root = load(work)
    require(d["phase"] == "OBSERVER_ATTACHED", "WRONG_PHASE")
    require(all(state(d[r]) == "shut off" for r in ("writer", "observer")), "BOTH_VMS_MUST_BE_OFF")
    image = root / "source.raw"
    clone = root / "copy/clone.raw"
    require(image_id(image) == d["image_id"] and image_id(clone) == d["clone_id"],
            "IMAGE_ID_CHANGED")
    for path in (image, clone):
        no_attachments(path)
        no_open(path)
    p0, *_ = helpers()
    require(p0.image_sample(image) == d["source_sample"], "FINAL_SOURCE_SAMPLE_CHANGED")
    require(p0.image_sample(clone)["sha256"] == d["source_sample"]["sha256"],
            "FINAL_CLONE_BYTES_CHANGED")
    d["phase"] = "FINISHED_RETAINED"
    save(work, d)
    print("G14_P3_HOST_SAMPLES_EQUAL_BOTH_VMS_OFF")
    print("SOURCE_NOT_ADMITTED; RETAINED_FOR_MANUAL_REVIEW; NO_AUTOMATIC_CLEANUP")


def main():
    require(os.getuid() == os.geteuid() != 0, "ORDINARY_USER_REQUIRED")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(ACK, action="store_true", required=True)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("work", type=Path)
    p.add_argument("writer")
    p.add_argument("observer")
    for name in ("attach-writer", "capture", "attach-observer", "finish"):
        sub.add_parser(name).add_argument("work", type=Path)
    sub.add_parser("writer-absent").add_argument("serial")
    for name in ("writer", "observer"):
        p = sub.add_parser(name)
        p.add_argument("serial")
        p.add_argument("fs_uuid")
        if name == "observer":
            for arg in ("db_sha", "ctx_sha", "g4_sha", "image_sha"):
                p.add_argument(arg)
    a = ap.parse_args()
    if hasattr(a, "work"):
        a.work = a.work.absolute()
    if a.command == "prepare":
        prepare(a.work, a.writer, a.observer)
    elif a.command.startswith("attach-"):
        attach(a.work, a.command.split("-")[1])
    elif a.command == "capture":
        capture(a.work)
    elif a.command == "finish":
        finish(a.work)
    elif a.command == "writer":
        writer(a.serial, a.fs_uuid)
    elif a.command == "writer-absent":
        writer_absent(a.serial)
    else:
        observer(a.serial, a.fs_uuid, a.db_sha, a.ctx_sha, a.g4_sha, a.image_sha)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("G14_P3_STOP: " + str(exc), file=sys.stderr)
        sys.exit(2)
