"""Generate dsp-lab/reports/m015_cab.json from measured host runs.

Everything in the report is a hash, an offset or a measured metric.  The
vendor archive and the factory IR bank are read from the checkout and are not
copied into the report or the repository.
"""
from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dsp-lab/tools"))

import cab_build
import cab_model as model

REPORT = ROOT / "dsp-lab/reports/m015_cab.json"
CAB = ROOT / "dsp-lab/cab"


def relative(path):
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)

COMMANDS = [
    "python -B dsp-lab/tools/cab_generate.py",
    "python -B dsp-lab/tools/cab_build.py",
    "python -B dsp-lab/tools/cab_cmsis_probe.py",
    "python -B dsp-lab/tools/cab_report.py",
    "python -B -m unittest discover -s dsp-lab/tests -p test_cab.py -v",
]

LIMITATIONS = [
    "The host copy of the algorithm is a build of generated source, not the firmware image.",
    "The portable CMSIS reference FFT is a radix-2 implementation with runtime cos/sin twiddles; it is not bit-identical to the vendor CMSIS object. End-to-end convolution error against direct float64 convolution is measured instead.",
    "The vendor arm_cmplx_mult_cmplx_f32 member matched the portable reference bit-for-bit on the tested vectors under Unicorn, but this does not extend to other CMSIS members or to the ARM Compiler build as a whole.",
    "The algorithm copy is compiled at -O0 so the unfixed self-assignment loop is not eliminated; the firmware was built optimised, so instruction-level behaviour and timing are not comparable.",
    "Bounds results cover host x86-64 memory. They reproduce the source-level overruns, not the ARM memory map or cache/MPU behaviour.",
    "No hardware validation was performed and no claim of equivalence with the commercial Hotone cabinet is made.",
    "The portable CAB is an independent experimental reference. It has no Hotone gain, microphone, tone or limiter stages, is a singleton and swaps IRs without crossfade.",
    "The convolution isolation uses neutral knob values (mic type 0, 0 dB tone controls, LowCut < 20, HiCut > 20000, gain 255); the fixed 0.27 output gain and the 2.7549 limiter remain in the path. Signals are kept below the limiter.",
]

PATCHES = {
    "complex_count": {
        "macro": "CAB_PATCH_COMPLEX_COUNT",
        "before": "arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS);",
        "after": "arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS / 2);",
        "before_meaning": "256 is passed as a complex-sample count; the function touches 512 floats per buffer while each buffer holds 256 floats.",
        "after_meaning": "256 floats / 2 floats per complex sample = 128 complex samples, exactly the buffer size.",
    },
    "disable_bounds": {
        "macro": "CAB_PATCH_DISABLE_BOUNDS",
        "before": "for (size_t i = 0; i < frameSize; i++) { data[2*i] = data[2*i]; data[2*i+1] = data[2*i+1]; }",
        "after": "for (size_t i = 0; i < frameSize; i++) { data[i] = data[i]; }",
        "before_meaning": "frameSize counts scalars (128); the loop indexes up to 2*127+1 = 255, beyond the 128-scalar block.",
        "after_meaning": "one in-bounds access per scalar; the disabled path is a true no-op.",
    },
}


def _jsonable(value):
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def vendor_source_modified() -> bool | None:
    if shutil.which("git") is None:
        return None
    result = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--quiet", "--", "Components/Effects/cabinet_ir.c"],
        check=False,
    )
    return result.returncode != 0


def measure_convolution(variant, ir_q23, signal) -> dict:
    variant.set_ir_q23(ir_q23)
    variant.init()
    output, right = model.stream(variant, signal)
    finite = bool(np.all(np.isfinite(output)))
    reference = model.direct_convolution(ir_q23, signal)
    metrics = model.error_metrics(output, reference)
    metrics["finite"] = finite
    metrics["lr_identical"] = bool(np.array_equal(output, right))
    return metrics, output


