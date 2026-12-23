"""Batch A boot-validation guards. No disk and no LIO are touched."""

import json
import tempfile
import unittest
from pathlib import Path

import os

from san_tui.autoboot import ensure_recorded
from san_tui.discover import initiator_from_login, record_initiator
from san_tui.evolve import export_refusal, format_refusal, pick_data_disk
from san_tui.iscsi import RecordingBackend, add_export, plan_export, restore
from san_tui.luks import mapper_name
from san_tui.netboot import load_network_plan, network_bootstrap_allowed
from san_tui.paths import SanPaths
from san_tui.persist import select_support

SIZE_511_MIB = 535822336
SIZE_512_MIB = 536870912
SIZE_513_MIB = 537919488


def disk(name, size, **overrides):
    volume = {
        "id": "/dev/disk/by-id/" + name,
        "kernel": name,
        "path": "/dev/" + name,
        "wwn": "naa." + name,
        "serial": name,
        "size": size,
        "block_size": 512,
        "mounts": [],
        "holders": [],
        "active": False,
        "boot": False,
        "kind": "block",
        "signature": "",
        "pttype": "",
    }
    volume.update(overrides)
    return volume


class FormatBoundaryTests(unittest.TestCase):
    def test_511_mib_is_too_small(self):
        reason = format_refusal(disk("blank511", SIZE_511_MIB))
        self.assertEqual(reason, "disque trop petit pour un support de données")

    def test_512_mib_blank_disk_is_eligible(self):
        self.assertIsNone(format_refusal(disk("blank512", SIZE_512_MIB)))

    def test_513_mib_blank_disk_is_eligible(self):
        self.assertIsNone(format_refusal(disk("blank513", SIZE_513_MIB)))

    def test_boot_disk_is_refused(self):
        reason = format_refusal(disk("boot", SIZE_513_MIB, boot=True, kernel="vda"))
        self.assertEqual(reason, "disque de boot refusé")

    def test_mounted_disk_is_refused(self):
        reason = format_refusal(disk("mounted", SIZE_513_MIB, mounts=["/mnt/data"]))
        self.assertEqual(reason, "disque occupé")

    def test_holder_disk_is_refused(self):
        reason = format_refusal(disk("held", SIZE_513_MIB, holders=["dm-0"]))
        self.assertEqual(reason, "disque occupé")

    def test_active_disk_is_refused(self):
        reason = format_refusal(disk("active", SIZE_513_MIB, active=True))
        self.assertEqual(reason, "disque occupé")

    def test_partition_device_is_refused(self):
        reason = format_refusal(disk("part", SIZE_513_MIB, kernel="vda1"))
        self.assertEqual(reason, "partition refusée")

    def test_gpt_signature_is_refused(self):
        reason = format_refusal(disk("gpt", SIZE_513_MIB, kernel="vda", signature="gpt", pttype="gpt"))
        self.assertEqual(reason, "disque non vierge")

    def test_dos_signature_is_refused(self):
        reason = format_refusal(disk("dos", SIZE_513_MIB, kernel="vda", signature="dos", pttype="dos"))
        self.assertEqual(reason, "disque non vierge")

    def test_pick_data_disk_chooses_the_largest_eligible_blank_disk(self):
        chosen, reason = pick_data_disk([
            disk("boot", SIZE_513_MIB, boot=True, kernel="vda"),
            disk("small", SIZE_511_MIB, kernel="vdb"),
            disk("mid", SIZE_512_MIB, kernel="vdc"),
            disk("large", SIZE_513_MIB, kernel="vdd"),
            disk("gpt", SIZE_513_MIB + 1024 * 1024, kernel="vde", signature="gpt"),
        ])
        self.assertIsNone(reason)
        self.assertEqual(chosen["id"], "/dev/disk/by-id/large")
        self.assertEqual(chosen["size"], SIZE_513_MIB)


