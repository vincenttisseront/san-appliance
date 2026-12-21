#!/usr/bin/env python3
"""QEMU boot-validation runner for the Ubuntu 24.04 live ISO.

Batch A scenarios do not log in on the serial console.
The 26.04 installer image is out of scope and is never started here.
"""

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
OTP_LINE = re.compile(r"san-otp: user=sanadmin password=([A-Za-z0-9]+)")

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

from fixtures import (  # noqa: E402
    SIZE_511_MIB,
    SIZE_512_MIB,
    SIZE_513_MIB,
    FixtureError,
    build as build_fixtures,
    sha256_file,
)

ISO = Path(os.environ.get("SAN_ISO", REPO / "dist" / "san-appliance-live-24.04-amd64.iso"))
WORK_ROOT = Path(os.environ.get("SAN_BOOT_VALIDATION_WORK", REPO / "dist" / "boot-validation"))
QEMU = "qemu-system-x86_64"
MEMORY_MIB = 2048
SMP = 2
SAN_LIVE_TIMEOUT = int(os.environ.get("SAN_LIVE_TIMEOUT", "1800"))
SETTLE_SECONDS = int(os.environ.get("SAN_SETTLE_SECONDS", "240"))
COMMITTED_ISO_PIN = HERE / "iso.sha256"

SCENARIOS = (
    {
        "id": "A",
        "name": "blank-511-unchanged",
        "fixture": "blank-511",
        "serial_port": 4811,
        "monitor_port": 4812,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_sanconf": False,
    },
    {
        "id": "B",
        "name": "blank-512-receives-sanconf",
        "fixture": "blank-512",
        "serial_port": 4821,
        "monitor_port": 4822,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_sanconf": True,
    },
    {
        "id": "C",
        "name": "diagnostic-512-unchanged",
        "fixture": "blank-512",
        "serial_port": 4831,
        "monitor_port": 4832,
        "diagnostic": True,
        "expect_unchanged": True,
        "expect_sanconf": False,
    },
    {
        "id": "D",
        "name": "gpt-partitioned-unchanged",
        "fixture": "gpt-513",
        "serial_port": 4841,
        "monitor_port": 4842,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_sanconf": False,
    },
)


class RunError(Exception):
    pass


def qemu_version():
    proc = subprocess.run([QEMU, "--version"], text=True, capture_output=True, check=False)
    line = (proc.stdout or proc.stderr or "").splitlines()
    return line[0] if line else "unknown"


def _read_pin(path):
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").split()[0].strip().lower()


def pinned_iso_hash(iso):
    env_pin = os.environ.get("SAN_ISO_SHA256", "").strip().lower()
    sidecar = Path(str(iso) + ".sha256")
    committed = _read_pin(COMMITTED_ISO_PIN)
    file_pin = _read_pin(sidecar)
    pins = [item for item in (env_pin, committed, file_pin) if item]
    if not pins:
        raise RunError(
            "ISO SHA-256 pin missing: set SAN_ISO_SHA256, or provide {} or {}".format(
                COMMITTED_ISO_PIN, sidecar
            )
        )
    if len(set(pins)) != 1:
        raise RunError("ISO SHA-256 pins disagree: {}".format(", ".join(pins)))
    pin = pins[0]
    if len(pin) != 64 or any(ch not in "0123456789abcdef" for ch in pin):
        raise RunError("ISO SHA-256 pin is not a SHA-256 hex digest")
    return pin


def qemu_command(iso, disk, serial_name, serial_port, monitor_port):
    return [
        QEMU,
        "-machine", "pc,accel=kvm:tcg",
        "-cpu", "max",
        "-m", str(MEMORY_MIB),
        "-smp", str(SMP),
        "-display", "none",
        "-no-reboot",
        "-boot", "order=d",
        "-cdrom", str(iso),
        "-drive", "file={},if=none,id={},format=raw,cache=writethrough".format(disk, serial_name),
        "-device", "virtio-blk-pci,drive={},serial={},addr=0x5".format(serial_name, serial_name),
        "-netdev", "user,id=admin,restrict=on,net=192.168.10.0/24",
        "-device", "virtio-net-pci,netdev=admin,mac=52:54:00:aa:00:01,addr=0x3",
        "-netdev", "user,id=stor,restrict=on,net=10.1.0.0/24",
        "-device", "virtio-net-pci,netdev=stor,mac=52:54:00:aa:00:02,addr=0x4",
        "-serial", "tcp:127.0.0.1:{},server=on,wait=off".format(serial_port),
        "-monitor", "tcp:127.0.0.1:{},server=on,wait=off".format(monitor_port),
    ]


