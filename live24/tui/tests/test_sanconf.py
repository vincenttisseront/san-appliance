"""Découverte SANCONF. Aucun disque n'est monté."""

import unittest

from san_tui.sanconf import (
    AMBIGUITY_REASON,
    candidate_diagnostics,
    decide_sanconf,
    parse_blkid_export,
    sanconf_candidates,
)


def record(path, label="SANCONF", uuid="u"):
    return {"DEVNAME": path, "LABEL": label, "UUID": uuid, "TYPE": "ext4"}


def volume(path, serial, ident=None):
    kernel = path.rsplit("/", 1)[-1]
    return {
        "path": path,
        "kernel": kernel,
        "id": ident or "/dev/disk/by-id/virtio-" + serial,
        "serial": serial,
        "wwn": "",
    }


class SanconfDiscoveryTests(unittest.TestCase):
    def test_zero_sanconf_candidates(self):
        records = parse_blkid_export("DEVNAME=/dev/vda\nLABEL=OTHER\nTYPE=ext4\n")
        candidates = sanconf_candidates(records, [volume("/dev/vda", "blank")])
        decision = decide_sanconf(candidates)
        self.assertEqual(decision["state"], "absent")
        self.assertIsNone(decision["selected"])
        self.assertEqual(decision["candidates"], [])

    def test_one_valid_candidate(self):
        records = [record("/dev/vda")]
        candidates = sanconf_candidates(records, [volume("/dev/vda", "only")])
        decision = decide_sanconf(candidates)
        self.assertEqual(decision["state"], "single")
        self.assertEqual(decision["selected"]["serial"], "only")
        self.assertEqual(decision["selected"]["path"], "/dev/vda")

    def test_two_valid_candidates_are_ambiguous(self):
        records = [record("/dev/vda", uuid="a"), record("/dev/vdb", uuid="b")]
        volumes = [volume("/dev/vda", "one"), volume("/dev/vdb", "two")]
        decision = decide_sanconf(sanconf_candidates(records, volumes))
        self.assertEqual(decision["state"], "ambiguous")
        self.assertIsNone(decision["selected"])
        self.assertEqual(decision["reason"], AMBIGUITY_REASON)
        self.assertEqual(len(decision["candidates"]), 2)

    def test_one_valid_and_one_invalid_candidate_are_still_ambiguous(self):
        records = [record("/dev/vda", uuid="good"), record("/dev/vdb", uuid="bad")]
        volumes = [volume("/dev/vda", "good"), volume("/dev/vdb", "bad")]
        decision = decide_sanconf(sanconf_candidates(records, volumes))
        self.assertEqual(decision["state"], "ambiguous")
        self.assertIsNone(decision["selected"])
        serials = sorted(item["serial"] for item in decision["candidates"])
        self.assertEqual(serials, ["bad", "good"])

    def test_duplicate_labels_with_different_serials(self):
        records = [record("/dev/vdb", uuid="b"), record("/dev/vda", uuid="a")]
        volumes = [volume("/dev/vda", "serial-a"), volume("/dev/vdb", "serial-b")]
        candidates = sanconf_candidates(records, volumes)
        decision = decide_sanconf(candidates)
        self.assertEqual(decision["state"], "ambiguous")
        self.assertIsNone(decision["selected"])
        text = candidate_diagnostics(candidates)
        self.assertIn("serial=serial-a", text)
        self.assertIn("serial=serial-b", text)
        self.assertIn("path=/dev/vda", text)
        self.assertIn("path=/dev/vdb", text)

    def test_duplicate_labels_with_identical_metadata(self):
        records = [record("/dev/vda", uuid="same"), record("/dev/vdb", uuid="same")]
        volumes = [
            volume("/dev/vda", "twin", ident="/dev/disk/by-id/virtio-twin"),
            volume("/dev/vdb", "twin", ident="/dev/disk/by-id/virtio-twin"),
        ]
        decision = decide_sanconf(sanconf_candidates(records, volumes))
        self.assertEqual(decision["state"], "ambiguous")
        self.assertIsNone(decision["selected"])
        self.assertEqual(len(decision["candidates"]), 2)
        self.assertEqual(decision["candidates"][0]["serial"], decision["candidates"][1]["serial"])

    def test_findfs_single_path_is_not_the_candidate_set(self):
        text = (
            "DEVNAME=/dev/vda\nLABEL=SANCONF\nUUID=a\nTYPE=ext4\n\n"
            "DEVNAME=/dev/vdb\nLABEL=SANCONF\nUUID=b\nTYPE=ext4\n"
        )
        candidates = sanconf_candidates(parse_blkid_export(text))
        self.assertEqual([item["path"] for item in candidates], ["/dev/vda", "/dev/vdb"])
        self.assertEqual(decide_sanconf(candidates)["state"], "ambiguous")


if __name__ == "__main__":
    unittest.main()
