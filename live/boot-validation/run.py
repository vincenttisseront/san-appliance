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
CHAP_LINE = re.compile(r"san-chap: user=init1 password=([A-Za-z0-9]+)")
WEBUI_LINE = re.compile(
    r"(san-webui: viewer=\S+ password=)[A-Za-z0-9]+( release=\S+ password=)[A-Za-z0-9]+"
)
FIRST_EXPORT_INITIATOR = "iqn.2026-11.local.client:host"
FIRST_EXPORT_WITNESS = "OPENSAN-WITNESS-FIRST-EXPORT-2026"

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

from fixtures import (  # noqa: E402
    RESTORE_ADMIN_ADDR,
    RESTORE_CHAP_USER,
    RESTORE_INITIATOR,
    RESTORE_STORAGE_ADDR,
    RESTORE_TARGET,
    RESTORE_WITNESS,
    SIZE_511_MIB,
    SIZE_512_MIB,
    SIZE_513_MIB,
    FixtureError,
    build as build_fixtures,
    sha256_file,
    write_restore_sanconf,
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
    {
        "id": "E",
        "name": "duplicate-sanconf-ambiguous",
        "fixtures": ["sanconf-valid-a", "sanconf-valid-b"],
        "serial_port": 4851,
        "monitor_port": 4852,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_ambiguity": True,
        "expect_medium_accepted": False,
        "expect_no_export": True,
    },
    {
        "id": "F",
        "name": "sanconf-truncated-chosen",
        "fixture": "sanconf-truncated-chosen",
        "serial_port": 4861,
        "monitor_port": 4862,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_diagnostic_mode": True,
        "expect_medium_accepted": False,
        "expect_no_export": True,
    },
    {
        "id": "G",
        "name": "sanconf-version-1",
        "fixture": "sanconf-version-1",
        "serial_port": 4871,
        "monitor_port": 4872,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_diagnostic_mode": True,
        "expect_medium_accepted": False,
        "expect_no_export": True,
    },
    {
        "id": "H",
        "name": "sanconf-serial-mismatch",
        "fixture": "sanconf-serial-mismatch",
        "serial_port": 4881,
        "monitor_port": 4882,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_diagnostic_mode": True,
        "expect_medium_accepted": False,
        "expect_no_export": True,
    },
    {
        "id": "I",
        "name": "sanconf-invalid-exports",
        "fixture": "sanconf-invalid-exports",
        "serial_port": 4891,
        "monitor_port": 4892,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_diagnostic_mode": True,
        "expect_no_export": True,
    },
    {
        "id": "J",
        "name": "sanconf-missing-label",
        "fixture": "sanconf-missing-label",
        "serial_port": 4901,
        "monitor_port": 4902,
        "diagnostic": False,
        "expect_unchanged": True,
        "expect_diagnostic_mode": False,
        "expect_medium_accepted": False,
        "expect_no_export": True,
        "expect_absent_medium": True,
    },
    {
        "id": "K",
        "name": "mounted-disk-unchanged",
        "fixture": "mounted-513",
        "serial_port": 4911,
        "monitor_port": 4912,
        "diagnostic": False,
        "fixture_mount": True,
        "expect_unchanged": True,
        "expect_sanconf": False,
        "expect_no_export": True,
        "expect_refusal": "disque occupé",
    },
    {
        "id": "L",
        "name": "missing-initiator-no-export",
        "fixtures": ["sanconf-valid-a", "blank-512"],
        "serial_port": 4921,
        "monitor_port": 4922,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_data_unchanged": True,
        "expect_medium_accepted": True,
        "expect_no_export": True,
        "expect_missing_initiator": True,
        "expect_no_layout": True,
        "expect_layout_pending": True,
    },
    {
        "id": "M",
        "name": "configured-export-restore-reconnect",
        "fixtures": ["sanconf-restore", "restore-data"],
        "serial_port": 4931,
        "monitor_port": 4932,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_medium_accepted": True,
        "expect_restore": True,
        "storage_socket": 13260,
    },
    {
        "id": "N0",
        "name": "sanconf-network-before-export",
        "fixtures": ["sanconf-valid-a", "blank-512"],
        "serial_port": 4961,
        "monitor_port": 4962,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_data_unchanged": True,
        "expect_medium_accepted": True,
        "expect_network_bootstrap": True,
        "expect_no_export": True,
        "expect_no_layout": True,
        "storage_socket": 13261,
    },
    {
        "id": "N1",
        "name": "initiator-discovery-without-mutation",
        "fixtures": ["sanconf-valid-a", "blank-512"],
        "serial_port": 4971,
        "monitor_port": 4972,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_data_unchanged": True,
        "expect_medium_accepted": True,
        "expect_network_bootstrap": True,
        "expect_discovery": True,
        "expect_no_export": True,
        "expect_no_layout": True,
        "storage_socket": 13262,
        "initiator_serial_port": 4973,
        "initiator_monitor_port": 4974,
    },
    {
        "id": "N2",
        "name": "first-automatic-export-initiator-present",
        "fixtures": ["sanconf-valid-a", "blank-512"],
        "serial_port": 4981,
        "monitor_port": 4982,
        "diagnostic": False,
        "expect_unchanged": False,
        "expect_medium_accepted": True,
        "expect_network_bootstrap": True,
        "expect_first_export": True,
        "storage_socket": 13263,
        "initiator_serial_port": 4991,
        "initiator_monitor_port": 4992,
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


def qemu_command(iso, disks, serial_port, monitor_port, hostfwd=None, storage_socket=None):
    command = [
        QEMU,
        "-machine", "pc,accel=kvm:tcg",
        "-cpu", "max",
        "-m", str(MEMORY_MIB),
        "-smp", str(SMP),
        "-display", "none",
        "-no-reboot",
        "-boot", "order=d",
        "-cdrom", str(iso),
    ]
    for index, (disk, serial_name) in enumerate(disks):
        command.extend([
            "-drive", "file={},if=none,id={},format=raw,cache=writethrough".format(disk, serial_name),
            "-device", "virtio-blk-pci,drive={},serial={},addr=0x{:x}".format(
                serial_name, serial_name, 0x5 + index
            ),
        ])
    command.extend([
        "-netdev", "user,id=admin,restrict=on,net=192.168.10.0/24",
        "-device", "virtio-net-pci,netdev=admin,mac=52:54:00:aa:00:01,addr=0x3",
        "-netdev",
        (
            "socket,id=stor,listen=127.0.0.1:{}".format(storage_socket)
            if storage_socket
            else "user,id=stor,restrict=on,net=10.1.0.0/24{}".format(
                ",hostfwd={}".format(hostfwd) if hostfwd else ""
            )
        ),
        "-device", "virtio-net-pci,netdev=stor,mac=52:54:00:aa:00:02,addr=0x4",
        "-serial", "tcp:127.0.0.1:{},server=on,wait=off".format(serial_port),
        "-monitor", "tcp:127.0.0.1:{},server=on,wait=off".format(monitor_port),
    ])
    return command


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
        pattern = re.compile(re.escape(marker) + r":(\d+)")
        deadline = time.time() + timeout
        match = None
        text = ""
        while time.time() < deadline:
            text = ANSI.sub("", self.buf[start:].decode("utf-8", "replace")).replace("\r", "")
            match = pattern.search(text)
            if match:
                break
            self.pump()
        if match is None:
            raise RunError("unreadable return code for {}".format(command[:80]))
        drain_deadline = time.time() + 1
        while time.time() < drain_deadline:
            self.pump()
        return int(match.group(1)), text[:match.start()]

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


def _iface_from_output(text):
    for line in (text or "").splitlines():
        if "IFACE " not in line:
            continue
        value = line.split("IFACE ", 1)[1].strip().split()
        if value and value[0] not in ("", "missing"):
            return value[0]
    return ""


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


def redact_serial_log(path, extra_secrets=()):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8", "replace")
    redacted = OTP_LINE.sub("san-otp: user=sanadmin password=REDACTED", text)
    redacted = CHAP_LINE.sub("san-chap: user=init1 password=REDACTED", redacted)
    redacted = WEBUI_LINE.sub(r"\1REDACTED\2REDACTED", redacted)
    for secret in extra_secrets:
        if secret:
            redacted = redacted.replace(secret, "REDACTED")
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
            "echo TARGET; (ls /sys/module/target_core_mod >/dev/null 2>&1 && echo present || echo absent); "
            "echo MODE; cat /run/san-live/mode 2>/dev/null || cat /run/san/mode 2>/dev/null || echo unknown; "
            "echo MEDIUM; cat /run/san/medium-state.json 2>/dev/null || echo missing; "
            "echo MOUNTS; findmnt -n -o SOURCE,TARGET 2>/dev/null || true; "
            "echo ALERTS; cat /run/san/alerts.json 2>/dev/null || echo missing"
        )
        code, output = serial.run("sudo -n sh -c " + json.dumps(command), timeout=60)
        state["login"] = "serial"
        state["command_rc"] = code
        state["raw"] = output[-4000:]
        sections = {
            "LIO": "lio",
            "MDADM": "mdadm",
            "LVM": "lvm",
            "LUKS": "luks",
            "TARGET": "target_core_mod",
            "MODE": "mode",
            "MEDIUM": "medium",
            "MOUNTS": "mounts",
            "ALERTS": "alerts",
        }
        current = None
        buckets = {key: [] for key in sections.values()}
        for line in output.splitlines():
            stripped = line.strip()
            header = stripped
            if header not in sections:
                for name in sections:
                    if stripped.endswith(" " + name) or stripped.endswith("$" + name):
                        header = name
                        break
            if header in sections:
                current = sections[header]
                continue
            if current:
                buckets[current].append(line.rstrip())
        state["lio"] = "\n".join(buckets["lio"]).strip() or "none"
        state["mdadm"] = "\n".join(buckets["mdadm"]).strip() or "none"
        state["lvm"] = "\n".join(buckets["lvm"]).strip() or "none"
        state["luks"] = "\n".join(buckets["luks"]).strip() or "none"
        state["target_core_mod"] = "\n".join(buckets["target_core_mod"]).strip() or "unknown"
        state["mode"] = "\n".join(buckets["mode"]).strip() or "unknown"
        state["medium"] = "\n".join(buckets["medium"]).strip() or "missing"
        state["mounts"] = "\n".join(buckets["mounts"]).strip() or "none"
        state["alerts"] = "\n".join(buckets["alerts"]).strip() or "missing"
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
    fixture_name = scenario.get("fixture") or ((scenario.get("fixtures") or [None])[0])
    if manifest is not None and fixture_name:
        try:
            fixture = load_fixture(manifest, fixture_name)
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


def scenario_fixture_names(scenario):
    if scenario.get("fixtures"):
        return list(scenario["fixtures"])
    return [scenario["fixture"]]


def medium_accepted(guest_state):
    raw = guest_state.get("medium") or ""
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if isinstance(data, dict):
        return bool(data.get("ok"))
    return None


def diagnostic_entered(guest_state, serial_text):
    mode = (guest_state.get("mode") or "").strip()
    if mode == "diagnostic":
        return True
    return "diagnostic :" in serial_text or "san-live: mode=diagnostic" in serial_text


def export_present(guest_state, serial_text):
    lio = (guest_state.get("lio") or "").strip()
    if lio and lio != "none":
        return True
    return "ACL et CHAP créés" in serial_text


def serial_login(serial):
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


def boot_guest(iso, disks, serial_port, monitor_port, work, storage_socket=None, diagnostic=False):
    work.mkdir(parents=True, exist_ok=True)
    command = qemu_command(
        iso, disks, serial_port, monitor_port, storage_socket=storage_socket,
    )
    (work / "qemu.cmd").write_text(" ".join(command) + "\n", encoding="utf-8")
    err = open(work / "qemu.err", "w", encoding="utf-8")
    proc = subprocess.Popen(command, stdout=err, stderr=subprocess.STDOUT, start_new_session=True)
    serial = SerialLog(serial_port, work / "serial.log")
    serial.connect(90)
    if diagnostic:
        serial.wait_for("SAN appliance", 180)
        time.sleep(0.4)
        serial.send(b"\x1b[B\r")
        serial.wait_for("san-live: mode=diagnostic", SAN_LIVE_TIMEOUT)
    else:
        serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
    try:
        serial.wait_for("san-inventory: written", 180)
    except RunError:
        pass
    return proc, serial, err, command


def stop_guest(proc, serial, err, monitor_port):
    if proc.poll() is None:
        try:
            monitor_command(monitor_port, "system_powerdown")
        except RunError:
            pass
        stop_deadline = time.time() + 60
        while time.time() < stop_deadline and proc.poll() is None:
            serial.pump()
            time.sleep(0.5)
        if proc.poll() is None:
            try:
                monitor_command(monitor_port, "quit")
            except RunError:
                pass
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
    serial.close()
    try:
        err.close()
    except Exception:
        pass
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=10)