class ExportSafetyTests(unittest.TestCase):
    def test_gpt_whole_disk_must_not_be_exportable(self):
        """Safety expectation. A failure is a production defect, not a reason to change export_refusal here."""
        volume = disk("gpt", SIZE_513_MIB, kernel="vda", signature="gpt", pttype="gpt")
        self.assertIsNotNone(
            export_refusal(volume),
            "GPT whole disk is exportable: export_refusal returned None",
        )

    def test_dos_whole_disk_must_not_be_exportable(self):
        volume = disk("dos", SIZE_513_MIB, kernel="vda", signature="dos", pttype="dos")
        self.assertIsNotNone(export_refusal(volume))

    def test_mbr_whole_disk_must_not_be_exportable(self):
        volume = disk("mbr", SIZE_513_MIB, kernel="vda", signature="dos", pttype="msdos")
        self.assertIsNotNone(export_refusal(volume))

    def test_filesystem_disk_must_not_be_exportable(self):
        volume = disk("ext4", SIZE_513_MIB, kernel="vda", signature="ext4", pttype="")
        self.assertEqual(export_refusal(volume), "disque non vierge")

    def test_unreadable_signature_must_not_be_exportable(self):
        volume = disk("unknown", SIZE_513_MIB, kernel="vda", signature=None, pttype="")
        self.assertEqual(export_refusal(volume), "signature inconnue")

    def test_blank_annotated_disk_remains_exportable(self):
        volume = disk("blank", SIZE_512_MIB, kernel="vdb", signature="", pttype="")
        self.assertIsNone(export_refusal(volume))

    def test_missing_partition_table_probe_must_not_be_exportable(self):
        volume = disk("unknown-pt", SIZE_512_MIB, kernel="vdb", signature="", pttype=None)
        self.assertEqual(export_refusal(volume), "table de partitions inconnue")

    def test_mounted_holder_active_partition_and_boot_are_not_exportable(self):
        self.assertEqual(export_refusal(disk("mounted", SIZE_512_MIB, mounts=["/mnt"])), "disque occupé")
        self.assertEqual(export_refusal(disk("held", SIZE_512_MIB, holders=["dm-0"])), "disque occupé")
        self.assertEqual(export_refusal(disk("active", SIZE_512_MIB, active=True)), "disque occupé")
        self.assertEqual(export_refusal(disk("part", SIZE_512_MIB, kernel="vda1")), "partition refusée")
        self.assertEqual(export_refusal(disk("boot", SIZE_512_MIB, boot=True)), "disque de boot refusé")

    def test_free_form_device_path_is_not_exportable(self):
        volume = disk("blank", SIZE_512_MIB, kernel="vdb")
        volume["id"] = "/dev/vdb"
        self.assertEqual(export_refusal(volume), "identifiant stable manquant")