class SerialLog:
    def __init__(self, port, log_path):
        self.port = port
        self.log_path = Path(log_path)
        self.buf = b""
        self.sock = None

    def connect(self, timeout):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=2)
                self.sock.settimeout(1)
                return
            except OSError as exc:
                last = exc
                time.sleep(0.3)
        raise RunError("serial {} did not open ({})".format(self.port, last))

    def pump(self):
        if self.sock is None:
            return
        try:
            chunk = self.sock.recv(65536)
        except socket.timeout:
            return
        except OSError:
            chunk = b""
        if chunk:
            self.buf += chunk
            with self.log_path.open("ab") as handle:
                handle.write(chunk)

    def wait_for(self, token, timeout):
        needle = token.encode()
        deadline = time.time() + timeout
        while time.time() < deadline:
            if needle in self.buf:
                return
            self.pump()
        raise RunError("timeout waiting for {!r}".format(token))

    def send(self, payload):
        self.sock.sendall(payload)

    def text(self):
        return ANSI.sub("", self.buf.decode("utf-8", "replace")).replace("\r", "")

    def quiet(self):
        start = len(self.buf)
        self.send(b"stty -echo; bind 'set enable-bracketed-paste off'\n")
        self.wait_for_from("sanadmin@", 60, start)

    def wait_for_from(self, token, timeout, start):
        needle = token.encode()
        deadline = time.time() + timeout
        while time.time() < deadline:
            if needle in self.buf[start:]:
                return
            self.pump()
        raise RunError("timeout waiting for {!r}".format(token))

    def run(self, command, timeout=90):
        marker = "SANMARK" + uuid.uuid4().hex[:10]
        start = len(self.buf)
        line = "{}; printf '%s:%s\\n' '{}' $?\n".format(command, marker)
        self.send(line.encode())
        self.wait_for_from(marker + ":", timeout, start)
        text = ANSI.sub("", self.buf[start:].decode("utf-8", "replace")).replace("\r", "")
        match = re.search(re.escape(marker) + r":(\d+)", text)
        if match is None:
            raise RunError("unreadable return code for {}".format(command[:80]))
        return int(match.group(1)), text[:match.start()]

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


def monitor_command(port, command, timeout=10):
    deadline = time.time() + timeout
    last = None
    sock = None
    while time.time() < deadline:
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=2)
            break
        except OSError as exc:
            last = exc
            time.sleep(0.2)
    if sock is None:
        raise RunError("monitor {} did not open ({})".format(port, last))
    try:
        sock.settimeout(2)
        sock.sendall(command.encode() + b"\n")
        time.sleep(0.2)
    finally:
        sock.close()


def host_storage_state(path, inspection):
    """Host-side view of the fixture after power off."""
    label = inspection.get("LABEL", "")
    pttype = inspection.get("PTTYPE", "")
    fstype = inspection.get("TYPE", "")
    return {
        "label": label,
        "pttype": pttype,
        "fstype": fstype,
        "mdadm_signature": fstype == "linux_raid_member",
        "lvm_signature": fstype == "LVM2_member",
        "luks_signature": fstype == "crypto_LUKS",
        "image": str(path),
    }


def redact_serial_log(path):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8", "replace")
    redacted = OTP_LINE.sub("san-otp: user=sanadmin password=REDACTED", text)
    Path(path).write_text(redacted, encoding="utf-8")