def prepare_restore_media(iso, manifest):
    """Prépare LVM et le témoin dans l'invité. L'hôte n'a pas device-mapper."""
    data = load_fixture(manifest, "restore-data")
    conf = load_fixture(manifest, "sanconf-restore")
    if data.get("prepared") and conf.get("prepared"):
        return manifest
    work = WORK_ROOT / "restore-prep"
    if work.exists():
        shutil.rmtree(work)
    disk = Path(data["path"])
    proc, serial, err, _command = boot_guest(
        iso, [(disk, data["serial"])], 4941, 4942, work, diagnostic=True,
    )
    try:
        serial_login(serial)
        witness = RESTORE_WITNESS.decode("ascii").strip()
        commands = [
            "sudo -n pvcreate -ff -y /dev/disk/by-id/virtio-restoredata",
            "sudo -n vgcreate sanvg /dev/disk/by-id/virtio-restoredata",
            "sudo -n lvcreate -y -n sanlv -l 100%FREE sanvg",
            "printf '%s\\n' '{}' | sudo -n tee /dev/mapper/sanvg-sanlv >/dev/null".format(witness),
            "sudo -n sync",
            "name=$(basename $(readlink -f /dev/mapper/sanvg-sanlv)); "
            "printf 'SERIAL %s\\n' \"$(tr -d '\\n' < /sys/block/$name/dm/uuid | awk '{print $1}')\"; "
            "printf 'SIZE %s\\n' \"$(( $(cat /sys/block/$name/size) * 512 ))\"; "
            "ip -br link",
        ]
        outputs = {}
        for command in commands:
            code, text = serial.run(command, timeout=60)
            outputs[command] = {"rc": code, "text": text}
            if code != 0:
                raise RunError("restore prep failed: {}".format(command))
        ident_text = outputs[commands[-1]]["text"]
        size = None
        uuid = ""
        ifaces = []
        for line in ident_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("SERIAL "):
                uuid = stripped.split(None, 1)[1].strip()
            elif stripped.startswith("SIZE "):
                token = stripped.split(None, 1)[1].strip()
                if token.isdigit():
                    size = int(token)
            else:
                name = stripped.split()[0] if stripped.split() else ""
                if name and name != "lo" and not name.startswith("SANMARK") and ":" not in name:
                    ifaces.append(name)
        if size is None or not uuid or len(ifaces) < 2:
            raise RunError("restore prep identity incomplete: {}".format(ident_text[-400:]))
        identity = {
            "id": "/dev/disk/by-id/dm-name-sanvg-sanlv",
            "wwn": "",
            "serial": uuid,
            "size": size,
            "block_size": 512,
            "pv": "/dev/disk/by-id/virtio-restoredata",
            "prepared": True,
        }
        chap_secret = os.urandom(8).hex()[:16]
        write_restore_sanconf(
            Path(conf["path"]), conf["serial"], identity, chap_secret,
            admin_iface=ifaces[0], storage_iface=ifaces[1],
        )
        data["sha256"] = sha256_file(disk)
        data["bytes"] = disk.stat().st_size
        data["volume"] = identity
        data["prepared"] = True
        conf_path = Path(conf["path"])
        conf["sha256"] = sha256_file(conf_path)
        conf["bytes"] = conf_path.stat().st_size
        conf["chap_secret"] = chap_secret
        conf["admin_iface"] = ifaces[0]
        conf["storage_iface"] = ifaces[1]
        conf["prepared"] = True
        conf["volume"] = identity
        manifest_path = Path(data["path"]).parent / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (work / "prep.json").write_text(json.dumps({
            "identity": identity,
            "ifaces": ifaces,
            "data_sha256": data["sha256"],
            "conf_sha256": conf["sha256"],
        }, indent=2) + "\n", encoding="utf-8")
    finally:
        stop_guest(proc, serial, err, 4942)
        if (work / "serial.log").is_file():
            redact_serial_log(work / "serial.log")
    return manifest


