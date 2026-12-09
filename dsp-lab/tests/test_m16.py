"""M1.6-specific regression tests: long model paths and synthetic overlay."""
import binascii
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
TARGET = LAB / "targets" / "stm32h743"
sys.path.insert(0, str(LAB))

from runtime import Store  # noqa: E402
from runtime.differential import guitar_block  # noqa: E402
from runtime.instance import FLOATS, Instance  # noqa: E402
from runtime.overlay import Overlay  # noqa: E402
from runtime.relocation import RelocatedOverlay, load_manifest  # noqa: E402


def loader_contract_errors(payload: bytes) -> list[str]:
    """Return the reasons amp_load() would reject this payload."""
    errors = []
    if len(payload) < 20 or len(payload) > 0x8000:
        errors.append(f"size {len(payload)} outside 20..32768")
    if len(payload) % 4 != 0:
        errors.append(f"size {len(payload)} is not a multiple of 4")
    if len(payload) < 20:
        return errors
    name_ptr, init_ptr, process_ptr, magic, next_ptr = struct.unpack_from(
        "<5I", payload, 0)
    end = 0x8000 + len(payload)
    if magic != 0x5555AAAA or next_ptr != 0:
        errors.append("descriptor magic/next mismatch")
    if not (0x8000 <= name_ptr < end):
        errors.append("name pointer escapes payload")
    if not (init_ptr & 1) or not (process_ptr & 1):
        errors.append("entry point without Thumb bit")
    if not (0x8000 <= (init_ptr & ~1) < end):
        errors.append("init pointer escapes payload")
    if not (0x8000 <= (process_ptr & ~1) < end):
        errors.append("process pointer escapes payload")
    return errors


class LongPathTests(unittest.TestCase):
    def test_amp4_bass_update_exceeds_default_budget(self):
        """M1.6 found a legitimate ~255k-instruction block path in AMP:4.

        This is not a test failure: it documents that the old 250k safety
        budget was too small for an extreme but valid parameter and that the
        runtime must account for this worst case.  The long path must still
        terminate and produce finite samples.
        """
        manifest_path = LAB / "reports" / "relocation" / "manifests" / "AMP_4.json"
        payload_path = LAB / "build" / "overlays" / "AMP_4_itcm.bin"
        if not manifest_path.is_file() or not payload_path.is_file():
            self.skipTest("AMP:4 local payload not generated")
        store = Store(ROOT)
        relocated = RelocatedOverlay.build(
            store, "AMP", 4, load_manifest(manifest_path), "itcm")
        instance = Instance.from_overlay(
            relocated, trace="full", budget=1000000, sdram=False)
        instance.init()
        model = store.describe("AMP", 4)
        raw = list(instance.values)
        bass_index = next(item["index"] for item in model["parameters"]
                          if item["name"] == "Bass")
        raw[bass_index] = 55
        instance.update(raw=raw)
        before = instance.machine.instructions
        output = instance.process_bytes(guitar_block(6))
        used = instance.machine.instructions - before
        self.assertGreater(used, 200000, f"expected the long path, used {used}")
        self.assertLess(used, 1000000)
        self.assertTrue(all(math.isfinite(value) for value in FLOATS.unpack(output)))


