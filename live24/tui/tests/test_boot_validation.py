"""Batch A boot-validation guards. No disk and no LIO are touched."""

import json
import tempfile
import unittest
from pathlib import Path

from san_tui.autoboot import ensure_recorded
from san_tui.evolve import export_refusal, format_refusal, pick_data_disk
from san_tui.paths import SanPaths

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


if __name__ == "__main__":
    unittest.main()
