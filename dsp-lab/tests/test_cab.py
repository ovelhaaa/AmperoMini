"""Reference tests for the CAB host harness, patches and portable CAB.

The tests compile the host harness with the local gcc (skipped cleanly when gcc
is unavailable), drive the four variants through ctypes and compare the
measured output with a float64 direct convolution of the Q23 IR.  No vendor
binary is copied; the CMSIS archive and the factory IR bank are only read.
"""
from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import sys
from pathlib import Path
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dsp-lab/tools"))

import cab_build
import cab_model as model

HAS_GCC = shutil.which("gcc") is not None


def synthetic_ir() -> np.ndarray:
    """Deterministic small Q23 IR used for the convolution comparisons."""
    ir = np.zeros(model.IR_TAPS, dtype=np.int32)
    ir[0] = int(0.5 * 2 ** 23)
    ir[1] = int(-0.25 * 2 ** 23)
    ir[2] = int(0.125 * 2 ** 23)
    ir[63] = int(0.0625 * 2 ** 23)
    ir[64] = int(0.03125 * 2 ** 23)
    ir[100] = int(0.02 * 2 ** 23)
    ir[255] = int(0.01 * 2 ** 23)
    ir[1023] = int(0.005 * 2 ** 23)
    return ir


def random_ir(seed: int = 11, taps: int = 256, scale: float = 0.02) -> np.ndarray:
    generator = np.random.default_rng(seed)
    ir = np.zeros(model.IR_TAPS, dtype=np.int32)
    ir[:taps] = (generator.standard_normal(taps) * scale * 2 ** 23).astype(np.int32)
    return ir