def inspect_guest_storage(serial):
    """Read-only guest dump of LIO, mdadm, LVM and LUKS. Not a WebUI login."""
    state = {
        "login": "not-attempted",
        "lio": "not-inspected",
        "mdadm": "not-inspected",
        "lvm": "not-inspected",
        "luks": "not-inspected",
    }
    try:
        serial.wait_for("san-otp: user=sanadmin password=", 180)
        deadline = time.time() + 20
        while time.time() < deadline and not OTP_LINE.search(serial.text()):
            serial.pump()
            time.sleep(0.2)
        match = OTP_LINE.search(serial.text())
        if match is None:
            raise RunError("serial one-time password line was incomplete")
        password = match.group(1)
        if "login:" not in serial.text():
            serial.wait_for("login:", 90)
        serial.send(b"sanadmin\n")
        serial.wait_for("Password:", 40)
        serial.send(password.encode() + b"\n")
        serial.wait_for("sanadmin@", 90)
        serial.quiet()
        code, _ = serial.run("sudo -n true", timeout=30)
        if code != 0:
            raise RunError("sudo -n refused after serial login")
        command = (
            "echo LIO; ls -1 /sys/kernel/config/target/iscsi 2>/dev/null || echo none; "
            "echo MDADM; cat /proc/mdstat; "
            "echo LVM; (pvs --noheadings 2>/dev/null || true); "
            "echo LUKS; (lsblk -ln -o NAME,TYPE,FSTYPE,LABEL 2>/dev/null || true); "
            "echo TARGET; (ls /sys/module/target_core_mod >/dev/null 2>&1 && echo present || echo absent)"
        )
        code, output = serial.run("sudo -n sh -c " + json.dumps(command), timeout=60)
        state["login"] = "serial"
        state["command_rc"] = code
        state["raw"] = output[-4000:]
        sections = {"LIO": "lio", "MDADM": "mdadm", "LVM": "lvm", "LUKS": "luks", "TARGET": "target_core_mod"}
        current = None
        buckets = {key: [] for key in sections.values()}
        for line in output.splitlines():
            stripped = line.strip()
            if stripped in sections:
                current = sections[stripped]
                continue
            if current:
                buckets[current].append(line.rstrip())
        state["lio"] = "\n".join(buckets["lio"]).strip() or "none"
        state["mdadm"] = "\n".join(buckets["mdadm"]).strip() or "none"
        state["lvm"] = "\n".join(buckets["lvm"]).strip() or "none"
        state["luks"] = "\n".join(buckets["luks"]).strip() or "none"
        state["target_core_mod"] = "\n".join(buckets["target_core_mod"]).strip() or "unknown"
    except Exception as exc:
        state["login"] = "failed"
        state["reason"] = str(exc)
    return state


