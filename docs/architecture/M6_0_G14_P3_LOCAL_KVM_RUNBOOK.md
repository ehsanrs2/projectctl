# G14-P3 local KVM synthetic pilot — staged operator runbook

## Scope and trust

Owner approved ordinary startup/shutdown of two existing Debian VMs, transient attachment of a new synthetic image, narrowly scoped sudo, no real data, trusted host and an observer outside the writer boundary. No VM creation, snapshot/revert, permanent VM XML edit, direct system disk writes, host mount/loop device, service or global policy modification. Normal VM boot/shutdown does write its own boot disk. The operator must ensure the selected guests are suitable for synthetic work and the writer has no host/libvirt credentials, observer credentials, or shared storage path. The host administrator/hypervisor/storage are TCB. Do not equate separate VMs or the host's own logs with independent administrative attestation.

This is a finite **conditional synthetic** trial. The actual writer action is ordinary-user creation of two known fixture files from precomputed synthetic seed bytes (not a real ProjectCTL run or writer transaction). Seed files are removed from the extra disk before the cut. The observer receives only a detached copy. Full v2/G4 exact-byte reference uses existing tests. No source admission, public CLI, verified epoch, assessment or custody claim. M6b NO_GO and R0b C_FAIL_CLOSED unchanged.

## Before execution

Review the exact PR head and successful general CI. Use a fresh checkout of that exact commit on the host and observer, and the same script on writer. Keep work and evidence local. Host/observer require Python >=3.12 and existing project dev dependencies; writer uses stdlib only. Use distro binaries, not Android SDK paths. User-local virtualenv installation, if needed, uses normal public package network; no system package install. If dependencies are absent, STOP and report. Check available disk space (runner requires 2 GiB free on each work/image filesystem; no full-disk clone). Reserve about 200 MiB plus user-local checkout/dependencies and normal VM boot overhead.

Host and observer, in the exact checked-out repo, example:
```bash
/usr/bin/python3 -m venv .venv-g14
.venv-g14/bin/python -m pip install -e '.[dev]'
```
If a compatible existing venv is available, reuse it without changing unrelated environments.

The runner requires an ordinary user and prompts through sudo only for its named commands. Do not run entire script with sudo. Do not bypass a STOP or rerun a partially completed phase.

## Stage A — host preparation (both guests off)

Use local VM names only, never commit VM identifiers. Run from pinned checkout:
```bash
export G14_WORK="$HOME/g14-p3-$(date +%Y%m%d-%H%M%S)"
export WRITER_VM='REPLACE_WITH_APPROVED_WRITER'
export OBSERVER_VM='REPLACE_WITH_APPROVED_OBSERVER'
.venv-g14/bin/python scripts/m6a_g14_p3_local_kvm.py --synthetic-only prepare "$G14_WORK" "$WRITER_VM" "$OBSERVER_VM"
```
The new source is a regular 64 MiB image in a unique directory below /var/lib/libvirt/images; no existing image touched. The host prepares expected DB/context/G4 hashes before any guest write. Keep PRECOMMIT_REFERENCE private. Observer must receive and retain this reference **before** the writer cut, in a location not writable by the writer; this does not authenticate the host or establish independence by itself.

## Stage B — writer guest

Boot both guests using virt-manager (normal boot, no snapshot). Record the precommit reference in observer before proceeding. On host:
```bash
.venv-g14/bin/python scripts/m6a_g14_p3_local_kvm.py --synthetic-only attach-writer "$G14_WORK"
```
This hotplugs only the new source image, live only. It refuses target conflicts and persistent shared filesystem/host device entries. On writer, as ordinary user, using serial_writer and fs_uuid from the reference:
```bash
/usr/bin/python3 scripts/m6a_g14_p3_local_kvm.py --synthetic-only writer WRITER_SERIAL FS_UUID
```
The extra disk is checked by unique virtio serial, 64 MiB whole disk, writable flag, no child or mounted filesystems and exact ext4 UUID. Never guess a /dev path. It mounts just this extra disk, creates files as ordinary writer, fsyncs, removes seed leaves and unmounts. Wait for G14_P3_WRITER_FILES_WRITTEN_AND_UNMOUNTED, then shut down writer normally via virt-manager. If mount/unmount fails, stop: retain the mountpoint, do not recursively delete, do not force shutdown as a substitute for clean unmount.

## Stage C — host capture

Writer must be shut off. On host:
```bash
.venv-g14/bin/python scripts/m6a_g14_p3_local_kvm.py --synthetic-only capture "$G14_WORK"
```
Checks new image inode/size/nlink, observed libvirt attachments and backing paths, and sudo lsof before and after the acquisition. An unresolved alias or ambiguous lsof stops. Restores ownership if necessary on that new file only, sets mode 0400 and deliberately old atime **before** the capture sample. Bounded O_NOATIME copy, pinned digest, clone-only debugfs, fixed directory membership and leaf link count, exact G4 hash and source sample. The host user/controller remains capable of changing the image; no continuous kernel writer embargo or hostile-host protection is claimed. Record SOURCE_SHA256.

## Stage D — writer restart contrast

Boot writer again without attaching any extra disk. On writer:
```bash
/usr/bin/python3 scripts/m6a_g14_p3_local_kvm.py --synthetic-only writer-absent WRITER_SERIAL
```
Expect G14_P3_RESTART_WRITER_DISK_ABSENT, then cleanly shut down writer again. This is a sampled restart visibility control, not proof against all host writers or escaped FDs.

## Stage E — observer verification

Observer must be running, writer off. On host:
```bash
.venv-g14/bin/python scripts/m6a_g14_p3_local_kvm.py --synthetic-only attach-observer "$G14_WORK"
```
Only clone is attached, live and read-only; source is never attached to observer. Observer uses its previously retained precommit reference, plus the source digest reported by controller, and its own ordinary-user compatible venv:
```bash
.venv-g14/bin/python scripts/m6a_g14_p3_local_kvm.py --synthetic-only observer OBSERVER_SERIAL FS_UUID DB_SHA256 CONTEXT_SHA256 G4_SHA256 SOURCE_SHA256
```
Checks readonly device identity, bounded exact raw bytes via dd on that extra device, clone-only ext4 extraction, exact G4 and original reference. No filesystem mount or SQLite open on source image. Expect G14_P3_OBSERVER_EXACT_G4_MATCH. Shut down observer normally.

## Stage F — host final observation

```bash
.venv-g14/bin/python scripts/m6a_g14_p3_local_kvm.py --synthetic-only finish "$G14_WORK"
```
Both guests must be off, attachments and open descriptors absent at sample, image and clone content checked. Final marker G14_P3_HOST_SAMPLES_EQUAL_BOTH_VMS_OFF is **host observation only**, not a verified observer receipt. Retain the private images and evidence until reviewed; no automatic deletion. Send only synthetic result markers and redacted errors to reviewer. No VM UUID, path, host fingerprint, user credential or real data on public GitHub.

## STOP / recovery

If a stage fails, do not bypass identity checks, select another disk manually, force detach, overwrite work state, use snapshot restore, or recursively remove directories. Record phase and redacted error. If attach succeeds but bookkeeping fails, the live attachment may still exist: verify in virt-manager, ensure guest cleanly unmounted the extra disk (if mounted), perform ordinary shutdown, and review attachment/FD state before any cleanup. No forced shutdown, arbitrary rm, or automatic retries. If ownership, permissions, AppArmor or lsof fail, review rather than weakening host policy. Final evidence is conditional on trusted-host closed-world assumptions and independently reviewed observer handling. Any missing proof -> NOT_QUALIFIED; no actual-source access.