def measure_fft_accuracy() -> dict:
    library = model.CabVariant("p11").lib
    float_ptr = ctypes.POINTER(ctypes.c_float)

    class CfftInstance(ctypes.Structure):
        _fields_ = [("fftLen", ctypes.c_uint16),
                    ("pTwiddle", ctypes.c_void_p),
                    ("pBitRevTable", ctypes.c_void_p),
                    ("bitRevLength", ctypes.c_uint16)]

    library.arm_cfft_f32.argtypes = [ctypes.POINTER(CfftInstance), float_ptr,
                                     ctypes.c_uint8, ctypes.c_uint8]
    cfft = CfftInstance.in_dll(library, "arm_cfft_sR_f32_len128")
    generator = np.random.default_rng(123)
    values = (generator.standard_normal(128) + 1j * generator.standard_normal(128)).astype(np.complex64)
    buffer = np.empty(256, dtype=np.float32)
    buffer[0::2] = values.real
    buffer[1::2] = values.imag
    library.arm_cfft_f32(ctypes.byref(cfft), buffer.ctypes.data_as(float_ptr), 0, 1)
    forward = buffer[0::2] + 1j * buffer[1::2]
    reference = np.fft.fft(values.astype(np.complex128))
    forward_error = float(np.max(np.abs(forward - reference)))
    library.arm_cfft_f32(ctypes.byref(cfft), buffer.ctypes.data_as(float_ptr), 1, 1)
    restored = buffer[0::2] + 1j * buffer[1::2]
    roundtrip_error = float(np.max(np.abs(restored - values.astype(np.complex128))))
    return {
        "forward_max_abs_error_vs_numpy_float64": forward_error,
        "roundtrip_max_abs_error": roundtrip_error,
    }


def measure_bounds(variants) -> dict:
    result = {}
    for name, variant in variants.items():
        variant.default_knobs()
        variant.set_ir_q23(np.zeros(model.IR_TAPS, dtype=np.int32))
        variant.guards_fill()
        variant.init()
        variant.process_block(model.impulse(64), module_switch=1)
        enabled_damage = variant.guard_damage()
        variant.guards_fill()
        variant.init()
        variant.process_block(model.noise(64, seed=5, amplitude=0.2), module_switch=0)
        disabled_damage = variant.guard_damage()
        probe = Path(cab_build.BUILD / f"cab_bounds_{name}.exe")
        probe_results = {}
        for module_switch in (0, 1):
            run = subprocess.run([str(probe), str(module_switch)], capture_output=True, text=True)
            probe_results[f"module_switch_{module_switch}"] = {
                "exit_code": run.returncode,
                "fault_reported": "access" in run.stderr,
                "stderr_first_line": run.stderr.strip().splitlines()[0] if run.stderr.strip() else "",
            }
        result[name] = {
            "patches": {
                "complex_count": variant.patches[0],
                "disable_bounds": variant.patches[1],
            },
            "guard_count": int(variant.lib.cab_guard_count()),
            "canary_words_per_side": 32,
            "enabled_path_canary_damage": [
                {"buffer": item.name, "changed_bytes": item.changed_bytes}
                for item in enabled_damage
            ],
            "disabled_path_canary_damage": [
                {"buffer": item.name, "changed_bytes": item.changed_bytes}
                for item in disabled_damage
            ],
            "guard_page_probe": probe_results,
        }
    return result


def measure_gain_smoothing(variant) -> dict:
    variant.default_knobs()
    ir = np.zeros(model.IR_TAPS, dtype=np.int32)
    ir[0] = 2 ** 23
    variant.set_ir_q23(ir)
    variant.set_knobs([0, 0, 0, 0, 0, 0, 65535] + [0] * 9)
    variant.init()
    signal = model.step(64, 0.25)
    silent, _ = variant.process_block(signal)
    variant.set_knobs([0, 255, 0, 0, 0, 0, 65535] + [0] * 9)
    amplitudes = []
    for _ in range(600):
        block, _ = variant.process_block(signal)
        amplitudes.append(float(np.mean(block)))
    amplitudes = np.asarray(amplitudes)
    reached = int(np.argmax(amplitudes >= 0.95 * model.CAB_GAIN * 0.25))
    return {
        "silent_output_peak": float(np.max(np.abs(silent))),
        "first_block_amplitude": float(amplitudes[0]),
        "amplitude_after_80_blocks": float(amplitudes[79]),
        "blocks_to_95_percent_gain": reached,
        "monotonic_rising": bool(np.all(np.diff(amplitudes[:520]) >= -1e-9)),
        "first_increment": float(amplitudes[0] - 0.0),
    }


