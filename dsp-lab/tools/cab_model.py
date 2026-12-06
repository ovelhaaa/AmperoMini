"""ctypes measurement layer for the CAB host harness.

This module loads the compiled variants, drives them with deterministic
signals, reads the vendor IR bank from the checkout (never copying it) and
compares the measured output with a float64 direct convolution of the Q23 IR.
Used by dsp-lab/tests/test_cab.py and dsp-lab/tools/cab_report.py.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import hashlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CAB = ROOT / "dsp-lab/cab"
BUILD = CAB / "build"
IR_BANK = ROOT / "Tools/Bin/SysWavIR.bin"
VENDOR_SOURCE = ROOT / "Components/Effects/cabinet_ir.c"
VENDOR_ARCHIVE = ROOT / "SDK/CMSIS/Lib/ARM/arm_cortexM7lfsp_math.lib"

Q23_SCALE = 2.0 ** -23
BLOCK_FRAMES = 64
SCALARS_PER_CALL = 128
CAB_GAIN = 0.27
LIMIT = 2.7549

IR_RECORD_BYTES = 4128
IR_NAME_BYTES = 32
IR_TAPS = 1024

VARIANTS = ("p00", "p10", "p01", "p11")
VARIANT_PATCHES = {
    "p00": (0, 0),
    "p10": (1, 0),
    "p01": (0, 1),
    "p11": (1, 1),
}

_FLOAT_PTR = ctypes.POINTER(ctypes.c_float)
_U16_PTR = ctypes.POINTER(ctypes.c_uint16)
_I32_PTR = ctypes.POINTER(ctypes.c_int32)


@dataclass(frozen=True)
class GuardDamage:
    name: str
    changed_bytes: int


class CabVariant:
    """One compiled variant of the algorithm copy."""

    def __init__(self, variant: str, path: Path | None = None) -> None:
        self.variant = variant
        self.path = path or (BUILD / f"cab_{variant}.dll")
        self.lib = ctypes.CDLL(str(self.path))
        lib = self.lib
        lib.cab_patch_complex_count.restype = ctypes.c_int
        lib.cab_patch_disable_bounds.restype = ctypes.c_int
        lib.cab_guard_count.restype = ctypes.c_int
        lib.cab_guard_name.argtypes = [ctypes.c_int]
        lib.cab_guard_name.restype = ctypes.c_char_p
        lib.cab_guard_check.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_int]
        lib.cab_guard_check.restype = ctypes.c_int
        lib.cab_guard_corrupt_bytes.argtypes = [ctypes.c_int]
        lib.cab_guard_corrupt_bytes.restype = ctypes.c_int
        lib.cab_default_knobs.argtypes = [_U16_PTR, ctypes.c_int]
        lib.cab_set_knobs.argtypes = [_U16_PTR, ctypes.c_int]
        lib.cab_set_ir_q23.argtypes = [_I32_PTR, ctypes.c_int]
        lib.cab_init.argtypes = []
        lib.cab_process.argtypes = [_FLOAT_PTR, ctypes.c_int, ctypes.c_int]
        lib.cab_guards_fill.argtypes = []
        self.knobs = (ctypes.c_uint16 * 16)()
        lib.cab_default_knobs(self.knobs, 16)

    # ---- configuration ---------------------------------------------------
    def default_knobs(self) -> None:
        self.lib.cab_default_knobs(self.knobs, 16)
        self.lib.cab_set_knobs(self.knobs, 16)

    def set_knobs(self, values: list[int] | tuple[int, ...]) -> None:
        for index, value in enumerate(values):
            self.knobs[index] = int(value)
        self.lib.cab_set_knobs(self.knobs, 16)

    def set_ir_q23(self, values: np.ndarray) -> None:
        data = np.zeros(IR_TAPS, dtype=np.int32)
        flat = np.asarray(values, dtype=np.int32).reshape(-1)
        count = min(flat.size, IR_TAPS)
        data[:count] = flat[:count]
        self.lib.cab_set_ir_q23(data.ctypes.data_as(_I32_PTR), IR_TAPS)

    def init(self) -> None:
        self.lib.cab_init()

    def process(self, interleaved: np.ndarray, module_switch: int = 1) -> None:
        buffer = np.ascontiguousarray(interleaved, dtype=np.float32)
        if buffer.size != SCALARS_PER_CALL:
            raise ValueError(f"expected {SCALARS_PER_CALL} interleaved scalars")
        self.lib.cab_process(buffer.ctypes.data_as(_FLOAT_PTR), SCALARS_PER_CALL, module_switch)
        interleaved[:] = buffer

    # ---- convenience -----------------------------------------------------
    def process_block(self, mono: np.ndarray, module_switch: int = 1,
                      right: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        if mono.size != BLOCK_FRAMES:
            raise ValueError("expected 64 mono frames")
        interleaved = np.zeros(SCALARS_PER_CALL, dtype=np.float32)
        interleaved[0::2] = mono
        if right is not None:
            interleaved[1::2] = right
        self.process(interleaved, module_switch)
        return interleaved[0::2].copy(), interleaved[1::2].copy()

    def guards_fill(self) -> None:
        self.lib.cab_guards_fill()

    def guard_damage(self) -> list[GuardDamage]:
        count = int(self.lib.cab_guard_count())
        indices = (ctypes.c_int * count)()
        bad = int(self.lib.cab_guard_check(indices, count))
        damage = []
        for position in range(min(bad, count)):
            index = int(indices[position])
            name = self.lib.cab_guard_name(index).decode("ascii")
            damage.append(GuardDamage(name, int(self.lib.cab_guard_corrupt_bytes(index))))
        return damage

    @property
    def patches(self) -> tuple[int, int]:
        return (int(self.lib.cab_patch_complex_count()),
                int(self.lib.cab_patch_disable_bounds()))


class PortableCab:
    """ctypes wrapper for the independent portable_cab reference."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (BUILD / "portable_cab.dll")
        self.lib = ctypes.CDLL(str(self.path))
        lib = self.lib
        lib.portable_cab_state_bytes.restype = ctypes.c_size_t
        lib.portable_cab_init.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_float]
        lib.portable_cab_init.restype = ctypes.c_bool
        lib.portable_cab_set_ir.argtypes = [_FLOAT_PTR, ctypes.c_size_t]
        lib.portable_cab_set_ir.restype = ctypes.c_bool
        lib.portable_cab_process.argtypes = [_FLOAT_PTR, ctypes.c_size_t]
        lib.portable_cab_reset.argtypes = []
        self.size = int(lib.portable_cab_state_bytes())
        # Keep 64 bytes of canary space on both sides; align the state.
        self._raw = ctypes.create_string_buffer(self.size + 128)
        ctypes.memset(ctypes.addressof(self._raw), 0xA5, len(self._raw))
        base = ctypes.addressof(self._raw)
        self.address = (base + 63) & ~63
        offset = self.address - base
        self.before = bytes(self._raw.raw[:offset])
        self.after = bytes(self._raw.raw[offset + self.size:])
        self._buffer = np.zeros(0, dtype=np.float32)

    def init(self, sample_rate: float = 44100.0) -> bool:
        return bool(self.lib.portable_cab_init(self.address, self.size, sample_rate))

    def set_ir(self, ir: np.ndarray) -> bool:
        values = np.ascontiguousarray(ir, dtype=np.float32).reshape(-1)
        return bool(self.lib.portable_cab_set_ir(values.ctypes.data_as(_FLOAT_PTR), values.size))

    def process(self, interleaved: np.ndarray) -> None:
        self._buffer = np.ascontiguousarray(interleaved, dtype=np.float32).reshape(-1)
        self.lib.portable_cab_process(self._buffer.ctypes.data_as(_FLOAT_PTR),
                                      self._buffer.size // 2)
        interleaved[:] = self._buffer.reshape(interleaved.shape)

    def reset(self) -> None:
        self.lib.portable_cab_reset()

    def canaries_intact(self) -> bool:
        raw = self._raw.raw
        offset = self.address - ctypes.addressof(self._raw)
        return (raw[:offset] == self.before
                and raw[offset + self.size:] == self.after)


# ---- signals -------------------------------------------------------------
def silence(frames: int) -> np.ndarray:
    return np.zeros(frames, dtype=np.float32)


def impulse(frames: int, index: int = 0, amplitude: float = 1.0) -> np.ndarray:
    signal = np.zeros(frames, dtype=np.float32)
    signal[index] = amplitude
    return signal


def step(frames: int, amplitude: float = 0.25) -> np.ndarray:
    return np.full(frames, amplitude, dtype=np.float32)


def multitone(frames: int, frequencies=(100.0, 1000.0, 3000.0), amplitude: float = 0.1,
              sample_rate: float = 44100.0) -> np.ndarray:
    time = np.arange(frames, dtype=np.float64) / sample_rate
    signal = np.zeros(frames, dtype=np.float64)
    for frequency in frequencies:
        signal += np.sin(2.0 * np.pi * frequency * time)
    signal *= amplitude / max(1, len(frequencies))
    return signal.astype(np.float32)


def noise(frames: int, seed: int = 20260101, amplitude: float = 0.1) -> np.ndarray:
    generator = np.random.default_rng(seed)
    return (generator.standard_normal(frames) * amplitude).astype(np.float32)


# ---- vendor factory IR bank (read from the checkout, never copied) -------
@dataclass(frozen=True)
class FactoryIR:
    index: int
    name: str
    q23: np.ndarray


def read_ir_bank(path: Path = IR_BANK) -> list[FactoryIR]:
    data = path.read_bytes()
    if len(data) % IR_RECORD_BYTES:
        raise ValueError("unexpected SysWavIR.bin size")
    records = []
    for index in range(len(data) // IR_RECORD_BYTES):
        chunk = data[index * IR_RECORD_BYTES:(index + 1) * IR_RECORD_BYTES]
        name = chunk[:IR_NAME_BYTES].split(b"\x00", 1)[0].decode("ascii", "replace")
        q23 = np.frombuffer(chunk[IR_NAME_BYTES:], dtype="<i4").astype(np.int32)
        records.append(FactoryIR(index, name, q23))
    return records


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- convolution references and metrics ---------------------------------
def direct_convolution(ir_q23: np.ndarray, mono: np.ndarray, gain: float = CAB_GAIN,
                       taps: int | None = None) -> np.ndarray:
    length = IR_TAPS if taps is None else min(int(taps), IR_TAPS)
    impulse = np.asarray(ir_q23[:length], dtype=np.float64) * Q23_SCALE
    signal = np.asarray(mono, dtype=np.float64)
    return gain * np.convolve(signal, impulse)[: signal.size]


def stream(variant: CabVariant, mono: np.ndarray, module_switch: int = 1,
           right: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    if mono.size % BLOCK_FRAMES:
        raise ValueError("signal length must be a multiple of 64 frames")
    left = np.empty_like(mono, dtype=np.float32)
    right_out = np.empty_like(mono, dtype=np.float32)
    for start in range(0, mono.size, BLOCK_FRAMES):
        block = mono[start:start + BLOCK_FRAMES]
        right_block = None if right is None else right[start:start + BLOCK_FRAMES]
        left[start:start + BLOCK_FRAMES], right_out[start:start + BLOCK_FRAMES] = \
            variant.process_block(block, module_switch, right_block)
    return left, right_out


def error_metrics(measured: np.ndarray, reference: np.ndarray,
                  mask: np.ndarray | None = None) -> dict[str, float]:
    measured = np.asarray(measured, dtype=np.float64)
    reference = np.asarray(reference, dtype=np.float64)
    if mask is None:
        mask = np.ones(reference.shape, dtype=bool)
    difference = measured[mask] - reference[mask]
    if difference.size == 0:
        raise ValueError("empty comparison")
    max_abs = float(np.abs(difference).max())
    rmse = float(np.sqrt(np.mean(difference ** 2)))
    denominator = np.maximum(np.abs(reference[mask]), 1e-12)
    max_rel = float(np.max(np.abs(difference) / denominator))
    return {
        "max_abs_error": max_abs,
        "rmse": rmse,
        "max_rel_error": max_rel,
        "samples": int(difference.size),
        "reference_peak": float(np.abs(reference[mask]).max()),
    }


def impulse_latency(variant: CabVariant, ir_q23: np.ndarray, frames: int = 8 * BLOCK_FRAMES,
                    amplitude: float = 1.0) -> int:
    variant.set_ir_q23(ir_q23)
    variant.init()
    signal = impulse(frames, 0, amplitude)
    output, _ = stream(variant, signal)
    return int(np.argmax(np.abs(output)))


def q23_scale_measurement(variant: CabVariant, amplitude: float = 1.0,
                          frames: int = 4 * BLOCK_FRAMES) -> dict[str, float]:
    ir = np.zeros(IR_TAPS, dtype=np.int32)
    ir[0] = 1  # one Q23 LSB
    variant.set_ir_q23(ir)
    variant.init()
    output, _ = stream(variant, step(frames, amplitude))
    expected = amplitude * Q23_SCALE * CAB_GAIN
    measured = float(np.median(output))
    return {
        "expected": expected,
        "measured": measured,
        "relative_error": abs(measured - expected) / expected,
    }