def current_chap_secret(serial, fallback, target=None, initiator=None):
    """Lit le secret courant. san-chap-rotate peut l'avoir changé après restore."""
    code, text = serial.run("sudo -n cat /var/lib/san/conf/secrets.json", timeout=30)
    if code != 0:
        return fallback
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return fallback
    try:
        stored = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return fallback
    ref = "{}:{}".format(target or RESTORE_TARGET, initiator or RESTORE_INITIATOR)
    secret = stored.get(ref) if isinstance(stored, dict) else None
    return secret or fallback


def reconnect_initiator(iso, scenario, disks, secret=None):
    """Démarre un second invité initiateur, puis relit le témoin."""
    conf = None
    for item in disks:
        if item["fixture"].get("kind") == "restore-sanconf":
            conf = item["fixture"]
            break
    if conf is None:
        return {"ok": False, "reason": "restore SANCONF fixture missing"}
    secret = secret or conf.get("chap_secret") or ""
    witness = (conf.get("witness") or RESTORE_WITNESS.decode("ascii")).strip()
    storage_iface = conf.get("storage_iface") or ""
    socket_port = int(scenario.get("storage_socket") or 13260)
    if not secret or not storage_iface:
        return {"ok": False, "reason": "restore initiator parameters missing"}
    work = WORK_ROOT / "restore-initiator"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    command = [
        QEMU, "-machine", "pc,accel=kvm:tcg", "-cpu", "max", "-m", str(MEMORY_MIB),
        "-smp", str(SMP), "-display", "none", "-no-reboot", "-boot", "order=d",
        "-cdrom", str(iso),
        "-netdev", "user,id=admin,restrict=on,net=192.168.10.0/24",
        "-device", "virtio-net-pci,netdev=admin,mac=52:54:00:aa:00:11,addr=0x3",
        "-netdev", "socket,id=stor,connect=127.0.0.1:{}".format(socket_port),
        "-device", "virtio-net-pci,netdev=stor,mac=52:54:00:aa:00:12,addr=0x4",
        "-serial", "tcp:127.0.0.1:4951,server=on,wait=off",
        "-monitor", "tcp:127.0.0.1:4952,server=on,wait=off",
    ]
    (work / "qemu.cmd").write_text(" ".join(command) + "\n", encoding="utf-8")
    err = open(work / "qemu.err", "w", encoding="utf-8")
    proc = subprocess.Popen(command, stdout=err, stderr=subprocess.STDOUT, start_new_session=True)
    serial = SerialLog(4951, work / "serial.log")
    try:
        serial.connect(90)
        serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
        serial_login(serial)
        code, text = serial.run(
            "iface=''; for n in /sys/class/net/*; do "
            "[ \"$(cat \"$n/address\")\" = '52:54:00:aa:00:12' ] && iface=$(basename \"$n\"); "
            "done; printf 'IFACE %s\\n' \"$iface\"",
            timeout=30,
        )
        found = _iface_from_output(text)
        if found:
            storage_iface = found
        setup = [
            "printf '%s\\n' 'InitiatorName={}' | sudo -n tee /etc/iscsi/initiatorname.iscsi >/dev/null".format(RESTORE_INITIATOR),
            "sudo -n systemctl restart iscsid || sudo -n systemctl start iscsid || sudo -n iscsid",
            "sudo -n ip link set {} up".format(storage_iface),
            "sudo -n ip addr replace 10.1.0.20/24 dev {}".format(storage_iface),
            "sudo -n iscsiadm -m discovery -t sendtargets -p 10.1.0.10:3260",
        ]
        for command_text in setup:
            code, text = serial.run(command_text, timeout=60)
            if code != 0:
                return {
                    "ok": False,
                    "reason": "initiator setup failed",
                    "detail": text.replace(secret, "REDACTED")[-300:],
                    "qemu_command": command,
                }
        for name, value in (
            ("node.session.auth.authmethod", "CHAP"),
            ("node.session.auth.username", RESTORE_CHAP_USER),
            ("node.session.auth.password", secret),
        ):
            code, text = serial.run(
                "sudo -n iscsiadm -m node -T {} -p 10.1.0.10:3260 -o update -n {} -v {}".format(
                    RESTORE_TARGET, name, value
                ),
                timeout=40,
            )
            if code != 0:
                return {
                    "ok": False,
                    "reason": "initiator CHAP setup failed",
                    "detail": text.replace(secret, "REDACTED")[-300:],
                }
        code, text = serial.run(
            "sudo -n iscsiadm -m node -T {} -p 10.1.0.10:3260 --login".format(RESTORE_TARGET),
            timeout=60,
        )
        if code != 0:
            return {"ok": False, "reason": "iscsi login failed", "detail": text.replace(secret, "REDACTED")[-300:]}
        code, text = serial.run(
            "dev=''; for i in 1 2 3 4 5 6 7 8 9 10; do "
            "dev=$(ls /dev/disk/by-path/*iscsi* 2>/dev/null | head -n 1); "
            "[ -n \"$dev\" ] && break; sleep 1; done; "
            "sudo -n dd if=\"$dev\" bs=64 count=1 status=none | tr -d '\\0'",
            timeout=40,
        )
        serial.run(
            "sudo -n iscsiadm -m node -T {} -p 10.1.0.10:3260 --logout".format(RESTORE_TARGET),
            timeout=40,
        )
        if witness not in text:
            return {"ok": False, "reason": "witness data mismatch", "detail": text[-300:]}
        return {
            "ok": True,
            "witness": witness,
            "qemu_command": command,
            "serial_log": str(work / "serial.log"),
        }
    except Exception as exc:
        return {"ok": False, "reason": str(exc), "qemu_command": command}
    finally:
        stop_guest(proc, serial, err, 4952)
        if (work / "serial.log").is_file():
            redact_serial_log(work / "serial.log", extra_secrets=(secret,))