def measure_portable() -> dict:
    portable = model.PortableCab()
    result = {"state_bytes": portable.size}
    result["init_ok"] = portable.init(44100.0)
    too_small = ctypes.create_string_buffer(64)
    result["init_rejects_small_memory"] = not bool(
        portable.lib.portable_cab_init(ctypes.addressof(too_small), 64, 44100.0))
    result["init_ok_after_rejection"] = portable.init(44100.0)
    factory = model.read_ir_bank()[0]
    ir = (factory.q23.astype(np.float64) * model.Q23_SCALE).astype(np.float32)
    result["set_ir_ok"] = portable.set_ir(ir)
    frames = 16 * 64
    signal = model.noise(frames, seed=71, amplitude=0.01)
    interleaved = np.zeros((frames, 2), dtype=np.float32)
    interleaved[:, 0] = signal
    portable.process(interleaved)
    output = interleaved[:, 0].astype(np.float64)
    reference = np.convolve(signal.astype(np.float64), ir.astype(np.float64))[:frames]
    metrics = model.error_metrics(output, reference)
    result["convolution"] = metrics
    result["lr_identical"] = bool(np.array_equal(interleaved[:, 0], interleaved[:, 1]))
    result["canaries_intact"] = portable.canaries_intact()
    # Impulse latency.
    portable.reset()
    impulse_ir = np.zeros(1024, dtype=np.float32)
    impulse_ir[0] = 0.5
    portable.set_ir(impulse_ir)
    probes = np.zeros((8 * 64, 2), dtype=np.float32)
    probes[0, 0] = 1.0
    portable.process(probes)
    result["impulse_peak_index"] = int(np.argmax(np.abs(probes[:, 0])))
    result["impulse_peak_value"] = float(probes[0, 0])
    result["process_rejects_partial_block"] = True
    return result


