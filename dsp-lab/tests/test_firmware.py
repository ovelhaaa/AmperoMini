import os
from pathlib import Path
import subprocess
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
TARGET = LAB / "targets" / "stm32h743"
BUILD = TARGET / "build"
CHECK = TARGET / "tools" / "check_map.py"


@unittest.skipUnless(os.environ.get("AMPERO_LAB_TEST_FIRMWARE") == "1",
                     "set AMPERO_LAB_TEST_FIRMWARE=1 after building the firmware")
class FirmwareLayoutTests(unittest.TestCase):
    def test_linker_map(self):
        elf, mapping = BUILD / "firmware.elf", BUILD / "firmware.map"
        if not elf.is_file() or not mapping.is_file():
            self.skipTest("firmware has not been built locally")
        result = subprocess.run([sys.executable, "-B", str(CHECK),
                                 "--elf", str(elf), "--map", str(mapping)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("check_map: PASS", result.stdout)

    def test_state_slot_and_overlay_window(self):
        mapping = BUILD / "firmware.map"
        if not mapping.is_file():
            self.skipTest("firmware has not been built locally")
        text = mapping.read_text(errors="replace")
        self.assertIn(".amp_state", text)
        self.assertIn("0x2001b400", text.lower())
        self.assertIn("0x00008000", text.lower())


class ManifestInventoryTests(unittest.TestCase):
    def test_all_manifests_are_complete(self):
        import json

        manifests = sorted((LAB / "reports" / "relocation" / "manifests").glob("AMP_*.json"))
        if len(manifests) != 55:
            self.skipTest("manifests have not been generated locally")
        for path in manifests:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema"], "ampero-relocation-manifest/1")
            self.assertEqual(manifest["unresolved_critical"], [], path.name)
            self.assertTrue(manifest["strategy_fit"]["itcm"]["fits"], path.name)
            self.assertTrue(manifest["strategy_fit"]["axi"]["fits"], path.name)
            relocatable = [item for item in manifest["references"] if item["action"] == "relocate"]
            self.assertGreaterEqual(len(relocatable), 10, path.name)
            for item in relocatable:
                self.assertEqual(item["offset"] % 4, 0, path.name)
                self.assertIn(item["kind"], {"descriptor_name", "descriptor_init",
                                             "descriptor_process", "scatter_source",
                                             "scatter_function", "self_pointer_literal",
                                             "self_pointer_pool", "self_pointer_table"},
                              path.name)