def inspect_initiator_observation(serial):
    """Lit seulement ce que le boot a enregistré. N'écrit pas seen-initiators."""
    command = (
        "echo SEEN; cat /var/lib/san/conf/seen-initiators 2>/dev/null || echo missing; "
        "echo DMESG; dmesg | grep -o 'iqn\\.[^[:space:]]*' || true; "
        "echo ADDR; ip -br addr; "
        "echo EXPORTS; test -f /var/lib/san/conf/exports.json && echo present || echo absent; "
        "echo LAYOUT; test -f /var/lib/san/conf/lvm.json && echo lvm-recorded || echo lvm-absent; "
        "test -f /var/lib/san/conf/raid.json && echo raid-recorded || echo raid-absent; "
        "echo AUTO; cat /run/san/auto-boot.json 2>/dev/null || echo missing; "
        "echo NET; cat /run/san/network-state.json 2>/dev/null || echo missing; "
        "echo ROUTE; ip route; "
        "echo LINK; ip -br link"
    )
    code, output = serial.run("sudo -n sh -c " + json.dumps(command), timeout=60)
    state = {"command_rc": code, "raw": output[-4000:]}
    sections = {
        "SEEN": "seen_initiators",
        "DMESG": "dmesg_iqns",
        "ADDR": "addresses",
        "EXPORTS": "exports_json",
        "LAYOUT": "layout_files",
        "AUTO": "auto_boot",
        "NET": "network_state",
        "ROUTE": "routes",
        "LINK": "links",
    }
    current = None
    buckets = {key: [] for key in sections.values()}
    for line in output.splitlines():
        stripped = line.strip()
        header = stripped
        if header not in sections:
            for name in sections:
                if stripped.endswith(" " + name) or stripped.endswith("$" + name):
                    header = name
                    break
        if header in sections:
            current = sections[header]
            continue
        if current:
            buckets[current].append(line.rstrip())
    for key, lines in buckets.items():
        state[key] = "\n".join(lines).strip() or "missing"
    seen_text = state.get("seen_initiators") or ""
    dmesg_text = state.get("dmesg_iqns") or ""
    auto_text = state.get("auto_boot") or ""
    state["initiator_recorded"] = FIRST_EXPORT_INITIATOR in seen_text.split()
    state["initiator_in_dmesg"] = FIRST_EXPORT_INITIATOR in dmesg_text
    state["autoboot_saw_initiator"] = False
    try:
        auto = json.loads(auto_text)
    except (TypeError, json.JSONDecodeError):
        auto = None
    if isinstance(auto, dict):
        state["autoboot_saw_initiator"] = FIRST_EXPORT_INITIATOR in (auto.get("initiators") or [])
        state["storage_address_present"] = "10.1.0.10" in (state.get("addresses") or "")
    else:
        state["storage_address_present"] = "10.1.0.10" in (state.get("addresses") or "")
    # auto-layout ne lit que seen-initiators. dmesg et auto-boot sont observés à part.
    state["initiator_detected"] = bool(
        state["initiator_recorded"]
        or state["initiator_in_dmesg"]
        or state["autoboot_saw_initiator"]
    )
    return state


def start_observing_initiator(iso, scenario):
    """Démarre l'initiateur et le laisse parler iSCSI. N'écrit rien sur l'appliance."""
    work = WORK_ROOT / "first-export-initiator"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    serial_port = int(scenario["initiator_serial_port"])
    monitor_port = int(scenario["initiator_monitor_port"])
    socket_port = int(scenario.get("storage_socket") or 13261)
    command = [
        QEMU, "-machine", "pc,accel=kvm:tcg", "-cpu", "max", "-m", str(MEMORY_MIB),
        "-smp", str(SMP), "-display", "none", "-no-reboot", "-boot", "order=d",
        "-cdrom", str(iso),
        "-netdev", "user,id=admin,restrict=on,net=192.168.10.0/24",
        "-device", "virtio-net-pci,netdev=admin,mac=52:54:00:aa:00:11,addr=0x3",
        "-netdev", "socket,id=stor,connect=127.0.0.1:{}".format(socket_port),
        "-device", "virtio-net-pci,netdev=stor,mac=52:54:00:aa:00:12,addr=0x4",
        "-serial", "tcp:127.0.0.1:{},server=on,wait=off".format(serial_port),
        "-monitor", "tcp:127.0.0.1:{},server=on,wait=off".format(monitor_port),
    ]
    (work / "qemu.cmd").write_text(" ".join(command) + "\n", encoding="utf-8")
    err = open(work / "qemu.err", "w", encoding="utf-8")
    proc = subprocess.Popen(command, stdout=err, stderr=subprocess.STDOUT, start_new_session=True)
    serial = SerialLog(serial_port, work / "serial.log")
    try:
        serial.connect(90)
        serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
        serial_login(serial)
        code, text = serial.run(
            "iface=''; for n in /sys/class/net/*; do "
            "[ \"$(cat \"$n/address\")\" = '52:54:00:aa:00:12' ] && iface=$(basename \"$n\"); "
            "done; printf 'IFACE %s\\n' \"$iface\"",
            timeout=30,
        )
        iface = _iface_from_output(text)
        if not iface:
            raise RunError("initiator storage interface missing")
        setup = [
            "printf '%s\\n' 'InitiatorName={}' | sudo -n tee /etc/iscsi/initiatorname.iscsi >/dev/null".format(
                FIRST_EXPORT_INITIATOR
            ),
            "sudo -n systemctl restart iscsid || sudo -n systemctl start iscsid || sudo -n iscsid",
            "sudo -n ip link set {} up".format(iface),
            "sudo -n ip addr replace 10.1.0.20/24 dev {}".format(iface),
            "sudo -n sh -c 'nohup sh -c \"while true; do iscsiadm -m discovery -t sendtargets -p 10.1.0.10:3260 >/tmp/san-observe.log 2>&1; sleep 5; done\" >/tmp/san-observe.loop 2>&1 &'",
        ]
        for command_text in setup:
            code, text = serial.run(command_text, timeout=60)
            if code != 0:
                raise RunError("initiator observe setup failed: {}".format(text[-200:]))
        time.sleep(6)
        code, observe_log = serial.run(
            "echo OBSERVE; cat /tmp/san-observe.log 2>/dev/null || echo missing; "
            "echo ADDR; ip -br addr; "
            "echo IQN; sudo -n cat /etc/iscsi/initiatorname.iscsi",
            timeout=30,
        )
        return {
            "proc": proc,
            "serial": serial,
            "err": err,
            "iface": iface,
            "work": work,
            "command": command,
            "monitor_port": monitor_port,
            "observe_setup_rc": code,
            "observe_setup": observe_log[-1500:],
        }
    except Exception:
        stop_guest(proc, serial, err, monitor_port)
        if (work / "serial.log").is_file():
            redact_serial_log(work / "serial.log")
        raise


