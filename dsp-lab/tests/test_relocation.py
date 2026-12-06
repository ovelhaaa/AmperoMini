import json
from pathlib import Path
import struct
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "tools")]

from analyze_relocation import classify, dynamic_probe
from runtime import Store
from runtime.differential import standard_sequence, validate
from runtime.relocation import STRATEGIES, relocate, sha256


class RelocationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store()
        cls.dynamic = dynamic_probe(cls.store, "AMP", 0, blocks=2)
        cls.manifest = classify(cls.store, "AMP", 0, dynamic=cls.dynamic)
        cls.overlay = cls.store.overlay("AMP", 0)
        cls.block = bytes(cls.overlay.code)

    def test_manifest_covers_every_reference_class(self):
        kinds = {item["kind"] for item in self.manifest["references"]}
        self.assertEqual(self.manifest["unresolved_critical"], [])
        for required in ("descriptor_name", "descriptor_init", "descriptor_process",
                         "scatter_source", "scatter_function", "self_pointer_literal",
                         "state_pointer", "pc_relative_offset", "constant_fp"):
            self.assertIn(required, kinds)
        relocated = [item for item in self.manifest["references"]
                     if item["action"] == "relocate"]
        self.assertGreaterEqual(len(relocated), 10)
        self.assertTrue(self.manifest["strategy_fit"]["itcm"]["fits"])
        self.assertTrue(self.manifest["strategy_fit"]["axi"]["fits"])
        self.assertEqual(self.manifest["origin"]["sha256"], self.overlay.descriptor["sha256"])

    def test_patch_offsets_are_words_inside_the_block(self):
        for item in self.manifest["references"]:
            self.assertEqual(item["offset"] % 4, 0)
            self.assertLess(item["offset"], self.manifest["origin"]["size"])

    def test_relocation_is_deterministic(self):
        first, first_report = relocate(self.block, self.manifest, STRATEGIES["itcm"]["base"])
        second, second_report = relocate(self.block, self.manifest, STRATEGIES["itcm"]["base"])
        self.assertEqual(first, second)
        self.assertEqual(first_report, second_report)
        self.assertEqual(sha256(first), first_report["sha256_relocated"])
        for patch in first_report["patches"]:
            self.assertEqual(struct.unpack_from("<I", first, patch["offset"])[0], patch["value"])
            self.assertEqual(struct.unpack_from("<I", self.block, patch["offset"])[0],
                             patch["previous"])

    def test_thumb_bit_is_preserved(self):
        relocated, report = relocate(self.block, self.manifest, STRATEGIES["axi"]["base"])
        for patch in report["patches"]:
            if patch["kind"] in ("descriptor_init", "descriptor_process", "scatter_function"):
                self.assertEqual(patch["previous"] & 1, patch["value"] & 1)

    def test_descriptor_points_into_the_new_block(self):
        relocated, _ = relocate(self.block, self.manifest, STRATEGIES["itcm"]["base"])
        base = STRATEGIES["itcm"]["base"]
        name, init, process, crc, nxt = struct.unpack_from("<5I", relocated)
        self.assertEqual(crc, 0x5555AAAA)
        self.assertEqual(nxt, 0)
        self.assertTrue(base <= name < base + len(relocated))
        self.assertTrue(base <= (init & ~1) < base + len(relocated))
        self.assertTrue(base <= (process & ~1) < base + len(relocated))
        self.assertEqual(init & 1, 1)
        self.assertEqual(process & 1, 1)

    def test_refuses_unresolved_reference(self):
        broken = json.loads(json.dumps(self.manifest))
        broken["unresolved_critical"] = [dict(offset=0x100, value=0x30000, kind="self_word")]
        with self.assertRaises(ValueError):
            relocate(self.block, broken, STRATEGIES["itcm"]["base"])

    def test_refuses_hash_mismatch(self):
        tampered = bytearray(self.block)
        tampered[0x100] ^= 0xFF
        with self.assertRaises(ValueError):
            relocate(bytes(tampered), self.manifest, STRATEGIES["itcm"]["base"])

    def test_refuses_capacity_overflow(self):
        with self.assertRaises(ValueError):
            relocate(self.block, self.manifest, STRATEGIES["itcm"]["base"], capacity=16)

    def test_itcm_and_axi_differ_only_by_base(self):
        itcm, report = relocate(self.block, self.manifest, STRATEGIES["itcm"]["base"])
        axi, _ = relocate(self.block, self.manifest, STRATEGIES["axi"]["base"])
        delta = STRATEGIES["axi"]["base"] - STRATEGIES["itcm"]["base"]
        for patch in report["patches"]:
            offset = patch["offset"]
            self.assertEqual(struct.unpack_from("<I", axi, offset)[0], patch["value"] + delta)
        untouched = set(range(0, len(itcm) - 3, 4)) - {patch["offset"] for patch in report["patches"]}
        for offset in sorted(untouched):
            self.assertEqual(itcm[offset:offset + 4], axi[offset:offset + 4])


class DifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store()
        cls.dynamic = dynamic_probe(cls.store, "AMP", 0, blocks=2)
        cls.manifest = classify(cls.store, "AMP", 0, dynamic=cls.dynamic)

    def test_priority_bit_exact_and_original_base_unmapped(self):
        result = validate(self.store, "AMP", 0, self.manifest, "itcm",
                          sequence=standard_sequence(2), sdram=False)
        self.assertTrue(result["bit_exact"], result.get("candidate_failure"))
        self.assertTrue(result["output_bit_exact"])
        self.assertTrue(result["state_bit_exact"])
        self.assertFalse(result["old_base_mapped"])
        self.assertEqual(result["max_abs_error"], 0.0)
        self.assertEqual(result["rmse"], 0.0)

    def test_sdram_window_not_required(self):
        result = validate(self.store, "AMP", 2, classify(
            self.store, "AMP", 2, dynamic=dynamic_probe(self.store, "AMP", 2, blocks=2)),
            "itcm", sequence=standard_sequence(1), sdram=False)
        self.assertTrue(result["bit_exact"])

    def test_axi_strategy_matches(self):
        manifest = classify(self.store, "AMP", 47,
                            dynamic=dynamic_probe(self.store, "AMP", 47, blocks=2))
        result = validate(self.store, "AMP", 47, manifest, "axi",
                          sequence=standard_sequence(1), sdram=False)
        self.assertTrue(result["bit_exact"])
