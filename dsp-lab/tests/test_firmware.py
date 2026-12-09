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


class RuntimeSourceContractTests(unittest.TestCase):
    """Guard the M1.6 contract at the source level as well as at run time."""

    def setUp(self):
        self.source = (TARGET / "src" / "overlay.c").read_text(encoding="utf-8")

    def function_body(self, name):
        start = self.source.index(f"bool {name}(")
        end = self.source.index("\n}\n", start)
        return self.source[start:end]

    def test_set_params_does_not_reset_state(self):
        body = self.function_body("amp_set_params")
        self.assertNotIn("zero_state", body)
        self.assertNotIn("amp_init_with_phase", body)
        self.assertNotIn("amp_param_bank_reset", body)
        self.assertIn("amp_param_bank_publish", body)

    def test_process_snapshots_parameters(self):
        start = self.source.index("bool amp_process(")
        end = self.source.index("\n}\n", start)
        body = self.source[start:end]
        self.assertIn("amp_param_bank_snapshot", body)
        self.assertNotIn("zero_state", body)

    def test_clock_plan_uses_valid_vco(self):
        header = (TARGET / "include" / "clock_plan.h").read_text(encoding="utf-8")
        system = (TARGET / "src" / "system.c").read_text(encoding="utf-8")
        registers = (TARGET / "include" / "registers.h").read_text(encoding="utf-8")
        self.assertIn("AMP_PLL_VCO_WIDE_MAX_HZ 836000000u", header)
        # HSE 400 MHz (default) and HSE 480 MHz (opt-in) plans.
        self.assertIn("value.n = 160u;", header)
        self.assertIn("value.p = 2u;", header)
        self.assertIn("value.n = 96u;", header)
        self.assertIn("value.p = 1u;", header)
        self.assertNotIn("960000000u", header)
        # Encoding must go through the minus-one helper, never a raw shift.
        self.assertIn("amp_clock_encode_divr(plan->n, plan->p, plan->q, plan->r)",
                      system)
        self.assertNotIn("RCC_PLL1DIVR = ((plan->n", system)
        self.assertIn("RCC_CFGR_SWS_PLL1_FIELD", system)
        self.assertNotIn("RCC_CFGR_SWS_MASK, RCC_CFGR_SWS_PLL1,", system)
        self.assertIn("PWR_D3CR_VOS_SCALE1 (2u << 14)", registers)
        self.assertIn("PWR_D3CR_VOS_SCALE2 (1u << 14)", registers)