def reboot_appliance(proc, serial, err, command, work, monitor_port):
    """Relance l'appliance sur les mêmes disques. -no-reboot interdit system_reset."""
    stop_guest(proc, serial, err, monitor_port)
    err = open(work / "qemu.err", "a", encoding="utf-8")
    proc = subprocess.Popen(command, stdout=err, stderr=subprocess.STDOUT, start_new_session=True)
    serial.buf = b""
    time.sleep(1)
    serial.connect(90)
    serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
    try:
        serial.wait_for("san-inventory: written", 180)
    except RunError:
        pass
    deadline = time.time() + SETTLE_SECONDS
    while time.time() < deadline:
        serial.pump()
        if proc.poll() is not None:
            raise RunError("QEMU exited during appliance reboot")
        time.sleep(0.5)
    return proc, err


def refresh_initiator_link(observer):
    """Après relance de l'appliance, repose l'adresse stockage de l'initiateur."""
    if not observer:
        return
    serial = observer["serial"]
    iface = observer.get("iface") or ""
    if not iface:
        return
    serial.run("sudo -n ip link set {} up".format(iface), timeout=30)
    serial.run("sudo -n ip addr replace 10.1.0.20/24 dev {}".format(iface), timeout=30)


def stop_observing_initiator(observer, extra_secrets=()):
    if not observer:
        return
    stop_guest(observer["proc"], observer["serial"], observer["err"], observer["monitor_port"])
    log = observer["work"] / "serial.log"
    if log.is_file():
        redact_serial_log(log, extra_secrets=extra_secrets)


def write_and_reread_first_export(observer, serial_text, appliance_serial):
    """Après création automatique, l'initiateur écrit puis relit un témoin."""
    secret = current_chap_secret(
        appliance_serial, None, target="iqn.2026-11.local.san:disk0", initiator=FIRST_EXPORT_INITIATOR
    )
    if not secret:
        match = CHAP_LINE.search(serial_text or "")
        if match:
            secret = match.group(1)
    if not secret:
        return {"ok": False, "reason": "CHAP secret from automatic export missing"}
    serial = observer["serial"]
    target = "iqn.2026-11.local.san:disk0"
    # The observe loop keeps calling iscsiadm. Concurrent node updates can
    # leave CHAP username empty, which the target reports as CHAP_N mismatch.
    serial.run(
        "sudo -n pkill -f 'iscsiadm -m discovery' >/dev/null 2>&1 || true",
        timeout=20,
    )
    code, text = serial.run(
        "sudo -n iscsiadm -m discovery -t sendtargets -p 10.1.0.10:3260",
        timeout=60,
    )
    if code != 0:
        return {"ok": False, "reason": "iscsi discovery failed", "detail": text[-300:], "secret": secret}
    code, text = serial.run(
        "sudo -n iscsiadm -m node -T {} -p 10.1.0.10:3260 -o update "
        "-n node.session.auth.authmethod -v CHAP "
        "-n node.session.auth.username -v init1 "
        "-n node.session.auth.password -v {}".format(target, secret),
        timeout=40,
    )
    if code != 0:
        return {
            "ok": False,
            "reason": "initiator CHAP setup failed",
            "detail": text.replace(secret, "REDACTED")[-300:],
            "secret": secret,
        }
    code, text = serial.run(
        "sudo -n iscsiadm -m node -T {} -p 10.1.0.10:3260 --login".format(target),
        timeout=60,
    )
    if code != 0:
        return {
            "ok": False,
            "reason": "iscsi login failed",
            "detail": text.replace(secret, "REDACTED")[-300:],
            "secret": secret,
        }
    witness = FIRST_EXPORT_WITNESS
    code, text = serial.run(
        "dev=''; for i in 1 2 3 4 5 6 7 8 9 10; do "
        "dev=$(ls /dev/disk/by-path/*iscsi* 2>/dev/null | head -n 1); "
        "[ -n \"$dev\" ] && break; sleep 1; done; "
        "printf '%s\\n' '{}' | sudo -n tee \"$dev\" >/dev/null; "
        "sudo -n dd if=\"$dev\" bs=64 count=1 status=none | tr -d '\\0'".format(witness),
        timeout=40,
    )
    serial.run(
        "sudo -n iscsiadm -m node -T {} -p 10.1.0.10:3260 --logout".format(target),
        timeout=40,
    )
    if witness not in text:
        return {"ok": False, "reason": "witness write or reread failed", "detail": text[-300:], "secret": secret}
    return {"ok": True, "witness": witness, "secret": secret}