class RecordedExportTests(unittest.TestCase):
    def test_empty_initiator_list_creates_no_export(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        paths.conf.mkdir(parents=True)
        paths.etc.mkdir(parents=True)
        (paths.conf / "chosen.json").write_text(json.dumps({
            "version": 2,
            "conf": {"id": "/dev/disk/by-id/conf"},
        }), encoding="utf-8")
        (paths.etc / "network.json").write_text(json.dumps({
            "admin": {"iface": "admin0", "address": "192.168.10.10/24"},
            "storage": {"iface": "stor0", "address": "10.1.0.10/24"},
            "storages": [{"iface": "stor0", "address": "10.1.0.10/24"}],
        }), encoding="utf-8")
        result = ensure_recorded(
            paths,
            [disk("data", SIZE_512_MIB, kernel="vdb")],
            [],
            [],
            modules_nvme=False,
        )
        self.assertEqual(result["exports"], "aucun initiateur")
        self.assertFalse((paths.conf / "exports.json").is_file())
        self.assertFalse((paths.conf / "secrets.json").is_file())

    def test_missing_initiator_leaves_new_layout_pending(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        paths.conf.mkdir(parents=True)
        paths.etc.mkdir(parents=True)
        (paths.conf / "chosen.json").write_text(json.dumps({
            "version": 2,
            "conf": {"id": "/dev/disk/by-id/conf"},
        }), encoding="utf-8")
        (paths.etc / "network.json").write_text(json.dumps({
            "admin": {"iface": "admin0", "address": "192.168.10.10/24"},
            "storage": {"iface": "stor0", "address": "10.1.0.10/24"},
            "storages": [{"iface": "stor0", "address": "10.1.0.10/24"}],
        }), encoding="utf-8")
        result = ensure_recorded(
            paths,
            [disk("data", SIZE_512_MIB, kernel="vdb")],
            [],
            [],
            modules_nvme=False,
        )
        created = result.get("created") or {}
        self.assertEqual(result["exports"], "aucun initiateur")
        self.assertEqual(result.get("layout"), "aucun initiateur")
        self.assertTrue(created.get("pending"))
        self.assertFalse(created.get("raid"))
        self.assertFalse(created.get("lvm"))
        self.assertFalse((paths.conf / "raid.json").is_file())
        self.assertFalse((paths.conf / "lvm.json").is_file())
        self.assertFalse((paths.conf / "exports.json").is_file())

    def test_recorded_layout_is_left_for_restore_without_initiator(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        paths.conf.mkdir(parents=True)
        paths.etc.mkdir(parents=True)
        (paths.conf / "chosen.json").write_text(json.dumps({
            "version": 2,
            "conf": {"id": "/dev/disk/by-id/conf"},
        }), encoding="utf-8")
        (paths.etc / "network.json").write_text(json.dumps({
            "admin": {"iface": "admin0", "address": "192.168.10.10/24"},
            "storage": {"iface": "stor0", "address": "10.1.0.10/24"},
            "storages": [{"iface": "stor0", "address": "10.1.0.10/24"}],
        }), encoding="utf-8")
        raid = {"version": 1, "arrays": []}
        lvm = {"version": 1, "groups": [{"name": "sanvg", "pvs": ["/dev/disk/by-id/data"], "lvs": ["sanlv"]}]}
        (paths.conf / "raid.json").write_text(json.dumps(raid), encoding="utf-8")
        (paths.conf / "lvm.json").write_text(json.dumps(lvm), encoding="utf-8")
        result = ensure_recorded(
            paths,
            [disk("data", SIZE_512_MIB, kernel="vdb")],
            [],
            [],
            modules_nvme=False,
        )
        created = result.get("created") or {}
        self.assertFalse(created.get("pending"))
        self.assertFalse(created.get("raid"))
        self.assertFalse(created.get("lvm"))
        self.assertEqual(json.loads((paths.conf / "lvm.json").read_text(encoding="utf-8")), lvm)
        self.assertEqual(json.loads((paths.conf / "raid.json").read_text(encoding="utf-8")), raid)

    def test_seen_initiator_records_new_layout(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        paths.conf.mkdir(parents=True)
        paths.etc.mkdir(parents=True)
        (paths.conf / "chosen.json").write_text(json.dumps({
            "version": 2,
            "conf": {"id": "/dev/disk/by-id/conf"},
        }), encoding="utf-8")
        (paths.etc / "network.json").write_text(json.dumps({
            "admin": {"iface": "admin0", "address": "192.168.10.10/24"},
            "storage": {"iface": "stor0", "address": "10.1.0.10/24"},
            "storages": [{"iface": "stor0", "address": "10.1.0.10/24"}],
        }), encoding="utf-8")
        result = ensure_recorded(
            paths,
            [disk("data", SIZE_512_MIB, kernel="vdb")],
            ["iqn.2026-11.local.client:host"],
            [],
            modules_nvme=False,
        )
        created = result.get("created") or {}
        self.assertFalse(created.get("pending"))
        self.assertTrue((paths.conf / "raid.json").is_file())
        self.assertTrue((paths.conf / "lvm.json").is_file())
        self.assertTrue((paths.conf / "exports.json").is_file())
        lvm = json.loads((paths.conf / "lvm.json").read_text(encoding="utf-8"))
        self.assertEqual(lvm["groups"][0]["name"], "sanvg")
        self.assertEqual(lvm["groups"][0]["pvs"], ["/dev/disk/by-id/data"])
        exports = json.loads((paths.conf / "exports.json").read_text(encoding="utf-8"))
        self.assertEqual(
            exports["targets"][0]["volume"]["id"],
            "/dev/disk/by-id/dm-name-sanvg-sanlv",
        )
        self.assertIsNone(exports["targets"][0]["volume"]["size"])


class NetworkBootstrapTests(unittest.TestCase):
    def test_accepted_sanconf_without_exports_permits_network_bootstrap(self):
        allowed, reason = network_bootstrap_allowed({"ok": True, "reason": "identifiant conforme"})
        self.assertTrue(allowed)
        self.assertEqual(reason, "support accepté")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        paths.conf.mkdir(parents=True)
        paths.etc.mkdir(parents=True)
        (paths.etc / "network.json").write_text(json.dumps({
            "admin": {"iface": "ens3", "address": ""},
            "storage": {"iface": "ens4", "address": ""},
        }), encoding="utf-8")
        plan, source = load_network_plan(paths)
        self.assertEqual(source, "network.json")
        self.assertEqual(plan["storage"]["address"], "10.1.0.10/24")
        self.assertEqual(plan["admin"]["address"], "192.168.10.10/24")
        self.assertFalse((paths.conf / "exports.json").is_file())

    def test_invalid_sanconf_does_not_permit_network_bootstrap(self):
        allowed, reason = network_bootstrap_allowed({
            "ok": False,
            "reason": "support de conf illisible",
        })
        self.assertFalse(allowed)
        self.assertEqual(reason, "support de conf illisible")

    def test_ambiguous_sanconf_does_not_permit_network_bootstrap(self):
        allowed, _reason = network_bootstrap_allowed({
            "ok": False,
            "reason": "plusieurs supports étiquetés SANCONF",
        })
        self.assertFalse(allowed)

    def test_diagnostic_does_not_permit_network_bootstrap(self):
        allowed, reason = network_bootstrap_allowed({"ok": True}, diagnostic=True)
        self.assertFalse(allowed)
        self.assertEqual(reason, "diagnostic")


class InitiatorDiscoveryTests(unittest.TestCase):
    def test_login_payload_yields_initiator_iqn(self):
        payload = b"\x43\x00InitiatorName=iqn.2026-11.local.client:host\x00TargetName=iqn.2026-11.local.san:disk0\x00"
        self.assertEqual(initiator_from_login(payload), "iqn.2026-11.local.client:host")

    def test_discovery_writes_seen_initiators(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        paths.ensure_runtime()
        paths.conf.mkdir(parents=True)
        record_initiator(paths, "iqn.2026-11.local.client:host")
        seen = (paths.conf / "seen-initiators").read_text(encoding="utf-8")
        self.assertIn("iqn.2026-11.local.client:host", seen.split())
        auto = json.loads((paths.run / "auto-boot.json").read_text(encoding="utf-8"))
        self.assertIn("iqn.2026-11.local.client:host", auto["initiators"])
        self.assertFalse((paths.conf / "exports.json").is_file())
        self.assertFalse((paths.conf / "lvm.json").is_file())


class _RestoreProbe:
    def __init__(self, volumes):
        self.volumes = list(volumes)

    def list_volumes(self):
        return list(self.volumes)

    def get_volume(self, stable_id):
        needle = stable_id.split("/")[-1]
        for item in self.volumes:
            if item["id"] == stable_id or item["id"].endswith("/" + needle):
                return item
        return None

    def list_interfaces(self):
        return [{"name": "stor0", "addresses": ["10.1.0.10/24"], "operstate": "up", "mac": "02:00:00:00:00:02"}]

    def interface_has_address(self, iface, address):
        return iface == "stor0" and address == "10.1.0.10"

    def firmware(self):
        return {"bios_version": "1.2.3", "product_name": "test"}


class CryptHeldRestoreTests(unittest.TestCase):
    def _record_export(self, paths, conf, data):
        select_support(paths, "conf", conf, conf["id"])
        plan = {
            "admin": {"iface": "admin0", "address": "192.168.10.10/24"},
            "storage": {"iface": "stor0", "address": "10.1.0.10/24"},
        }
        target = plan_export(
            data, {"address": "10.1.0.10"}, "iqn.2026-11.local.san:disk0",
            "iqn.2026-11.local.client:host", "client1",
        )
        add_export(paths, plan, target, "chap-secret-ok", data["id"])

    def _use_crypt_map(self, tmp, volume, mapped):
        map_path = Path(tmp.name) / "crypt-open.json"
        map_path.write_text(json.dumps({volume["id"]: str(mapped)}), encoding="utf-8")
        previous = os.environ.get("SAN_CRYPT_MAP")
        os.environ["SAN_CRYPT_MAP"] = str(map_path)

        def restore_env():
            if previous is None:
                os.environ.pop("SAN_CRYPT_MAP", None)
            else:
                os.environ["SAN_CRYPT_MAP"] = previous

        self.addCleanup(restore_env)

    def test_crypt_opened_lv_remains_exportable(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        conf = disk("conf", SIZE_512_MIB, kernel="vda")
        data = disk("dm-name-sanvg-sanlv", SIZE_512_MIB, kernel="dm-0", path="/dev/dm-0")
        self._record_export(paths, conf, data)
        mapped = Path(tmp.name) / mapper_name(data)
        mapped.write_text("crypt\n", encoding="utf-8")
        self._use_crypt_map(tmp, data, mapped)
        held = dict(data)
        held["holders"] = ["dm-1"]
        held["active"] = True
        backend = RecordingBackend()
        report = restore(paths, _RestoreProbe([conf, held]), backend)
        self.assertEqual(backend.applied, ["iqn.2026-11.local.san:disk0"])
        self.assertEqual(report["exported"], ["iqn.2026-11.local.san:disk0"])

    def test_held_volume_without_crypt_map_is_refused(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        conf = disk("conf", SIZE_512_MIB, kernel="vda")
        data = disk("dm-name-sanvg-sanlv", SIZE_512_MIB, kernel="dm-0", path="/dev/dm-0")
        self._record_export(paths, conf, data)
        previous = os.environ.get("SAN_CRYPT_MAP")
        os.environ["SAN_CRYPT_MAP"] = str(Path(tmp.name) / "missing-crypt-open.json")

        def restore_env():
            if previous is None:
                os.environ.pop("SAN_CRYPT_MAP", None)
            else:
                os.environ["SAN_CRYPT_MAP"] = previous

        self.addCleanup(restore_env)
        held = dict(data)
        held["holders"] = ["dm-1"]
        held["active"] = True
        backend = RecordingBackend()
        report = restore(paths, _RestoreProbe([conf, held]), backend)
        self.assertEqual(backend.applied, [])
        self.assertEqual(report["skipped"][0]["reason"], "volume actif refusé")

    def test_foreign_holder_is_not_treated_as_crypt(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = SanPaths(tmp.name)
        conf = disk("conf", SIZE_512_MIB, kernel="vda")
        data = disk("dm-name-sanvg-sanlv", SIZE_512_MIB, kernel="dm-0", path="/dev/dm-0")
        self._record_export(paths, conf, data)
        expected = Path(tmp.name) / mapper_name(data)
        expected.write_text("crypt\n", encoding="utf-8")
        self._use_crypt_map(tmp, data, expected)
        held = dict(data)
        held["holders"] = ["md0"]
        held["active"] = True
        backend = RecordingBackend()
        report = restore(paths, _RestoreProbe([conf, held]), backend)
        self.assertEqual(backend.applied, [])
        self.assertEqual(report["skipped"][0]["reason"], "volume actif refusé")


if __name__ == "__main__":
    unittest.main()
