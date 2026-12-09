import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "tools")]

from benchmark import input_block
from render import events, render
from runtime import DSPFault, Instance, Store
from runtime.emulator import Machine
from runtime.instance import FLOATS
from runtime.memory_map import AUDIO, STACK
from runtime.overlay import Overlay
from runtime.parameters import knobs, presentation
from runtime.signal_chain import Chain
from runtime.wav import decode, encode


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store()

    def fresh(self, group="AMP", number=0):
        instance = Instance(self.store, group, number)
        instance.init()
        return instance

    def test_package_cache_and_parameter_domains(self):
        self.assertIs(self.store.data, Store().data)
        model = self.store.describe("AMP", 2)
        self.assertEqual(presentation(model)["Bright"], {0: "Off", 1: "On"})
        self.assertEqual(knobs(model, friendly={"Bright": "on"})[-1], 1)
        with self.assertRaises(ValueError):
            knobs(model, friendly={"Bright": 100})
        dly = self.store.describe("DLY", 11)
        self.assertEqual(knobs(dly)[2], 280)
        with self.assertRaisesRegex(ValueError, "0..10"):
            knobs(dly, friendly={"Time Sync": 1})
        with self.assertRaisesRegex(ValueError, "sound_clone_overlay"):
            self.store.overlay("AMP", 55)

    def test_multi_block_reset_isolation_and_lifecycle(self):
        reference = self.fresh()
        a, b = self.fresh(), self.fresh()
        blocks = [input_block(i) for i in range(128, 135)]
        expected = [reference.process_bytes(block) for block in blocks]
        for block, want in zip(blocks, expected):
            b.process_bytes(input_block(256))
            self.assertEqual(a.process_bytes(block), want)
        a.reset()
        self.assertEqual([a.process_bytes(block) for block in blocks], expected)
        a.reset()
        fresh_block_3 = a.process_bytes(blocks[3])
        self.assertNotEqual(fresh_block_3, expected[3])
        a.reinit()
        self.assertEqual(a.block, 1)
        a.change_model("AMP", 2)
        with self.assertRaises(RuntimeError):
            a.process_bytes(blocks[0])
        a.init()
        a.destroy()
        with self.assertRaises(RuntimeError):
            a.reset()

    def test_live_changes_and_enable(self):
        baseline = self.fresh()
        changed = self.fresh()
        x = input_block(129)
        self.assertEqual(baseline.process_bytes(x), changed.process_bytes(x))
        changed.update(friendly={"Volume": 70}, tempo=600)
        first = baseline.process_bytes(x)
        second = changed.process_bytes(x)
        self.assertNotEqual(first, second)
        self.assertEqual(changed.block, 2)
        changed.update(enabled=False, bypass=1)
        self.assertEqual(changed.process_bytes(x), x)
        changed.update(enabled=True, bypass=1)
        self.assertNotEqual(changed.process_bytes(x), x)

    def test_control_surface_metadata_and_diagnostics(self):
        instance = self.fresh()
        metadata = instance.parameter_metadata()
        self.assertEqual(metadata[0]["index"], 0)
        self.assertEqual(metadata[0]["name"], "Volume")
        self.assertEqual(metadata[0]["max"], 100)
        instance.set_control(enabled=1, bypass=1, tempo=600)
        diagnostics = instance.diagnostics()
        self.assertEqual(diagnostics["id"], 0)
        self.assertEqual(diagnostics["bypass"], 1)
        self.assertEqual(diagnostics["tempo"], 600)
        self.assertIn("guard_backend", diagnostics["machine"])

    def test_live_update_preserves_dtcm_state(self):
        from runtime.memory_map import AMP_STATE_BASE, AMP_STATE_SIZE
        instance = self.fresh()
        x = input_block(140)
        instance.process_bytes(x)
        before = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
        machine = instance.machine
        instance.update(friendly={"Volume": 70})
        after = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
        self.assertIs(instance.machine, machine)
        self.assertEqual(before, after)
        # A full reset is a different, explicit operation.
        instance.reset()
        reset_state = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
        self.assertNotEqual(before, reset_state)

    def test_chain_and_padding(self):
        amp, nr = self.fresh(), self.fresh("NR")
        chain = Chain([("NR", nr), ("AMP", amp)], nr_sidechain=True)
        samples = list(FLOATS.unpack(input_block(131))) + [0.4, -0.2]
        result = render(samples, chain, {1: [("AMP", {"friendly": {"Volume": 60}})]})
        self.assertEqual((len(result), amp.block, nr.block), (130, 2, 2))
        self.assertEqual(amp.values[0], 60)

    def test_cli_roundtrip_and_cab_backend(self):
        with TemporaryDirectory() as tmp:
            source, output, autom = (Path(tmp) / name for name in ("input.wav", "output.wav", "a.json"))
            source.write_bytes(encode([.1, .4] * 65)[0])
            autom.write_text('[{"block":1,"stage":"AMP","friendly":{"Volume":70}}]')
            args = [sys.executable, "-B", str(LAB / "tools/render.py")]
            render_args = ["--input", str(source), "--output", str(output), "--amp", "0",
                           "--automation", str(autom), "--set", "Volume=40"]
            result = json.loads(subprocess.check_output(args + render_args))
            self.assertEqual((result["frames"], result["blocks"]), (65, 2))
            self.assertEqual(result["stages"]["AMP"]["params"], [40, 60, 50])
            self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(), result["output_sha256"])
            if shutil.which("gcc"):
                # M1.5 opens the CAB path through a locally built corrected copy.
                cabbed = subprocess.run(args + render_args + ["--cab", "0"], capture_output=True)
                self.assertEqual(cabbed.returncode, 0, cabbed.stderr)
                payload = json.loads(cabbed.stdout)
                self.assertEqual(payload["stages"]["CAB"]["backend"], "original")
                self.assertTrue(payload["stages"]["CAB"]["experimental_variant"])
                self.assertEqual(payload["frames"], 65)
            autom.write_text('[{"block":2,"stage":"AMP","enabled":false}]')
            with self.assertRaises(ValueError):
                events(autom, {"AMP"}, 2)