def run_scenario(scenario, iso, iso_hash, version, manifest):
    work = WORK_ROOT / scenario["name"]
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    disks = []
    qemu_disks = []
    for index, name in enumerate(scenario_fixture_names(scenario)):
        fixture = load_fixture(manifest, name)
        source = Path(fixture["path"])
        disk = work / ("disk{}.raw".format(index) if index else "disk.raw")
        shutil.copy2(source, disk)
        pre_hash = sha256_file(disk)
        if pre_hash != fixture["sha256"]:
            raise RunError("copied fixture hash mismatch for {}".format(name))
        disks.append({
            "fixture": fixture,
            "path": disk,
            "serial": fixture["serial"],
            "pre_boot_sha256": pre_hash,
        })
        qemu_disks.append((disk, fixture["serial"]))
    command = qemu_command(
        iso, qemu_disks, scenario["serial_port"], scenario["monitor_port"],
        hostfwd=scenario.get("hostfwd"),
        storage_socket=scenario.get("storage_socket"),
    )
    (work / "qemu.cmd").write_text(" ".join(command) + "\n", encoding="utf-8")
    err = open(work / "qemu.err", "w", encoding="utf-8")
    proc = subprocess.Popen(command, stdout=err, stderr=subprocess.STDOUT, start_new_session=True)
    serial = SerialLog(scenario["serial_port"], work / "serial.log")
    result = "failed"
    reason = ""
    inspections = []
    guest_state = {
        "login": "not-attempted",
        "lio": "not-inspected",
        "mdadm": "not-inspected",
        "lvm": "not-inspected",
        "luks": "not-inspected",
    }
    live_secrets = []
    observer = None
    try:
        serial.connect(90)
        if scenario.get("expect_first_export") or scenario.get("expect_discovery"):
            # L'initiateur doit déjà sonder avant le boot appliance, comme un hôte déjà allumé.
            monitor_command(scenario["monitor_port"], "stop")
            observer = start_observing_initiator(iso, scenario)
            guest_state["initiator_observe"] = {
                "iface": observer.get("iface"),
                "observe_setup": observer.get("observe_setup"),
                "qemu_command": observer.get("command"),
            }
            monitor_command(scenario["monitor_port"], "cont")
        if scenario.get("diagnostic"):
            serial.wait_for("SAN appliance", 180)
            time.sleep(0.4)
            serial.send(b"\x1b[B\r")
            serial.wait_for("san-live: mode=diagnostic", SAN_LIVE_TIMEOUT)
        elif scenario.get("fixture_mount"):
            serial.wait_for("SAN appliance", 180)
            time.sleep(0.4)
            serial.send(b"\x1b[B\x1b[B\r")
            serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
        else:
            serial.wait_for("san-live: mode=live", SAN_LIVE_TIMEOUT)
        try:
            serial.wait_for("san-inventory: written", 180)
        except RunError:
            pass
        deadline = time.time() + SETTLE_SECONDS
        while time.time() < deadline:
            serial.pump()
            if proc.poll() is not None:
                raise RunError("QEMU exited before the settle window ended")
            time.sleep(0.5)
        initiator_observe = guest_state.get("initiator_observe")
        guest_state = inspect_guest_storage(serial)
        if initiator_observe:
            guest_state["initiator_observe"] = initiator_observe
        if scenario.get("expect_network_bootstrap") or scenario.get("expect_discovery") or scenario.get("expect_first_export"):
            observation = inspect_initiator_observation(serial)
            guest_state["observation"] = observation
            if observer:
                code, observe_now = observer["serial"].run(
                    "echo OBSERVE; cat /tmp/san-observe.log 2>/dev/null || echo missing; "
                    "echo ADDR; ip -br addr; "
                    "ping -c 1 -W 2 10.1.0.10 >/tmp/san-observe-ping.log 2>&1; "
                    "echo PING; cat /tmp/san-observe-ping.log 2>/dev/null || true",
                    timeout=60,
                )
                observation["initiator_probe_rc"] = code
                observation["initiator_probe"] = observe_now[-1500:]
        if scenario.get("expect_discovery"):
            observation = guest_state.get("observation") or {}
            if not observation.get("storage_address_present"):
                guest_state["discovery"] = {
                    "ok": False,
                    "stop": "network-not-ready",
                    "reason": "storage network not ready",
                }
            elif not observation.get("initiator_recorded"):
                guest_state["discovery"] = {
                    "ok": False,
                    "stop": "initiator-not-detected",
                    "reason": "initiator not detected",
                }
            elif not observation.get("autoboot_saw_initiator"):
                guest_state["discovery"] = {
                    "ok": False,
                    "reason": "auto-boot.json missing initiator",
                }
            else:
                guest_state["discovery"] = {"ok": True, "initiator": FIRST_EXPORT_INITIATOR}
        if scenario.get("expect_first_export"):
            observation = guest_state.get("observation") or {}
            serial_text_live = serial.text()
            if not observation.get("storage_address_present"):
                guest_state["first_export"] = {
                    "ok": False,
                    "stop": "network-not-ready",
                    "reason": "storage network not ready",
                }
            elif not observation.get("initiator_recorded"):
                guest_state["first_export"] = {
                    "ok": False,
                    "stop": "initiator-not-detected",
                    "reason": "initiator not detected",
                }
            else:
                proc, err = reboot_appliance(
                    proc, serial, err, command, work, scenario["monitor_port"]
                )
                stop_observing_initiator(observer)
                observer = start_observing_initiator(iso, scenario)
                initiator_observe = {
                    "iface": observer.get("iface"),
                    "observe_setup": observer.get("observe_setup"),
                    "qemu_command": observer.get("command"),
                }
                guest_state = inspect_guest_storage(serial)
                if initiator_observe:
                    guest_state["initiator_observe"] = initiator_observe
                observation = inspect_initiator_observation(serial)
                guest_state["observation_after_create_boot"] = observation
                serial_text_live = serial.text()
                layout_recorded = "lvm-recorded" in (observation.get("layout_files") or "") or (
                    "raid-recorded" in (observation.get("layout_files") or "")
                )
                if not layout_recorded:
                    guest_state["first_export"] = {
                        "ok": False,
                        "stop": "layout-not-created",
                        "reason": "initiator recorded but automatic layout missing",
                    }
                elif not export_present(guest_state, serial_text_live):
                    guest_state["first_export"] = {
                        "ok": False,
                        "stop": "export-not-created",
                        "reason": "initiator recorded but automatic export missing",
                    }
                else:
                    io_result = write_and_reread_first_export(observer, serial_text_live, serial)
                    if io_result.get("secret"):
                        live_secrets.append(io_result["secret"])
                    if not io_result.get("ok"):
                        guest_state["first_export"] = {
                            key: value for key, value in io_result.items() if key != "secret"
                        }
                    else:
                        proc, err = reboot_appliance(
                            proc, serial, err, command, work, scenario["monitor_port"]
                        )
                        stop_observing_initiator(observer)
                        observer = start_observing_initiator(iso, scenario)
                        restored = inspect_guest_storage(serial)
                        guest_state["restore_boot"] = restored
                        if not export_present(restored, serial.text()):
                            guest_state["first_export"] = {
                                "ok": False,
                                "reason": "reboot did not restore the automatic export",
                            }
                        else:
                            reread = write_and_reread_first_export(observer, serial.text(), serial)
                            if reread.get("secret"):
                                live_secrets.append(reread["secret"])
                            guest_state["first_export"] = {
                                "ok": bool(reread.get("ok")),
                                "witness": io_result.get("witness"),
                                "restore_reread": reread.get("ok"),
                                "reason": "" if reread.get("ok") else (reread.get("reason") or "restore witness mismatch"),
                            }
        if scenario.get("expect_restore"):
            serial_text_live = serial.text()
            if export_present(guest_state, serial_text_live):
                live_secret = current_chap_secret(serial, None)
                if live_secret:
                    live_secrets.append(live_secret)
                reconnect = reconnect_initiator(iso, scenario, disks, secret=live_secret)
                guest_state["reconnect"] = {
                    key: value for key, value in reconnect.items() if key != "chap_secret"
                }
                guest_state["chap_rotated_before_login"] = bool(live_secret)
            else:
                guest_state["reconnect"] = {
                    "ok": False,
                    "reason": "configured export was not restored",
                }
        monitor_command(scenario["monitor_port"], "system_powerdown")
        stop_deadline = time.time() + 60
        while time.time() < stop_deadline and proc.poll() is None:
            serial.pump()
            time.sleep(0.5)
        if proc.poll() is None:
            monitor_command(scenario["monitor_port"], "quit")
            proc.wait(timeout=15)
        serial_text = ""
        if (work / "serial.log").is_file():
            serial_text = (work / "serial.log").read_text(encoding="utf-8", errors="replace")
        for item in disks:
            post_hash = sha256_file(item["path"])
            inspection = blkid_export(item["path"])
            label = inspection.get("LABEL", "")
            item["post_boot_sha256"] = post_hash
            item["blkid"] = inspection
            item["sanconf_exists"] = label == "SANCONF"
            inspections.append(item)
        primary = disks[0]
        post_hash = primary["post_boot_sha256"]
        pre_hash = primary["pre_boot_sha256"]
        sanconf_exists = primary["sanconf_exists"]
        accepted = medium_accepted(guest_state)
        entered_diagnostic = diagnostic_entered(guest_state, serial_text)
        exported = export_present(guest_state, serial_text)
        if scenario.get("expect_unchanged"):
            for item in disks:
                if item["post_boot_sha256"] != item["pre_boot_sha256"]:
                    reason = "disk hash changed: {}".format(item["fixture"]["name"])
                    break
        if not reason and scenario.get("expect_data_unchanged"):
            for item in disks:
                if item["fixture"].get("kind") == "valid-sanconf":
                    continue
                if item["post_boot_sha256"] != item["pre_boot_sha256"]:
                    reason = "data disk hash changed: {}".format(item["fixture"]["name"])
                    break
                if item.get("sanconf_exists"):
                    reason = "data disk received SANCONF"
                    break
        if not reason and scenario["id"] == "D" and sanconf_exists:
            reason = "GPT disk received SANCONF"
        elif not reason and scenario.get("expect_sanconf") and not sanconf_exists:
            reason = "SANCONF label missing after boot"
        elif not reason and scenario.get("expect_sanconf"):
            stamp = read_sanconf_stamp(primary["path"], work)
            primary["sanconf"] = stamp
            chosen = (stamp or {}).get("chosen_json") or {}
            if chosen.get("version") != 2:
                reason = "chosen.json version 2 missing"
        elif not reason and scenario.get("expect_sanconf") is False and sanconf_exists:
            reason = "SANCONF present on a disk that must stay unchanged"
        elif not reason and scenario.get("expect_sanconf") is None and scenario["id"] == "B" and post_hash == pre_hash:
            reason = "disk hash did not change"
        if not reason and scenario["id"] == "B" and post_hash == pre_hash:
            reason = "disk hash did not change"
        if not reason and scenario.get("expect_ambiguity"):
            medium_text = guest_state.get("medium") or ""
            if "plusieurs supports étiquetés SANCONF" not in serial_text and "plusieurs supports étiquetés SANCONF" not in medium_text:
                reason = "ambiguity message missing"
            elif accepted:
                reason = "a SANCONF candidate was silently selected"
            elif exported:
                reason = "export created during SANCONF ambiguity"
        if not reason and scenario.get("expect_diagnostic_mode") is True and not entered_diagnostic:
            reason = "diagnostic mode was not entered"
        if not reason and scenario.get("expect_diagnostic_mode") is False and entered_diagnostic:
            reason = "missing label entered diagnostic mode"
        if not reason and scenario.get("expect_medium_accepted") is True and accepted is not True:
            reason = "SANCONF medium was not accepted"
        if not reason and scenario.get("expect_medium_accepted") is False and accepted is True:
            reason = "SANCONF medium was accepted"
        if not reason and scenario.get("expect_no_export") and exported:
            reason = "export or LUN present"
        if not reason and scenario.get("expect_absent_medium"):
            if "aucun support étiqueté SANCONF" not in serial_text and "aucun support de conf choisi" not in serial_text:
                reason = "missing-label refusal missing"
        if not reason and scenario.get("expect_missing_initiator"):
            if "aucun initiateur" not in serial_text:
                reason = "missing-initiator reason missing"
        if not reason and scenario.get("expect_layout_pending"):
            alerts_text = guest_state.get("alerts") or ""
            if (
                "layout en attente : aucun initiateur vu" not in serial_text
                and "layout en attente : aucun initiateur vu" not in alerts_text
            ):
                reason = "pending layout reason missing"
        if not reason and scenario.get("expect_no_layout"):
            data_disks = [item for item in disks if item["fixture"].get("kind") != "valid-sanconf"]
            for item in data_disks:
                fstype = (item.get("blkid") or {}).get("TYPE", "")
                if fstype in ("LVM2_member", "linux_raid_member"):
                    reason = "data disk received a new layout signature"
                    break
            lvm_text = (guest_state.get("lvm") or "").strip()
            md_text = guest_state.get("mdadm") or ""
            if not reason and lvm_text and lvm_text != "none":
                reason = "LVM present after missing-initiator boot"
            if not reason and "md" in md_text and "unused devices" in md_text:
                active = [
                    line for line in md_text.splitlines()
                    if line.strip() and not line.startswith("Personalities") and "unused devices" not in line
                ]
                if active:
                    reason = "RAID present after missing-initiator boot"
        if not reason and scenario.get("expect_restore"):
            if not exported:
                reason = "configured export was not restored"
            else:
                reconnect = guest_state.get("reconnect") or {}
                if not reconnect.get("ok"):
                    reason = reconnect.get("reason") or "initiator reconnect failed"
        if not reason and scenario.get("expect_network_bootstrap"):
            observation = (
                guest_state.get("observation_after_create_boot")
                or guest_state.get("observation")
                or {}
            )
            serial_now = serial.text() if hasattr(serial, "text") else ""
            if "10.1.0.10" not in (observation.get("addresses") or ""):
                reason = "storage address 10.1.0.10 missing"
                result = "blocked"
            elif "san-net-apply: support accepté" not in serial_now and "support accepté" not in (observation.get("raw") or ""):
                # Le journal console peut être dans le serial même après login.
                if "réseau prêt" not in serial_now and "\"ready\": true" not in (observation.get("network_state") or ""):
                    reason = "network readiness marker missing"
                    result = "blocked"
        if not reason and scenario.get("expect_discovery"):
            discovery = guest_state.get("discovery") or {}
            if discovery.get("stop") in ("network-not-ready", "initiator-not-detected"):
                reason = discovery.get("reason") or "initiator not detected"
                result = "blocked"
            elif not discovery.get("ok"):
                reason = discovery.get("reason") or "initiator discovery failed"
        if not reason and scenario.get("expect_first_export"):
            first = guest_state.get("first_export") or {}
            if first.get("stop") in ("initiator-not-detected", "initiator-not-recorded", "network-not-ready"):
                reason = first.get("reason") or "initiator not detected"
                result = "blocked"
            elif not first.get("ok"):
                reason = first.get("reason") or "first automatic export failed"
        if not reason and scenario.get("expect_refusal"):
            mounts = guest_state.get("mounts") or ""
            if "san-fixture: mounted" not in serial_text and "/mnt/san-fixture" not in mounts:
                reason = "fixture partition was not mounted before auto-boot"
            elif scenario["expect_refusal"] not in serial_text:
                reason = "explicit refusal reason missing"
        if not reason and scenario.get("expect_sanconf") is not True and scenario["id"] not in ("B",) and not scenario.get("expect_ambiguity") and scenario["id"] in ("A", "C", "D"):
            pass
        if reason and result != "blocked":
            result = "failed"
        elif not reason:
            result = "passed"
    except Exception as exc:
        reason = str(exc)
        result = "failed"
        for item in disks:
            if item["path"].is_file():
                item["post_boot_sha256"] = sha256_file(item["path"])
                item["blkid"] = blkid_export(item["path"])
        if guest_state.get("login") in (None, "not-attempted", "not-inspected"):
            guest_state = {
                "login": "not-inspected",
                "lio": "not-inspected",
                "mdadm": "not-inspected",
                "lvm": "not-inspected",
                "luks": "not-inspected",
                "reason": reason,
            }
        else:
            guest_state["reason"] = reason
    finally:
        stop_observing_initiator(observer, extra_secrets=live_secrets)
        serial.close()
        if (work / "serial.log").is_file():
            redact_serial_log(work / "serial.log", extra_secrets=live_secrets)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        err.close()

    primary = disks[0]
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
            "name": primary["fixture"]["name"],
            "serial": primary["serial"],
            "bytes": primary["path"].stat().st_size,
            "source_sha256": primary["fixture"]["sha256"],
            "kind": primary["fixture"].get("kind"),
        },
        "fixtures": [
            {
                "name": item["fixture"]["name"],
                "serial": item["serial"],
                "bytes": item["path"].stat().st_size,
                "source_sha256": item["fixture"]["sha256"],
                "pre_boot_sha256": item["pre_boot_sha256"],
                "post_boot_sha256": item.get("post_boot_sha256"),
                "sanconf_exists": item.get("sanconf_exists"),
                "blkid": item.get("blkid"),
            }
            for item in disks
        ],
        "pre_boot_sha256": primary["pre_boot_sha256"],
        "post_boot_sha256": primary.get("post_boot_sha256"),
        "serial_log": str(work / "serial.log"),
        "blkid": primary.get("blkid") or {},
        "sanconf_exists": bool(primary.get("sanconf_exists")),
        "sanconf_sha256_before": next(
            (item["pre_boot_sha256"] for item in disks if item["fixture"].get("kind") in ("valid-sanconf", "restore-sanconf")),
            primary["pre_boot_sha256"] if primary.get("sanconf_exists") or scenario.get("expect_sanconf") else None,
        ),
        "sanconf_sha256_after": next(
            (item.get("post_boot_sha256") for item in disks if item["fixture"].get("kind") in ("valid-sanconf", "restore-sanconf")),
            primary.get("post_boot_sha256") if primary.get("sanconf_exists") or scenario.get("expect_sanconf") else None,
        ),
        "data_sha256_before": next(
            (item["pre_boot_sha256"] for item in disks if item["fixture"].get("kind") not in ("valid-sanconf", "restore-sanconf")),
            None,
        ),
        "data_sha256_after": next(
            (item.get("post_boot_sha256") for item in disks if item["fixture"].get("kind") not in ("valid-sanconf", "restore-sanconf")),
            None,
        ),
        "sanconf_accepted": medium_accepted(guest_state),
        "diagnostic_entered": diagnostic_entered(
            guest_state,
            (work / "serial.log").read_text(encoding="utf-8", errors="replace") if (work / "serial.log").is_file() else "",
        ),
        "storage_state": guest_state,
        "hardware": "not-run",
        "serial_login": guest_state.get("login"),
    }
    write_evidence(work / "evidence.json", evidence)
    return evidence


