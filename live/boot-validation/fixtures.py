#!/usr/bin/env python3
"""Build the 24.04 live boot-validation disk fixtures.

This script does not build or boot the 26.04 installer image.
It prints the exact byte size and SHA-256 of every fixture it writes.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SIZE_511_MIB = 535822336
SIZE_512_MIB = 536870912
SIZE_513_MIB = 537919488
SECTOR = 512

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "dist" / "boot-validation" / "fixtures"


class FixtureError(Exception):
    pass


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_blank(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as handle:
        handle.truncate(size)
    actual = path.stat().st_size
    if actual != size:
        raise FixtureError("{} size {} != {}".format(path, actual, size))
    return actual


def run(args, input_text=None):
    proc = subprocess.run(
        args,
        input=input_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise FixtureError(
            "{} failed ({}): {}".format(
                " ".join(args),
                proc.returncode,
                (proc.stderr or proc.stdout or "")[-500:],
            )
        )
    return proc


def require_tool(name):
    if shutil.which(name) is None:
        raise FixtureError("missing tool: {}".format(name))


def partition_gpt(path):
    require_tool("sfdisk")
    sectors = path.stat().st_size // SECTOR
    # Leave the GPT backup at the end. One Linux partition, nothing mounted.
    run(
        ["sfdisk", "--quiet", str(path)],
        input_text=(
            "label: gpt\n"
            "unit: sectors\n"
            "start=2048, size={}, type=linux, name=data\n".format(sectors - 4096)
        ),
    )


def format_sanconf(path):
    require_tool("mkfs.ext4")
    run(["mkfs.ext4", "-F", "-L", "SANCONF", "-q", str(path)])


def mount_image(path, mountpoint):
    mountpoint.mkdir(parents=True, exist_ok=True)
    run(["mount", "-o", "loop", str(path), str(mountpoint)])


def umount_image(mountpoint):
    subprocess.run(["umount", str(mountpoint)], check=False, capture_output=True)


def write_valid_sanconf(path, serial):
    format_sanconf(path)
    mountpoint = path.parent / (path.stem + ".mnt")
    try:
        mount_image(path, mountpoint)
        chosen = {
            "version": 2,
            "conf": {
                "id": "/dev/disk/by-id/virtio-" + serial,
                "wwn": "",
                "serial": serial,
                "size": path.stat().st_size,
                "block_size": 512,
            },
            "data": None,
        }
        (mountpoint / "chosen.json").write_text(
            json.dumps(chosen, indent=2) + "\n", encoding="utf-8"
        )
    finally:
        umount_image(mountpoint)
        if mountpoint.exists():
            mountpoint.rmdir()


def write_unlabeled_ext4(path):
    require_tool("mkfs.ext4")
    run(["mkfs.ext4", "-F", "-q", str(path)])


def write_invalid_sanconf(path, kind, serial):
    format_sanconf(path)
    mountpoint = path.parent / (path.stem + ".mnt")
    try:
        mount_image(path, mountpoint)
        chosen = {
            "version": 2,
            "conf": {
                "id": "/dev/disk/by-id/virtio-" + serial,
                "wwn": "",
                "serial": serial,
                "size": path.stat().st_size,
                "block_size": 512,
            },
            "data": None,
        }
        if kind == "truncated-chosen":
            (mountpoint / "chosen.json").write_text("{", encoding="utf-8")
        elif kind == "version-1":
            chosen["version"] = 1
            (mountpoint / "chosen.json").write_text(
                json.dumps(chosen, indent=2) + "\n", encoding="utf-8"
            )
        elif kind == "serial-mismatch":
            chosen["conf"]["serial"] = "not-" + serial
            (mountpoint / "chosen.json").write_text(
                json.dumps(chosen, indent=2) + "\n", encoding="utf-8"
            )
        elif kind == "invalid-exports":
            (mountpoint / "chosen.json").write_text(
                json.dumps(chosen, indent=2) + "\n", encoding="utf-8"
            )
            (mountpoint / "exports.json").write_text("{", encoding="utf-8")
        else:
            raise FixtureError("unknown invalid SANCONF kind: {}".format(kind))
    finally:
        umount_image(mountpoint)
        if mountpoint.exists():
            mountpoint.rmdir()


RESTORE_WITNESS = b"OPENSAN-WITNESS-RESTORE-2026\n"
RESTORE_INITIATOR = "iqn.2026-12.local.san:validator"
RESTORE_TARGET = "iqn.2026-11.local.san:disk0"
RESTORE_CHAP_USER = "init1"
RESTORE_ADMIN_IFACE = os.environ.get("SAN_RESTORE_ADMIN_IFACE", "ens3")
RESTORE_STORAGE_IFACE = os.environ.get("SAN_RESTORE_STORAGE_IFACE", "ens4")
RESTORE_ADMIN_ADDR = "192.168.10.10/24"
RESTORE_STORAGE_ADDR = "10.1.0.10/24"


def losetup_image(path):
    require_tool("losetup")
    proc = run(["losetup", "--find", "--show", str(path)])
    return proc.stdout.strip()


def write_restore_data(path, serial):
    """Le disque restore-data est préparé dans l'invité : l'hôte n'a pas device-mapper."""
    return {
        "id": "/dev/disk/by-id/dm-name-sanvg-sanlv",
        "wwn": "",
        "serial": "",
        "size": None,
        "block_size": 512,
        "pv": "/dev/disk/by-id/virtio-" + serial,
        "prepared": False,
    }


