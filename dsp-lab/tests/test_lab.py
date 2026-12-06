import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dsp-lab/tools"))

from audit import HEADER, SLOTS, TAG_OFFSET, inventory, parse, read_array, sha
from catalog import catalog, markdown


def fixture():
    data = bytearray(HEADER)
    cursor = 4
    for count, base, *_ in SLOTS.values():
        struct.pack_into("<I", data, cursor, count)
        cursor += 4
        for _ in range(count):
            block = struct.pack("<5I", 0, base + 21, base + 23, 0, 0) + b"\x70\x47" * 2
            struct.pack_into("<II", data, cursor, len(data) - 4, len(block))
            cursor += 8
            data.extend(block)
    data[TAG_OFFSET:HEADER] = b"MP50"
    fix_checksum(data)
    return data


def fix_checksum(data):
    struct.pack_into("<I", data, 0, sum(data[4:]) & 0xFFFFFFFF)


class PackageTests(unittest.TestCase):
    def test_read_array_and_terminator(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.c"
            for literals in ("1, 0xA", "1, /* , */ 0xA, 0,"):
                path.write_text(f"static const unsigned char a[2UL + 1] = {{ {literals} }};")
                self.assertEqual(read_array(path), b"\x01\x0a")
            path.write_text("unsigned char a[2UL + 1] = {1,2,3};")
            with self.assertRaisesRegex(ValueError, "terminator"):
                read_array(path)

    def test_all_records(self):
        entries = parse(fixture())
        self.assertEqual(len(entries), 248)
        self.assertEqual((entries[0]["offset"], entries[0]["init"]), (HEADER, 0x38015))
        self.assertEqual(entries[-1]["id"], 10)

    def test_inconsistent_header_checksum_and_count(self):
        for address, message in ((TAG_OFFSET, "header"), (100, "checksum"), (4, "count")):
            data = fixture()
            data[address] ^= 1
            if address == 4:
                fix_checksum(data)
            with self.assertRaisesRegex(ValueError, message):
                parse(data)

    def test_range_and_thumb_bit(self):
        for address, value, message in ((8, 0, "range"), (12, 0xFFFFFFFF, "range"),
                                        (HEADER + 4, 0x38014, "entry point")):
            data = fixture()
            struct.pack_into("<I", data, address, value)
            fix_checksum(data)
            with self.assertRaisesRegex(ValueError, message):
                parse(data)

    @unittest.skipUnless(importlib.util.find_spec("capstone"), "requires capstone")
    def test_thumb_entry_traversal(self):
        from thumb import report

        data = fixture()
        reports = report(data, parse(data)[:1])
        self.assertEqual(reports[0]["code_ranges_relative"], [[20, 24]])
        self.assertEqual(reports[0]["mnemonics"], {"bx": 2})


class RepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_array(ROOT / "Components/Effects/ADSP_Algor.c")
        cls.entries = parse(cls.data)

    def test_payload_and_disjoint_coverage(self):
        self.assertEqual(sha(self.data), "14f04b6c49a6b0cdfe6e6c93a2b7196cfd293a3ac16a9b61c94a7011f9b50431")
        cursor = HEADER
        for item in sorted(self.entries, key=lambda row: row["offset"]):
            self.assertEqual(item["offset"], cursor)
            cursor += item["size"]
        self.assertEqual(cursor, len(self.data))

    def test_catalog_matches_original_tables(self):
        result = catalog(ROOT, self.data, self.entries)
        saved = ROOT / "dsp-lab/catalog/algorithms.json"
        self.assertEqual(result, json.loads(saved.read_text(encoding="utf-8")))
        self.assertEqual(markdown(result), saved.with_suffix(".md").read_text(encoding="utf-8"))
        entries = {(e["group"], e["id"]): e for e in result["algorithms"]}
        self.assertEqual(len(entries), 317)
        amp = entries["AMP", 0]
        self.assertEqual((amp["display_name"], amp["module"]["embedded_name"]), ("Tweed Lux", "TweedLux"))
        self.assertEqual([param["default"] for param in amp["parameters"]], [33, 60, 50])
        self.assertIsNone(entries["CAB", 0]["module"])
        self.assertEqual(entries["CAB", 59]["resource"]["samples"], 1024)
        self.assertIsNone(entries["CAB", 60]["resource"])
        self.assertEqual(entries["RVB", 10]["module"]["embedded_name"], "Church")

    def test_inventory_matches_original_binaries(self):
        # Compare original binary metadata even after the lab is committed.
        actual = inventory(ROOT)
        saved = json.loads((ROOT / "dsp-lab/catalog/repository_inventory.json").read_text())
        self.assertEqual(actual["binary_files"], saved["binary_files"])


@unittest.skipUnless(os.environ.get("AMPERO_LAB_ZIG"), "set AMPERO_LAB_ZIG to run the PoC")
class ExecutionTests(unittest.TestCase):
    def test_reference_and_original_overlays(self):
        command = [sys.executable, "-B", str(ROOT / "dsp-lab/tools/poc.py"),
                   "--zig", os.environ["AMPERO_LAB_ZIG"], "--overlays"]
        actual = json.loads(subprocess.check_output(command, cwd=ROOT))
        expected = json.loads((ROOT / "dsp-lab/catalog/m00_execution.json").read_text())
        self.assertTrue(actual["passed"])
        self.assertEqual(actual["reference"], expected["reference"])
        for got, want in zip(actual["proprietary"], expected["proprietary"], strict=True):
            self.assertEqual(got["module"], want["module"])
            self.assertTrue(got["init_returned"])
            self.assertEqual(got["faults"], [])
            self.assertEqual(got["runs"], want["runs"])


if __name__ == "__main__":
    unittest.main()