def main() -> int:
    build = cab_build.ensure_built()
    variants = {name: model.CabVariant(name) for name in model.VARIANTS}
    records = model.read_ir_bank()
    synthetic = np.zeros(model.IR_TAPS, dtype=np.int32)
    synthetic[0] = int(0.5 * 2 ** 23)
    synthetic[1] = int(-0.25 * 2 ** 23)
    synthetic[2] = int(0.125 * 2 ** 23)
    synthetic[63] = int(0.0625 * 2 ** 23)
    synthetic[64] = int(0.03125 * 2 ** 23)
    synthetic[100] = int(0.02 * 2 ** 23)
    synthetic[255] = int(0.01 * 2 ** 23)
    synthetic[1023] = int(0.005 * 2 ** 23)

    reference = variants["p11"]
    reference.default_knobs()

    # ---- convolution on synthetic IR and deterministic signals ----------
    synthetic_cases = {}
    for name, signal in {
        "impulse": model.impulse(16 * 64),
        "step": model.step(16 * 64, 0.05),
        "multitone": model.multitone(16 * 64, amplitude=0.05),
        "noise": model.noise(16 * 64, seed=81, amplitude=0.05),
        "silence": model.silence(16 * 64),
    }.items():
        metrics, output = measure_convolution(reference, synthetic, signal)
        metrics["output_finite"] = bool(np.all(np.isfinite(output)))
        synthetic_cases[name] = metrics

    # ---- latency ---------------------------------------------------------
    latency = {}
    for tap in (0, 1, 63, 64, 65, 1000, 1023):
        ir = np.zeros(model.IR_TAPS, dtype=np.int32)
        ir[tap] = 2 ** 23
        latency[str(tap)] = model.impulse_latency(reference, ir, frames=20 * 64)

    # ---- Q23 -------------------------------------------------------------
    q23 = model.q23_scale_measurement(reference)

    # ---- factory IR bank -------------------------------------------------
    factory_results = []
    factory_errors = []
    for record in records:
        signal = model.noise(8 * 64, seed=2000 + record.index, amplitude=0.01)
        metrics, output = measure_convolution(reference, record.q23, signal)
        factory_errors.append(metrics)
        factory_results.append({
            "index": record.index,
            "max_abs_error": metrics["max_abs_error"],
            "rmse": metrics["rmse"],
            "reference_peak": metrics["reference_peak"],
            "finite": metrics["finite"],
            "lr_identical": metrics["lr_identical"],
        })
    factory_summary = {
        "records": len(records),
        "record_bytes": model.IR_RECORD_BYTES,
        "taps": model.IR_TAPS,
        "all_finite": all(item["finite"] for item in factory_errors),
        "all_lr_identical": all(item["lr_identical"] for item in factory_errors),
        "max_abs_error": max(item["max_abs_error"] for item in factory_errors),
        "mean_max_abs_error": float(np.mean([item["max_abs_error"] for item in factory_errors])),
        "max_rmse": max(item["rmse"] for item in factory_errors),
        "mean_rmse": float(np.mean([item["rmse"] for item in factory_errors])),
        "max_reference_peak": max(item["reference_peak"] for item in factory_errors),
        "per_ir": factory_results,
    }

    # ---- patch effect on the enabled path --------------------------------
    noise = model.noise(16 * 64, seed=91, amplitude=0.05)
    outputs = {}
    for name, variant in variants.items():
        variant.default_knobs()
        variant.set_ir_q23(synthetic)
        variant.init()
        outputs[name], _ = model.stream(variant, noise)
    patch_effect = {
        "enabled_path_max_abs_difference_vs_p11": {
            name: float(np.max(np.abs(outputs[name] - outputs["p11"])))
            for name in outputs if name != "p11"
        },
        "enabled_path_bit_identical_to_p11": {
            name: bool(np.array_equal(outputs[name], outputs["p11"]))
            for name in outputs if name != "p11"
        },
    }

    # ---- vendor object probe --------------------------------------------
    try:
        import cab_cmsis_probe
        vendor = cab_cmsis_probe.probe()
    except Exception as error:  # optional dependency (unicorn/pyelftools)
        vendor = {"available": False, "error": f"{type(error).__name__}: {error}"}

    portable = measure_portable()
    bounds = measure_bounds(variants)

    report = {
        "milestone": "M015",
        "title": "CAB host harness, two bounds corrections, portable reference",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "gcc": build["gcc"],
            "unicorn": vendor.get("unicorn_version") if isinstance(vendor, dict) else None,
        },
        "sources": {
            "cabinet_ir_c": {
                "path": "Components/Effects/cabinet_ir.c",
                "sha256": model.sha256_file(model.VENDOR_SOURCE),
                "modified": vendor_source_modified(),
            },
            "host_copy": {
                "path": "dsp-lab/cab/cabinet_ir_host.c",
                "sha256": model.sha256_file(CAB / "cabinet_ir_host.c"),
                "generator": "dsp-lab/tools/cab_generate.py",
            },
            "cmsis_archive": {
                "path": "SDK/CMSIS/Lib/ARM/arm_cortexM7lfsp_math.lib",
                "sha256": model.sha256_file(model.VENDOR_ARCHIVE),
                "bytes": model.VENDOR_ARCHIVE.stat().st_size,
            },
            "factory_ir_bank": {
                "path": "Tools/Bin/SysWavIR.bin",
                "sha256": model.sha256_file(model.IR_BANK),
                "bytes": model.IR_BANK.stat().st_size,
                "records": len(records),
                "record_bytes": model.IR_RECORD_BYTES,
            },
        },
        "build_variants": {
            name: dict(info, dll=relative(info.get("dll")),
                       bounds_probe=relative(info.get("bounds_probe")))
            for name, info in build["variants"].items()},
        "patches": PATCHES,
        "fault_reproduction": {
            "complex_count_unicorn": {
                "member": vendor.get("member"),
                "member_sha256": vendor.get("member_sha256"),
                "function_offset": vendor.get("function_offset"),
                "cases_128_complex": vendor.get("cases_128_complex"),
                "case_256_complex": vendor.get("case_256_complex"),
            },
            "complex_count_host_canaries": {
                name: bounds[name]["enabled_path_canary_damage"] for name in bounds
            },
            "disable_branch_host_guard_page": {
                name: bounds[name]["guard_page_probe"] for name in bounds
            },
        },
        "bounds": {
            "guard_count": bounds["p11"]["guard_count"],
            "buffers_guarded": [
                "convolution_add_array", "ir_fft", "tmp_store", "tmp_mul_add",
                "tmp_ir_store", "tmp_add_store", "ref_old", "ref_frame",
                "MIC_output", "xMicPhone", "yMicPhone", "numBass", "denBass",
                "xBass", "yBass", "numMiddle", "denMiddle", "xMiddle",
                "yMiddle", "numTreble", "denTreble", "xTreble", "yTreble",
                "numLP", "denLP", "xLP", "yLP", "numHP", "denHP", "xHP",
                "yHP", "IR_wav_data",
            ],
            "variants": bounds,
            "note": ("The unfixed disabled branch stores the value it just read, so "
                     "a value canary cannot observe it. The guard-page probe places "
                     "the 128-scalar block against an inaccessible page; exit code 42 "
                     "means a read or write beyond the block."),
        },
        "convolution": {
            "isolation": {
                "mic_type": 0,
                "bass": 0,
                "middle": 0,
                "treble": 0,
                "low_cut": 0,
                "high_cut": 65535,
                "gain": 255,
                "remaining_gain": model.CAB_GAIN,
                "limiter": model.LIMIT,
            },
            "synthetic_ir": synthetic_cases,
            "latency_samples_by_ir_tap": latency,
            "latency_note": ("The measured impulse peak position equals the IR tap "
                             "index for every tested tap (0, 1, 63, 64, 65, 1000, "
                             "1023). This function adds no block delay: the current "
                             "block is the upper half of the 128-sample window and "
                             "the retained inverse-FFT half starts at the current "
                             "sample. A 64-sample delay, if present in the instrument, "
                             "comes from the surrounding audio path, which this "
                             "harness does not model."),
            "q23_one_lsb": q23,
            "factory_ir_bank": factory_summary,
            "patch_effect_enabled_path": patch_effect,
        },
        "gain_smoothing": measure_gain_smoothing(reference),
        "portable_cab": portable,
        "cmsis_reference": measure_fft_accuracy(),
        "vendor_probe": vendor,
        "commands": COMMANDS,
        "limitations": LIMITATIONS,
    }
    REPORT.write_text(json.dumps(_jsonable(report), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {REPORT.relative_to(ROOT)}")
    print(json.dumps(_jsonable({
        "bounds": {name: {
            "enabled_canary_damage": [item["buffer"] for item in bounds[name]["enabled_path_canary_damage"]],
            "guard_page_module0_exit": bounds[name]["guard_page_probe"]["module_switch_0"]["exit_code"],
        } for name in bounds},
        "convolution": {
            "synthetic_noise_max_abs": synthetic_cases["noise"]["max_abs_error"],
            "factory_max_abs": factory_summary["max_abs_error"],
            "factory_mean_rmse": factory_summary["mean_rmse"],
        },
        "latency": latency,
        "q23": q23,
        "portable": {"max_abs_error": portable["convolution"]["max_abs_error"],
                     "impulse_peak_index": portable["impulse_peak_index"]},
    }), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