def write_restore_sanconf(path, serial, volume, chap_secret, admin_iface=None, storage_iface=None):
    format_sanconf(path)
    mountpoint = path.parent / (path.stem + ".mnt")
    admin_iface = admin_iface or RESTORE_ADMIN_IFACE
    storage_iface = storage_iface or RESTORE_STORAGE_IFACE
    try:
        mount_image(path, mountpoint)
        chosen = {
            "version": 2,
            "conf": {
                "id": "/dev/disk/by-id/virtio-" + serial,
                "wwn": "",
                "serial": serial,
                "size": path.stat().st_size,
                "block_size": 512,
            },
            "data": None,
        }
        network = {
            "admin": {"iface": admin_iface, "address": RESTORE_ADMIN_ADDR},
            "storage": {"iface": storage_iface, "address": RESTORE_STORAGE_ADDR, "mtu": 1500},
            "storages": [{
                "iface": storage_iface,
                "address": RESTORE_STORAGE_ADDR,
                "mtu": 1500,
            }],
        }
        exports = {
            "version": 1,
            "network": network,
            "targets": [{
                "iqn": RESTORE_TARGET,
                "lun": 0,
                "portal": {"address": "10.1.0.10", "port": 3260},
                "volume": {
                    "id": volume["id"],
                    "wwn": volume.get("wwn") or "",
                    "serial": volume.get("serial") or "",
                    "size": volume.get("size"),
                    "block_size": volume.get("block_size") or 512,
                },
                "acls": [{
                    "initiator": RESTORE_INITIATOR,
                    "chap_user": RESTORE_CHAP_USER,
                    "chap_secret_ref": "{}:{}".format(RESTORE_TARGET, RESTORE_INITIATOR),
                }],
            }],
        }
        secrets = {
            "{}:{}".format(RESTORE_TARGET, RESTORE_INITIATOR): chap_secret,
        }
        (mountpoint / "chosen.json").write_text(json.dumps(chosen, indent=2) + "\n", encoding="utf-8")
        (mountpoint / "exports.json").write_text(json.dumps(exports, indent=2) + "\n", encoding="utf-8")
        (mountpoint / "secrets.json").write_text(json.dumps(secrets, indent=2) + "\n", encoding="utf-8")
        os.chmod(mountpoint / "secrets.json", 0o600)
        (mountpoint / "raid.json").write_text(
            json.dumps({"version": 1, "arrays": []}, indent=2) + "\n", encoding="utf-8"
        )
        (mountpoint / "lvm.json").write_text(json.dumps({
            "version": 1,
            "groups": [{
                "name": "sanvg",
                "pvs": [volume["pv"]],
                "lvs": ["sanlv"],
            }],
        }, indent=2) + "\n", encoding="utf-8")
    finally:
        umount_image(mountpoint)
        if mountpoint.exists():
            mountpoint.rmdir()


def format_first_partition(path):
    require_tool("losetup")
    require_tool("mkfs.ext4")
    proc = run(["losetup", "--find", "--show", "--partscan", str(path)])
    loop = proc.stdout.strip()
    try:
        part = loop + "p1"
        deadline = time.time() + 5
        while time.time() < deadline and not Path(part).exists():
            subprocess.run(["partx", "-a", loop], check=False, capture_output=True)
            time.sleep(0.2)
        if not Path(part).exists():
            raise FixtureError("partition device missing: {}".format(part))
        run(["mkfs.ext4", "-F", "-L", "SANMOUNT", "-q", part])
    finally:
        subprocess.run(["losetup", "-d", loop], check=False, capture_output=True)


def record(name, path, extra):
    size = path.stat().st_size
    digest = sha256_file(path)
    item = {
        "name": name,
        "path": str(path),
        "bytes": size,
        "sha256": digest,
    }
    item.update(extra)
    print("{name} bytes={bytes} sha256={sha256}".format(**item))
    return item