@unittest.skipUnless(HAS_GCC, "gcc is not available")
class CabHarnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.build = cab_build.ensure_built()
        except cab_build.BuildError as error:
            raise unittest.SkipTest(f"host build failed: {error}") from error
        cls.variants = {name: model.CabVariant(name) for name in model.VARIANTS}

    # ---- source integrity ------------------------------------------------
    def test_vendor_source_unmodified(self) -> None:
        source_hash = model.sha256_file(model.VENDOR_SOURCE)
        generated = (model.CAB / "cabinet_ir_host.c").read_text(encoding="utf-8")
        match = re.search(r"Source SHA-256: ([0-9a-f]{64})", generated)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), source_hash)
        if shutil.which("git"):
            result = subprocess.run(
                ["git", "-C", str(ROOT), "diff", "--quiet", "--", "Components/Effects/cabinet_ir.c"],
                check=False,
            )
            self.assertEqual(result.returncode, 0, "vendor cabinet_ir.c differs from git index")

    def test_generated_copy_keeps_algorithm(self) -> None:
        generated = (model.CAB / "cabinet_ir_host.c").read_text(encoding="utf-8")
        # The whole original body must still be present apart from the two
        # patched sites and the documented harness substitutions.
        for marker in ("void complex_mul_and_add", "void LoadIR_File", "void IR_CAB_IR_process",
                       "MicPhoneTypeSelect", "calcPeakFilterCoeff", "highpass", "lowpass"):
            self.assertIn(marker, generated)
        self.assertIn("CAB_PATCH_COMPLEX_COUNT", generated)
        self.assertIn("CAB_PATCH_DISABLE_BOUNDS", generated)

    # ---- CMSIS reference primitives -------------------------------------
    def test_reference_fft_matches_numpy(self) -> None:
        library = self.variants["p11"].lib
        float_ptr = ctypes.POINTER(ctypes.c_float)

        class CfftInstance(ctypes.Structure):
            _fields_ = [("fftLen", ctypes.c_uint16),
                        ("pTwiddle", ctypes.c_void_p),
                        ("pBitRevTable", ctypes.c_void_p),
                        ("bitRevLength", ctypes.c_uint16)]

        library.arm_cfft_f32.argtypes = [ctypes.POINTER(CfftInstance), float_ptr,
                                         ctypes.c_uint8, ctypes.c_uint8]
        cfft = CfftInstance.in_dll(library, "arm_cfft_sR_f32_len128")
        generator = np.random.default_rng(5)
        values = (generator.standard_normal(128) + 1j * generator.standard_normal(128)).astype(np.complex64)
        buffer = np.empty(256, dtype=np.float32)
        buffer[0::2] = values.real
        buffer[1::2] = values.imag
        library.arm_cfft_f32(ctypes.byref(cfft), buffer.ctypes.data_as(float_ptr), 0, 1)
        measured = buffer[0::2] + 1j * buffer[1::2]
        reference = np.fft.fft(values.astype(np.complex128))
        self.assertLess(float(np.max(np.abs(measured - reference))), 1e-3)
        library.arm_cfft_f32(ctypes.byref(cfft), buffer.ctypes.data_as(float_ptr), 1, 1)
        restored = buffer[0::2] + 1j * buffer[1::2]
        self.assertLess(float(np.max(np.abs(restored - values.astype(np.complex128)))), 1e-5)

    # ---- buffer bounds ---------------------------------------------------
    def test_complex_count_bound_patch(self) -> None:
        expectations = {"p00": True, "p10": False, "p01": True, "p11": False}
        for name, variant in self.variants.items():
            self.assertEqual(variant.patches[0], 1 if name in ("p10", "p11") else 0)
            variant.default_knobs()
            variant.set_ir_q23(synthetic_ir())
            variant.guards_fill()
            variant.init()
            variant.process_block(model.impulse(64), module_switch=1)
            damage = variant.guard_damage()
            if expectations[name]:
                self.assertIn("tmp_mul_add", [item.name for item in damage])
                self.assertGreater(len(damage), 0)
            else:
                self.assertEqual(damage, [], f"{name}: unexpected guard damage {damage}")
        self.assertEqual(self.variants["p11"].lib.cab_guard_count(), 32)

    def test_disable_bounds_patch_guard_page(self) -> None:
        expectations = {"p00": 42, "p10": 42, "p01": 0, "p11": 0}
        for name, variant in self.variants.items():
            probe = Path(self.build["variants"][name]["bounds_probe"])
            disabled = subprocess.run([str(probe), "0"], capture_output=True, text=True)
            self.assertEqual(disabled.returncode, expectations[name],
                             f"{name}: moduleSwitch=0 exit {disabled.returncode}: {disabled.stderr}")
            if expectations[name] == 42:
                self.assertIn("access", disabled.stderr)
            enabled = subprocess.run([str(probe), "1"], capture_output=True, text=True)
            self.assertEqual(enabled.returncode, 0,
                             f"{name}: moduleSwitch=1 unexpectedly faulted: {enabled.stderr}")

    def test_disable_branch_is_noop_when_patched(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        variant.set_ir_q23(synthetic_ir())
        variant.guards_fill()
        variant.init()
        block = model.noise(64, seed=3, amplitude=0.2)
        for _ in range(4):
            left, right = variant.process_block(block, module_switch=0)
            np.testing.assert_array_equal(left, block)
            np.testing.assert_array_equal(right, np.zeros(64, dtype=np.float32))
        self.assertEqual(variant.guard_damage(), [])

    # ---- signals ---------------------------------------------------------
    def test_signals_finite_and_silence_zero(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        variant.set_ir_q23(random_ir(seed=21, taps=512))
        variant.init()
        signals = {
            "impulse": model.impulse(8 * 64, 0, 0.5),
            "silence": model.silence(8 * 64),
            "step": model.step(8 * 64, 0.25),
            "multitone": model.multitone(8 * 64),
            "noise": model.noise(8 * 64, seed=4, amplitude=0.05),
        }
        for name, signal in signals.items():
            variant.init()  # reset the partition history between signals
            output, right = model.stream(variant, signal)
            self.assertTrue(np.all(np.isfinite(output)), name)
            self.assertFalse(np.any(np.isnan(output)), name)
            self.assertFalse(np.any(np.isinf(output)), name)
            np.testing.assert_array_equal(output, right)
            if name == "silence":
                self.assertEqual(float(np.max(np.abs(output))), 0.0)

    def test_convolution_impulse_response(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        ir = synthetic_ir()
        variant.set_ir_q23(ir)
        variant.init()
        frames = 16 * 64
        output, _ = model.stream(variant, model.impulse(frames))
        reference = model.direct_convolution(ir, model.impulse(frames))
        metrics = model.error_metrics(output, reference)
        self.assertLess(metrics["max_abs_error"], 1e-6)
        self.assertLess(metrics["rmse"], 1e-7)
        self.assertAlmostEqual(float(output[0]), 0.5 * model.CAB_GAIN, places=7)
        self.assertEqual(int(np.argmax(np.abs(output))), 0)

    def test_convolution_noise_and_channels(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        ir = random_ir(seed=22, taps=300, scale=0.02)
        variant.set_ir_q23(ir)
        variant.init()
        frames = 16 * 64
        signal = model.noise(frames, seed=23, amplitude=0.05)
        right_input = model.noise(frames, seed=24, amplitude=0.3)
        output, right = model.stream(variant, signal, right=right_input)
        reference = model.direct_convolution(ir, signal)
        metrics = model.error_metrics(output, reference)
        self.assertLess(metrics["max_abs_error"], 1e-6)
        self.assertLess(metrics["rmse"], 1e-7)
        np.testing.assert_array_equal(output, right)

    def test_latency_partition_alignment(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        for tap in (0, 1, 63, 64, 65, 1000, 1023):
            ir = np.zeros(model.IR_TAPS, dtype=np.int32)
            ir[tap] = 2 ** 23
            self.assertEqual(model.impulse_latency(variant, ir, frames=20 * 64), tap,
                             f"impulse latency for tap {tap}")

    def test_q23_scale(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        result = model.q23_scale_measurement(variant)
        self.assertLess(result["relative_error"], 1e-6)
        self.assertAlmostEqual(result["measured"], 2 ** -23 * model.CAB_GAIN, delta=1e-12)

    # ---- controls and state ---------------------------------------------
    def test_bypass_leaves_state_untouched(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        variant.set_ir_q23(synthetic_ir())
        variant.guards_fill()
        variant.init()
        for _ in range(50):
            variant.process_block(model.noise(64, seed=7, amplitude=0.3), module_switch=0)
        after_bypass, _ = model.stream(variant, model.impulse(64))
        variant.init()
        fresh, _ = model.stream(variant, model.impulse(64))
        np.testing.assert_array_equal(after_bypass, fresh)
        self.assertEqual(variant.guard_damage(), [])

    def test_reset_and_ir_change(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        signal = model.noise(4 * 64, seed=31, amplitude=0.05)
        first_ir = random_ir(seed=32, taps=200)
        variant.set_ir_q23(first_ir)
        variant.init()
        first, _ = model.stream(variant, signal)
        variant.init()
        second, _ = model.stream(variant, signal)
        np.testing.assert_array_equal(first, second)

        new_ir = random_ir(seed=33, taps=700)
        variant.set_ir_q23(new_ir)
        variant.init()
        changed, _ = model.stream(variant, signal)
        reference = model.direct_convolution(new_ir, signal)
        self.assertLess(model.error_metrics(changed, reference)["max_abs_error"], 1e-6)
        self.assertGreater(float(np.max(np.abs(changed - first))), 1e-4)

    def test_gain_smoothing(self) -> None:
        variant = self.variants["p11"]
        variant.default_knobs()
        ir = np.zeros(model.IR_TAPS, dtype=np.int32)
        ir[0] = 2 ** 23
        variant.set_ir_q23(ir)
        knobs = np.zeros(16, dtype=np.uint16)
        knobs[:] = [0, 0, 0, 0, 0, 0, 65535] + [0] * 9
        variant.set_knobs(knobs.tolist())
        variant.init()
        signal = model.step(64, 0.25)
        silent, _ = variant.process_block(signal)
        self.assertEqual(float(np.max(np.abs(silent))), 0.0)
        variant.set_knobs([0, 255, 0, 0, 0, 0, 65535] + [0] * 9)
        amplitudes = []
        for _ in range(80):
            block, _ = variant.process_block(signal)
            amplitudes.append(float(np.mean(block)))
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(amplitudes, amplitudes[1:])))
        gain_old = amplitudes[10] / (model.CAB_GAIN * 0.25)
        expected_increment = (0.002 + (1.0 - gain_old) * 2.2676e-4) * model.CAB_GAIN * 0.25
        increments = np.diff(amplitudes)
        self.assertAlmostEqual(float(increments[0]),
                               (0.002 + 2.2676e-4) * model.CAB_GAIN * 0.25,
                               delta=2e-5)
        self.assertAlmostEqual(float(increments[10]), expected_increment,
                               delta=expected_increment * 0.02)
        # Decreasing the knob must ramp down with the same rate-limited follower.
        variant.set_knobs([0, 0, 0, 0, 0, 0, 65535] + [0] * 9)
        decreasing = []
        for _ in range(20):
            block, _ = variant.process_block(signal)
            decreasing.append(float(np.mean(block)))
        self.assertTrue(decreasing[0] < amplitudes[-1])
        self.assertTrue(all(b <= a + 1e-9 for a, b in zip(decreasing, decreasing[1:])))

    def test_microphone_and_tone_controls_finite(self) -> None:
        variant = self.variants["p11"]
        variant.set_ir_q23(random_ir(seed=41, taps=400))
        variant.set_knobs([1, 200, 128, 64, 32, 120, 8000] + [0] * 9)
        variant.init()
        output, right = model.stream(variant, model.noise(8 * 64, seed=42, amplitude=0.02))
        self.assertTrue(np.all(np.isfinite(output)))
        np.testing.assert_array_equal(output, right)

    # ---- factory IR bank -------------------------------------------------
    def test_factory_ir_bank(self) -> None:
        records = model.read_ir_bank()
        self.assertEqual(len(records), 60)
        self.assertEqual({record.name for record in records}.__len__(), 60)
        self.assertTrue(all(record.name for record in records))
        variant = self.variants["p11"]
        variant.default_knobs()
        errors = []
        for record in records:
            variant.set_ir_q23(record.q23)
            variant.init()
            signal = model.noise(8 * 64, seed=1000 + record.index, amplitude=0.01)
            output, right = model.stream(variant, signal)
            self.assertTrue(np.all(np.isfinite(output)), record.name)
            np.testing.assert_array_equal(output, right)
            reference = model.direct_convolution(record.q23, signal)
            errors.append(model.error_metrics(output, reference))
        self.assertLess(max(item["max_abs_error"] for item in errors), 1e-6)
        self.assertLess(max(item["rmse"] for item in errors), 1e-6)

    # ---- portable CAB ----------------------------------------------------
    def test_portable_cab_reference(self) -> None:
        portable = model.PortableCab()
        self.assertGreater(portable.size, 0)
        self.assertTrue(portable.init())
        ir = (random_ir(seed=51, taps=500, scale=0.05).astype(np.float64) * 2 ** -23).astype(np.float32)
        self.assertTrue(portable.set_ir(ir))
        frames = 16 * 64
        signal = model.noise(frames, seed=52, amplitude=0.05)
        interleaved = np.zeros((frames, 2), dtype=np.float32)
        interleaved[:, 0] = signal
        interleaved[:, 1] = 0.123
        portable.process(interleaved)
        output = interleaved[:, 0].astype(np.float64)
        right = interleaved[:, 1].astype(np.float64)
        reference = np.convolve(signal.astype(np.float64), ir.astype(np.float64))[:frames]
        metrics = model.error_metrics(output, reference)
        self.assertLess(metrics["max_abs_error"], 1e-5)
        self.assertLess(metrics["rmse"], 1e-6)
        np.testing.assert_array_equal(output, right)
        self.assertTrue(portable.canaries_intact())

    def test_portable_cab_history_across_blocks(self) -> None:
        """FIR history must survive block boundaries for the full 1024 taps."""
        portable = model.PortableCab()
        self.assertTrue(portable.init())
        ir = np.zeros(1024, dtype=np.float32)
        ir[0] = 0.5
        ir[1] = -0.25
        ir[63] = 0.125
        ir[64] = 0.0625
        ir[1023] = 0.03125
        self.assertTrue(portable.set_ir(ir))
        interleaved = np.zeros((16 * 64, 2), dtype=np.float32)
        interleaved[0, 0] = 1.0
        portable.process(interleaved)
        output = interleaved[:, 0].astype(np.float64)
        expected = np.zeros(16 * 64, dtype=np.float64)
        expected[:1024] = ir.astype(np.float64)
        self.assertLess(float(np.max(np.abs(output - expected))), 1e-6)
        # Both channels carry the same mono convolution.
        np.testing.assert_array_equal(output, interleaved[:, 1])

    def test_portable_cab_block_boundary_continuity(self) -> None:
        """A steady sine must not show a block-rate discontinuity."""
        portable = model.PortableCab()
        self.assertTrue(portable.init())
        ir = np.zeros(1024, dtype=np.float32)
        ir[0] = 1.0
        self.assertTrue(portable.set_ir(ir))
        frames = 16 * 64
        time_axis = np.arange(frames, dtype=np.float64)
        signal = (0.25 * np.sin(2 * np.pi * 220.0 * time_axis / 44100.0)).astype(np.float32)
        interleaved = np.zeros((frames, 2), dtype=np.float32)
        interleaved[:, 0] = signal
        portable.process(interleaved)
        output = interleaved[:, 0].astype(np.float64)
        differences = np.abs(np.diff(output))
        boundary_indices = np.arange(63, len(differences), 64)
        interior = np.delete(differences, boundary_indices)
        boundary = differences[boundary_indices]
        self.assertGreater(len(boundary), 0)
        self.assertLessEqual(float(np.max(boundary)),
                             max(float(np.percentile(interior, 99.9)) * 2.0, 1e-6))

    def test_portable_cab_controls(self) -> None:
        portable = model.PortableCab()
        too_small = ctypes.create_string_buffer(64)
        self.assertFalse(bool(portable.lib.portable_cab_init(
            ctypes.addressof(too_small), 64, 44100.0)))
        self.assertTrue(portable.init())
        self.assertTrue(portable.set_ir(np.zeros(1024, dtype=np.float32)))
        # Impulse latency is zero.
        interleaved = np.zeros((8 * 64, 2), dtype=np.float32)
        interleaved[0, 0] = 1.0
        ir = np.zeros(1024, dtype=np.float32)
        ir[0] = 0.5
        self.assertTrue(portable.set_ir(ir))
        portable.reset()
        portable.process(interleaved)
        self.assertEqual(int(np.argmax(np.abs(interleaved[:, 0]))), 0)
        self.assertAlmostEqual(float(interleaved[0, 0]), 0.5, places=6)
        # A non-multiple of 64 frames is a documented no-op.
        untouched = np.ones((65, 2), dtype=np.float32)
        portable.process(untouched)
        np.testing.assert_array_equal(untouched, 1.0)
        # Safe IR swap at the next block boundary.
        portable.reset()
        first_input = np.zeros((64, 2), dtype=np.float32)
        first_input[:, 0] = model.noise(64, seed=61, amplitude=0.1)
        first = first_input.copy()
        portable.process(first)
        second_ir = np.zeros(1024, dtype=np.float32)
        second_ir[100] = 1.0
        self.assertTrue(portable.set_ir(second_ir))
        second_input = np.zeros((64, 2), dtype=np.float32)
        second_input[:, 0] = model.noise(64, seed=62, amplitude=0.1)
        second = second_input.copy()
        portable.process(second)
        full = np.concatenate([first_input[:, 0], second_input[:, 0]]).astype(np.float64)
        expected = np.convolve(full, second_ir.astype(np.float64))[64:128]
        self.assertLess(float(np.max(np.abs(second[:, 0] - expected))), 1e-5)
        self.assertTrue(portable.canaries_intact())


@unittest.skipUnless(HAS_GCC, "gcc is not available")
class CabVendorProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cab_build.ensure_built()
        except cab_build.BuildError as error:
            raise unittest.SkipTest(f"host build failed: {error}") from error

    def test_vendor_complex_multiply_reference(self) -> None:
        try:
            import cab_cmsis_probe
        except ImportError as error:  # unicorn/pyelftools may be absent
            raise unittest.SkipTest(f"vendor probe unavailable: {error}") from error
        try:
            result = cab_cmsis_probe.probe()
        except ImportError as error:
            raise unittest.SkipTest(f"vendor probe unavailable: {error}") from error
        for case in result["cases_128_complex"]:
            self.assertEqual(case["first_violation"], None)
            self.assertEqual(case["max_ulp"], 0)
        fault = result["case_256_complex"]["first_violation"]
        self.assertIsNotNone(fault)
        self.assertEqual(fault["access"], "read")
        self.assertEqual(fault["size"], 4)


if __name__ == "__main__":
    unittest.main()