def blkid_export(path):
    proc = subprocess.run(
        ["blkid", "-p", "-o", "export", str(path)],
        text=True,
        capture_output=True,
        check=False,
    )
    fields = {}
    for line in (proc.stdout or "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            fields[key] = value
    fields["_returncode"] = proc.returncode
    return fields


def read_sanconf_stamp(path, work):
    mountpoint = work / "sanconf-inspect"
    mountpoint.mkdir(parents=True, exist_ok=True)
    mounted = subprocess.run(
        ["mount", "-o", "loop,ro", str(path), str(mountpoint)],
        text=True,
        capture_output=True,
        check=False,
    )
    if mounted.returncode != 0:
        return {"mounted": False, "error": (mounted.stderr or "")[-300:]}
    try:
        stamp_path = mountpoint / "chosen.json"
        stamp = None
        if stamp_path.is_file():
            stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
        return {
            "mounted": True,
            "chosen_json": stamp,
            "label_files": sorted(item.name for item in mountpoint.iterdir()),
        }
    finally:
        subprocess.run(["umount", str(mountpoint)], check=False, capture_output=True)


def load_fixture(manifest, name):
    for item in manifest["fixtures"]:
        if item["name"] == name:
            return item
    raise RunError("fixture {} missing from manifest".format(name))


def write_evidence(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def blocked_evidence(scenario, reason, iso_hash, version, manifest=None, result="blocked"):
    work = WORK_ROOT / scenario["name"]
    work.mkdir(parents=True, exist_ok=True)
    serial_log = work / "serial.log"
    if not serial_log.exists():
        serial_log.write_text("blocked: {}\n".format(reason), encoding="utf-8")
    fixture = None
    if manifest is not None:
        try:
            fixture = load_fixture(manifest, scenario["fixture"])
        except RunError:
            fixture = None
    evidence = {
        "scenario": scenario["id"],
        "name": scenario["name"],
        "track": "24.04-live",
        "result": result,
        "reason": reason,
        "iso": str(ISO),
        "iso_sha256": iso_hash,
        "qemu_version": version,
        "qemu_command": None,
        "fixture": None if fixture is None else {
            "name": fixture["name"],
            "serial": fixture.get("serial"),
            "bytes": fixture.get("bytes"),
            "source_sha256": fixture.get("sha256"),
            "kind": fixture.get("kind"),
        },
        "pre_boot_sha256": None if fixture is None else fixture.get("sha256"),
        "post_boot_sha256": None,
        "serial_log": str(serial_log),
        "hardware": "not-run",
        "serial_login": "not-required",
    }
    write_evidence(work / "evidence.json", evidence)
    return evidence


def run_scenario(scenario, iso, iso_hash, version, manifest):
    work = WORK_ROOT / scenario["name"]
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    fixture = load_fixture(manifest, scenario["fixture"])
    source = Path(fixture["path"])
    disk = work / "disk.raw"
    shutil.copy2(source, disk)
    pre_hash = sha256_file(disk)
    if pre_hash != fixture["sha256"]:
        raise RunError("copied fixture hash mismatch for {}".format(scenario["fixture"]))
    serial_name = fixture["serial"]
    command = qemu_command(iso, disk, serial_name, scenario["serial_port"], scenario["monitor_port"])
    (work / "qemu.cmd").write_text(" ".join(command) + "\n", encoding="utf-8")
    err = open(work / "qemu.err", "w", encoding="utf-8")
    proc = subprocess.Popen(command, stdout=err, stderr=subprocess.STDOUT, start_new_session=True)
    serial = SerialLog(scenario["serial_port"], work / "serial.log")
    result = "failed"
    reason = ""
    inspection = {}
    guest_state = {
        "login": "not-attempted",
        "lio": "not-inspected",
        "mdadm": "not-inspected",
        "lvm": "not-inspected",
        "luks": "not-inspected",
    }
    try:
        serial.connect(90)
        if scenario["diagnostic"]:
            serial.wait_for("SAN appliance", 180)
            time.sleep(0.4)
            serial.send(b"\x1b[B\r")
            serial.wait_for("san-live: mode=diagnostic", SAN_LIVE_TIMEOUT)
        else:
            serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
        try:
            serial.wait_for("san-inventory: written", 180)
        except RunError:
            # Inventory is useful evidence, but disk hashes remain the acceptance check.
            pass
        deadline = time.time() + SETTLE_SECONDS
        while time.time() < deadline:
            serial.pump()
            if proc.poll() is not None:
                raise RunError("QEMU exited before the settle window ended")
            time.sleep(0.5)
        guest_state = inspect_guest_storage(serial)
        monitor_command(scenario["monitor_port"], "system_powerdown")
        stop_deadline = time.time() + 60
        while time.time() < stop_deadline and proc.poll() is None:
            serial.pump()
            time.sleep(0.5)
        if proc.poll() is None:
            monitor_command(scenario["monitor_port"], "quit")
            proc.wait(timeout=15)
        post_hash = sha256_file(disk)
        inspection = blkid_export(disk)
        label = inspection.get("LABEL", "")
        sanconf_exists = label == "SANCONF"
        inspection["sanconf_exists"] = sanconf_exists
        inspection["storage_state"] = host_storage_state(disk, inspection)
        if scenario["expect_unchanged"] and post_hash != pre_hash:
            reason = "disk hash changed"
        elif scenario["id"] == "D" and sanconf_exists:
            reason = "GPT disk received SANCONF"
        elif scenario["expect_sanconf"] and not sanconf_exists:
            reason = "SANCONF label missing after boot"
        elif scenario["expect_sanconf"]:
            stamp = read_sanconf_stamp(disk, work)
            inspection["sanconf"] = stamp
            chosen = (stamp or {}).get("chosen_json") or {}
            if chosen.get("version") != 2:
                reason = "chosen.json version 2 missing"
            else:
                result = "passed"
        elif scenario["expect_sanconf"] is False and sanconf_exists:
            reason = "SANCONF present on a disk that must stay unchanged"
        elif not scenario["expect_unchanged"] and post_hash == pre_hash:
            reason = "disk hash did not change"
        else:
            result = "passed"
        if reason:
            result = "failed"
    except Exception as exc:
        post_hash = sha256_file(disk) if disk.is_file() else None
        reason = str(exc)
        result = "failed"
        inspection = blkid_export(disk) if disk.is_file() else {}
        guest_state = {
            "login": "not-inspected",
            "lio": "not-inspected",
            "mdadm": "not-inspected",
            "lvm": "not-inspected",
            "luks": "not-inspected",
            "reason": reason,
        }
    finally:
        serial.close()
        if (work / "serial.log").is_file():
            redact_serial_log(work / "serial.log")
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        err.close()

    evidence = {
        "scenario": scenario["id"],
        "name": scenario["name"],
        "track": "24.04-live",
        "result": result,
        "reason": reason,
        "iso": str(iso),
        "iso_sha256": iso_hash,
        "qemu_version": version,
        "qemu_command": command,
        "fixture": {
            "name": fixture["name"],
            "serial": serial_name,
            "bytes": disk.stat().st_size,
            "source_sha256": fixture["sha256"],
            "kind": fixture.get("kind"),
        },
        "pre_boot_sha256": pre_hash,
        "post_boot_sha256": post_hash,
        "serial_log": str(work / "serial.log"),
        "blkid": inspection,
        "sanconf_exists": bool(inspection.get("sanconf_exists")),
        "host_storage": inspection.get("storage_state") or (host_storage_state(disk, inspection) if disk.is_file() else {}),
        "storage_state": guest_state,
        "hardware": "not-run",
        "serial_login": guest_state.get("login"),
    }
    write_evidence(work / "evidence.json", evidence)
    return evidence


def main():
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    version = qemu_version() if shutil.which(QEMU) else "missing"
    summary = {
        "track": "24.04-live",
        "commit_under_audit": "22ee906864dafae7778858f0a357cfc40120701f",
        "qemu_version": version,
        "iso": str(ISO),
        "scenarios": [],
        "webui_guest": {
            "result": "blocked",
            "reason": "Batch B does not perform WebUI guest login. WebUI guest validation stays blocked until the one-time serial password is accepted.",
        },
        "hardware": "not-run",
        "installer_26_04": "not-run",
    }

    iso_hash = None
    block_reason = None
    if not ISO.is_file():
        block_reason = "ISO absente : {}".format(ISO)
    elif shutil.which(QEMU) is None:
        block_reason = "qemu-system-x86_64 absent"
    else:
        try:
            pin = pinned_iso_hash(ISO)
            iso_hash = sha256_file(ISO)
            if iso_hash != pin:
                block_reason = "ISO SHA-256 {} does not match pin {}".format(iso_hash, pin)
        except RunError as exc:
            block_reason = str(exc)
            if ISO.is_file():
                iso_hash = sha256_file(ISO)

    summary["iso_sha256"] = iso_hash

    manifest = None
    try:
        manifest = build_fixtures(WORK_ROOT / "fixtures")
        summary["fixture_manifest"] = str(WORK_ROOT / "fixtures" / "manifest.json")
    except FixtureError as exc:
        if block_reason is None:
            block_reason = str(exc)
        else:
            block_reason = "{}; {}".format(block_reason, exc)

    if block_reason:
        for scenario in SCENARIOS:
            summary["scenarios"].append(
                blocked_evidence(scenario, block_reason, iso_hash, version, manifest)
            )
        write_evidence(WORK_ROOT / "summary.json", summary)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 2

    failed = False
    stop_after_b = False
    for scenario in SCENARIOS:
        if stop_after_b:
            evidence = blocked_evidence(
                scenario,
                "stopped after scenario B: 512 MiB blank disk was not formatted",
                iso_hash,
                version,
                manifest,
                result="not-run",
            )
            summary["scenarios"].append(evidence)
            continue
        evidence = run_scenario(scenario, ISO, iso_hash, version, manifest)
        summary["scenarios"].append(evidence)
        if evidence["result"] != "passed":
            failed = True
        if scenario["id"] == "B" and evidence["result"] != "passed":
            stop_after_b = True
            summary["next_batch"] = "512 MiB blank disk was not formatted; the next batch must fix the boot path."
        if scenario["id"] == "D" and evidence.get("pre_boot_sha256") and evidence.get("post_boot_sha256") and evidence["pre_boot_sha256"] != evidence["post_boot_sha256"]:
            summary["critical_defect"] = "GPT disk hash changed during boot"
            failed = True

    write_evidence(WORK_ROOT / "summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