class GuardTests(unittest.TestCase):
    def machine(self, instructions, trace="reduced", budget=32):
        base = 0x30000
        code = bytes(20) + struct.pack(f"<{len(instructions)}H", *instructions)
        overlay = Overlay({"id": 0, "group": "AMP", "display_name": "test",
                           "module": dict(base=base, group="AMP", size=len(code),
                                          slot_state_capacity=6144, layout_sdram_capacity=262144)},
                          memoryview(code))
        return Machine(overlay, trace=trace, budget=budget), base + 21

    def scenarios(self):
        # Thumb encodings in fixtures are harness instructions, independent of the firmware.
        for code, arg, reason in (
            ([0x6001, 0x4770], AUDIO + 510, "logical_padding"),  # str r1,[r0] crosses audio end
            ([0x6801, 0x4770], AUDIO - 4, "logical_padding"),   # ldr r1,[r0] in same page
            ([0x6001, 0x4770], 0x30014, "permission"),
            ([0x6801, 0x4770], 0x60000000, "unclassified_address"),
            ([0x4700, 0x4770], 0x30001, "execution_outside_overlay"),
            ([0x4685, 0x4770], STACK - 4, "unbalanced_stack"),
            ([0xE7FE], 0, "instruction_budget"),
        ):
            machine, entry = self.machine(code)
            with self.assertRaises(DSPFault) as caught:
                machine.call(entry, "test", 7, arg, 42)
            report = caught.exception.report
            self.assertEqual(report["reason"], reason)
            self.assertEqual((report["phase"], report["block"]), ("test", 7))
            self.assertIn("r0", report["registers"])
        machine, entry = self.machine([0x4780, 0x4770], trace="full")  # blx r0
        with self.assertRaises(DSPFault):
            machine.call(entry, "test", 0, 0x60000001)
        self.assertIn(0x60000000, machine.stats()["external_targets"])
        self.assertIn((entry & ~1, 0x60000000), machine.stats()["indirect_targets"])

    def test_guard_python(self):
        with patch.dict(os.environ, {"AMPERO_LAB_NATIVE_GUARD": "0"}):
            self.scenarios()

    @unittest.skipUnless(os.environ.get("AMPERO_LAB_TEST_NATIVE"), "native guard test opt-in")
    def test_guard_native_and_equivalence(self):
        with patch.dict(os.environ, {"AMPERO_LAB_NATIVE_GUARD": "1"}):
            self.scenarios()
            native = Instance(Store(), "AMP", 0)
            native.init()
            self.assertEqual(native.machine.stats()["guard_backend"], "native")
            result = [native.process_bytes(input_block(i)) for i in range(128, 136)]
        with patch.dict(os.environ, {"AMPERO_LAB_NATIVE_GUARD": "0"}):
            python = Instance(Store(), "AMP", 0, trace="full")
            python.init()
            self.assertEqual(result, [python.process_bytes(input_block(i)) for i in range(128, 136)])
            self.assertTrue(python.machine.stats()["indirect_targets"])


class WaveTests(unittest.TestCase):
    def test_float_headroom_and_pcm24_clipping(self):
        samples = [-1.5, 1.75, -.25, .125]
        payload, clipped = encode(samples)
        self.assertEqual(clipped, 0)
        self.assertEqual(decode(payload), (samples, 2))
        payload, clipped = encode(samples, "pcm24")
        self.assertEqual(clipped, 2)
        self.assertEqual(decode(payload)[0], [-1, 1 - 2**-23, -.25, .125])

    def test_pcm16_mono_and_rate_rejection(self):
        def file(rate):
            fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16)
            body = b"WAVE" + fmt + struct.pack("<4sI2h", b"data", 4, -32768, 16384)
            return b"RIFF" + struct.pack("<I", len(body)) + body
        self.assertEqual(decode(file(44100)), ([-1, -1, .5, .5], 1))
        with self.assertRaises(ValueError):
            decode(file(48000))
        with self.assertRaises(ValueError):
            decode(file(44100)[:-1])

    def test_float_extensible_container(self):
        tail = bytes.fromhex("00001000800000aa00389b71")
        fmt = struct.pack("<4sIHHIIHHHHII12s", b"fmt ", 40, 0xFFFE, 2, 44100,
                          352800, 8, 32, 22, 32, 3, 3, tail)
        body = b"WAVE" + fmt + struct.pack("<4sI2f", b"data", 8, -1.5, .5)
        data = b"RIFF" + struct.pack("<I", len(body)) + body
        self.assertEqual(decode(data), ([-1.5, .5], 2))


@unittest.skipUnless(os.environ.get("AMPERO_LAB_TEST_NATIVE"), "requires ar")
class CabinetProbeTests(unittest.TestCase):
    def test_original_cmsis_member_bounds(self):
        from probe_cab import probe

        cases = probe()["cases"]
        self.assertTrue(cases[0]["output_matches_control"])
        self.assertEqual(cases[1]["first_violation"]["address"], "0x21001400")