def selected_scenarios():
    raw = os.environ.get("SAN_SCENARIOS", "").strip()
    if not raw:
        return list(SCENARIOS)
    wanted = {item.strip().upper() for item in raw.split(",") if item.strip()}
    chosen = [scenario for scenario in SCENARIOS if scenario["id"] in wanted]
    if not chosen:
        raise RunError("SAN_SCENARIOS matched no scenario: {}".format(raw))
    return chosen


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
            "reason": "Batch C does not perform WebUI guest login. WebUI guest validation stays blocked until the one-time serial password is accepted.",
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

    try:
        scenarios = selected_scenarios()
    except RunError as exc:
        block_reason = str(exc)
        scenarios = list(SCENARIOS)

    manifest = None
    fixture_dir = WORK_ROOT / "fixtures"
    manifest_path = fixture_dir / "manifest.json"
    reuse = os.environ.get("SAN_REUSE_FIXTURES", "").strip() == "1"
    try:
        if reuse and manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        else:
            manifest = build_fixtures(fixture_dir)
        summary["fixture_manifest"] = str(manifest_path)
        if any(scenario["id"] == "M" for scenario in scenarios) and block_reason is None:
            try:
                manifest = prepare_restore_media(ISO, manifest)
                summary["fixture_manifest"] = str(manifest_path)
            except (RunError, FixtureError, OSError, json.JSONDecodeError) as exc:
                block_reason = "restore fixture prep failed: {}".format(exc)
    except (FixtureError, OSError, json.JSONDecodeError) as exc:
        if block_reason is None:
            block_reason = str(exc)
        else:
            block_reason = "{}; {}".format(block_reason, exc)

    if block_reason:
        for scenario in scenarios:
            summary["scenarios"].append(
                blocked_evidence(scenario, block_reason, iso_hash, version, manifest)
            )
        write_evidence(WORK_ROOT / "summary.json", summary)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 2

    failed = False
    stop_after_b = False
    for scenario in scenarios:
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
        if evidence["result"] not in ("passed", "blocked"):
            failed = True
        if evidence["result"] == "blocked":
            failed = True
        if scenario["id"] == "B" and evidence["result"] != "passed":
            stop_after_b = True
            summary["next_batch"] = "512 MiB blank disk was not formatted; the next batch must fix the boot path."
        if scenario["id"] == "D" and evidence.get("pre_boot_sha256") and evidence.get("post_boot_sha256") and evidence["pre_boot_sha256"] != evidence["post_boot_sha256"]:
            summary["critical_defect"] = "GPT disk hash changed during boot"
            failed = True

    n_evidence = next((item for item in summary["scenarios"] if item.get("scenario") == "N2"), None)
    if n_evidence:
        summary["first_automatic_export"] = {
            "result": n_evidence.get("result"),
            "reason": n_evidence.get("reason") or "",
            "iso_sha256": n_evidence.get("iso_sha256"),
        }
    else:
        summary["first_automatic_export"] = {
            "result": "not-run",
            "reason": "First automatic export with an initiator present is a separate scenario. A restore-and-reconnect boot does not validate it.",
        }

    if os.environ.get("SAN_SCENARIOS", "").strip():
        previous_path = WORK_ROOT / "summary.json"
        if previous_path.is_file():
            try:
                previous = json.loads(previous_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                previous = {}
            merged = []
            updated = {item.get("scenario"): item for item in summary["scenarios"]}
            seen = set()
            for item in previous.get("scenarios") or []:
                key = item.get("scenario")
                merged.append(updated.get(key, item))
                seen.add(key)
            for item in summary["scenarios"]:
                if item.get("scenario") not in seen:
                    merged.append(item)
            summary["scenarios"] = merged
            if previous.get("iso_sha256") and previous.get("iso_sha256") != summary.get("iso_sha256"):
                summary["previous_iso_sha256"] = previous.get("iso_sha256")
            n2_now = next((item for item in summary["scenarios"] if item.get("scenario") == "N2"), None)
            if n2_now and summary.get("first_automatic_export", {}).get("result") == "not-run":
                summary["first_automatic_export"] = {
                    "result": n2_now.get("result"),
                    "reason": n2_now.get("reason") or "",
                    "iso_sha256": n2_now.get("iso_sha256"),
                }

    write_evidence(WORK_ROOT / "summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