class SyntheticOverlayTests(unittest.TestCase):
    def _build(self):
        if shutil.which("arm-none-eabi-gcc") is None:
            self.skipTest("arm-none-eabi-gcc not available")
        out = LAB / "build" / "synthetic"
        out.mkdir(parents=True, exist_ok=True)
        payload = out / "m16_test_synthetic.bin"
        document = out / "m16_test_synthetic.json"
        result = subprocess.run(
            [sys.executable, "-B", str(LAB / "tools" / "build_synthetic_overlay.py"),
             "--out", str(payload), "--json-out", str(document)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(document.read_text(encoding="utf-8"))

    def _overlay(self, document):
        payload = Path(document["payload"]).read_bytes()
        name_ptr, init_ptr, process_ptr, magic, next_ptr = struct.unpack_from(
            "<5I", payload, 0)
        self.assertEqual((magic, next_ptr), (0x5555AAAA, 0))
        name_offset = name_ptr - 0x8000
        name = payload[name_offset:payload.find(b"\x00", name_offset)].decode()
        parameters = [dict(index=index, name=item["name"],
                           default=item["default"], max=item["max"])
                      for index, item in enumerate(document["parameters"])]
        module = dict(group="AMP", id=document["model_id"], size=len(payload),
                      base=0x8000, init=init_ptr, process=process_ptr,
                      name_pointer=name_ptr, embedded_name=name,
                      slot_state_capacity=6144, layout_sdram_capacity=0)
        model = dict(group="AMP", id=document["model_id"], display_name=name,
                     implementation="binary_overlay", parameters=parameters,
                     module=module)
        return Overlay(model, memoryview(payload))

    def _fill(self, kind, seed):
        values = []
        lcg = seed
        for index in range(128):
            lcg = (lcg * 1664525 + 1013904223) & 0xFFFFFFFF
            if kind == 0:
                value = 0.0
            elif kind == 1:
                value = 0.5 if index == 0 else 0.0
            elif kind == 2:
                value = (((lcg >> 8) & 0xFFFF) / 32768.0 - 1.0) * 0.25
            else:
                value = 0.2 if (index & 1) == 0 else -0.2
            values.append(value)
        return FLOATS.pack(*values)

    def test_selftest_crc_matches_firmware_expectation(self):
        document = self._build()
        instance = Instance.from_overlay(self._overlay(document), sdram=False)
        instance.init()
        # Firmware convention: CRC-32/ISO-HDLC, init 0xFFFFFFFF, xorout
        # 0xFFFFFFFF.  binascii.crc32 already applies both, so chain the
        # finalized value directly (starting at zero) instead of seeding the
        # accumulator with 0xFFFFFFFF and XORing again.  The old double
        # initialization produced 0x24344155 for these bytes; the firmware
        # value is 0xD5DCFBCB.  Verified against the C implementation in
        # tests/native/crc32_test.c.
        crc = 0
        for kind in range(4):
            output = instance.process_bytes(self._fill(kind, 0x12345678 + kind))
            crc = binascii.crc32(output, crc) & 0xFFFFFFFF
        self.assertEqual(crc, 0xD5DCFBCB)

    def _validate_loader_contract(self, document):
        """Mirror the checks in amp_load() for a generated fixture."""
        payload = Path(document["payload"]).read_bytes()
        self.assertEqual(len(payload), document["payload_size"])
        self.assertEqual(loader_contract_errors(payload), [])
        self.assertEqual(hashlib.sha256(payload).hexdigest(),
                         document["payload_sha256"])
        self.assertEqual(binascii.crc32(payload) & 0xFFFFFFFF,
                         document["payload_crc32"])
        self.assertEqual(document["base"], 0x8000)
        return payload

    def test_synthetic_fixture_satisfies_amp_load_contract(self):
        document = self._build()
        payload = self._validate_loader_contract(document)
        self.assertEqual(document["payload_size"] % 4, 0)
        self.assertEqual(document["payload_crc32"],
                         binascii.crc32(payload) & 0xFFFFFFFF)

        # A truncated payload must be rejected: amp_load() tests size & 3.
        bad = payload[:-1]
        self.assertIn("not a multiple of 4", " ".join(loader_contract_errors(bad)))

        # Rewriting a divider without the minus-one offset is not applicable
        # here, but a broken descriptor must also be rejected.
        broken = bytearray(payload)
        struct.pack_into("<I", broken, 12, 0xDEADBEEF)  # magic
        self.assertIn("descriptor magic/next mismatch",
                      loader_contract_errors(bytes(broken)))

    def test_synthetic_bypass_and_enable_are_passthrough(self):
        document = self._build()
        instance = Instance.from_overlay(self._overlay(document), sdram=False)
        instance.init()
        block = self._fill(3, 99)
        instance.update(bypass=1)
        self.assertEqual(instance.process_bytes(block), block)
        instance.update(bypass=0, enabled=0)
        self.assertEqual(instance.process_bytes(block), block)
        instance.update(enabled=1, bypass=0)
        self.assertNotEqual(instance.process_bytes(block), block)


if __name__ == "__main__":
    unittest.main()