def build(out_dir):
    if os.geteuid() != 0:
        raise FixtureError("fixture builder needs root to format and mount images")
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    fixtures = []

    blank_specs = (
        ("blank-511", SIZE_511_MIB, "blank511"),
        ("blank-512", SIZE_512_MIB, "blank512"),
        ("blank-513", SIZE_513_MIB, "blank513"),
    )
    for name, size, serial in blank_specs:
        path = out_dir / (name + ".raw")
        write_blank(path, size)
        fixtures.append(record(name, path, {
            "kind": "blank",
            "serial": serial,
            "expected_bytes": size,
        }))

    gpt_path = out_dir / "gpt-513.raw"
    write_blank(gpt_path, SIZE_513_MIB)
    partition_gpt(gpt_path)
    fixtures.append(record("gpt-513", gpt_path, {
        "kind": "gpt",
        "serial": "gpt513",
        "expected_bytes": SIZE_513_MIB,
        "mounted": False,
    }))

    mounted_path = out_dir / "mounted-513.raw"
    write_blank(mounted_path, SIZE_513_MIB)
    partition_gpt(mounted_path)
    format_first_partition(mounted_path)
    fixtures.append(record("mounted-513", mounted_path, {
        "kind": "mounted",
        "serial": "mount513",
        "expected_bytes": SIZE_513_MIB,
        "guest_mount": "/mnt/san-fixture",
        "note": "The image carries an ext4 partition. A later guest scenario must mount it; this builder does not boot a VM.",
    }))

    valid_specs = (
        ("sanconf-valid-a", "sancona"),
        ("sanconf-valid-b", "sanconb"),
    )
    for name, serial in valid_specs:
        path = out_dir / (name + ".raw")
        write_blank(path, SIZE_512_MIB)
        write_valid_sanconf(path, serial)
        fixtures.append(record(name, path, {
            "kind": "valid-sanconf",
            "serial": serial,
            "expected_bytes": SIZE_512_MIB,
        }))

    missing_path = out_dir / "sanconf-missing-label.raw"
    write_blank(missing_path, SIZE_512_MIB)
    write_unlabeled_ext4(missing_path)
    fixtures.append(record("sanconf-missing-label", missing_path, {
        "kind": "missing-label",
        "serial": "nolabel",
        "expected_bytes": SIZE_512_MIB,
    }))

    invalid_kinds = (
        ("sanconf-truncated-chosen", "truncated-chosen", "badtrunc"),
        ("sanconf-version-1", "version-1", "badver"),
        ("sanconf-serial-mismatch", "serial-mismatch", "badserial"),
        ("sanconf-invalid-exports", "invalid-exports", "badexport"),
    )
    for name, kind, serial in invalid_kinds:
        path = out_dir / (name + ".raw")
        write_blank(path, SIZE_512_MIB)
        write_invalid_sanconf(path, kind, serial)
        fixtures.append(record(name, path, {
            "kind": "invalid-sanconf",
            "invalid": kind,
            "serial": serial,
            "expected_bytes": SIZE_512_MIB,
        }))

    restore_data = out_dir / "restore-data.raw"
    write_blank(restore_data, SIZE_512_MIB)
    restore_identity = write_restore_data(restore_data, "restoredata")
    fixtures.append(record("restore-data", restore_data, {
        "kind": "restore-data",
        "serial": "restoredata",
        "expected_bytes": SIZE_512_MIB,
        "volume": restore_identity,
        "witness": RESTORE_WITNESS.decode("ascii").strip(),
        "prepared": False,
    }))

    restore_conf = out_dir / "sanconf-restore.raw"
    write_blank(restore_conf, SIZE_512_MIB)
    fixtures.append(record("sanconf-restore", restore_conf, {
        "kind": "restore-sanconf",
        "serial": "restoreconf",
        "expected_bytes": SIZE_512_MIB,
        "initiator": RESTORE_INITIATOR,
        "target": RESTORE_TARGET,
        "chap_user": RESTORE_CHAP_USER,
        "witness": RESTORE_WITNESS.decode("ascii").strip(),
        "prepared": False,
    }))

    manifest = {
        "track": "24.04-live",
        "commit_under_audit": "22ee906864dafae7778858f0a357cfc40120701f",
        "sizes": {
            "511_mib": SIZE_511_MIB,
            "512_mib": SIZE_512_MIB,
            "513_mib": SIZE_513_MIB,
        },
        "fixtures": fixtures,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("manifest {}".format(manifest_path))
    return manifest


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out_dir = Path(argv[0]) if argv else DEFAULT_OUT
    try:
        build(out_dir)
    except FixtureError as exc:
        print("fixtures: {}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
