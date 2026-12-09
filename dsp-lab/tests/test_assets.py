"""Asset-profile and reproducibility tests.

The test-only profile must be buildable without any vendor payload, and a
strict profile must fail rather than emit a silently empty firmware allow-list.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
TARGET = LAB / "targets" / "stm32h743"
PREPARE = LAB / "tools" / "prepare_firmware_assets.py"
SYNTHETIC = LAB / "tools" / "build_synthetic_overlay.py"


def arm_gcc():
    return shutil.which("arm-none-eabi-gcc")


class SyntheticAssetTests(unittest.TestCase):
    def test_synthetic_profile_is_self_contained(self):
        if arm_gcc() is None:
            self.skipTest("arm-none-eabi-gcc not available")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            build = root / "synthetic"
            build.mkdir()
            payload = build / "synthetic_overlay.bin"
            document = build / "synthetic_overlay.json"
            result = subprocess.run(
                [sys.executable, "-B", str(SYNTHETIC), "--out", str(payload),
                 "--json-out", str(document)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            description = json.loads(document.read_text(encoding="utf-8"))
            self.assertLess(description["payload_size"], 1024,
                            "synthetic overlay must stay a tiny fixture")
            self.assertEqual(description["model_id"], 0xFF00)

            assets = root / "assets"
            result = subprocess.run(
                [sys.executable, "-B", str(PREPARE), "--models", "none",
                 "--synthetic-json", str(document), "--target-dir", str(assets),
                 "--profile", "test", "--require-count", "1"],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads(
                (assets / "amp_assets_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["count"], 1)
            self.assertEqual(manifest["profile"], "test")
            self.assertEqual(manifest["assets"][0]["model_id"], 0xFF00)
            source = (assets / "amp_assets.c").read_text(encoding="utf-8")
            self.assertIn("amp_params_65280", source)
            self.assertIn("Synthetic Loopback", source)
            self.assertLess(len(source), 20000)

    def test_strict_profile_refuses_empty_asset_set(self):
        result = subprocess.run(
            [sys.executable, "-B", str(PREPARE), "--models", "none",
             "--target-dir", str(LAB / "build" / "asset_strict_probe"),
             "--profile", "priority", "--require-count", "6"],
            capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no assets selected", result.stderr)


class BuiltAssetManifestTests(unittest.TestCase):
    def test_built_manifest_matches_sources(self):
        manifest = TARGET / "build" / "generated" / "assets" / "amp_assets_manifest.json"
        if not manifest.is_file():
            self.skipTest("firmware assets have not been built locally")
        document = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(document["schema"], "ampero-firmware-assets/1")
        profile = document.get("profile")
        if profile == "dev":
            # The dev profile explicitly permits an empty allow-list.
            self.assertGreaterEqual(document["count"], 0)
        else:
            self.assertGreater(document["count"], 0)
        self.assertEqual(len(document["assets"]), document["count"])
        for asset in document["assets"]:
            self.assertEqual(len(asset["sha256"]), 64)
            self.assertGreater(asset["size"], 0)
            self.assertEqual(len(asset["parameters"]), 15)


if __name__ == "__main__":
    unittest.main()
