"""Host cabinet-IR stage for the offline renderer.

Backends:

- ``original``: the experimental COPY of ``Components/Effects/cabinet_ir.c``
  compiled on the host with the two documented corrections enabled
  (``CAB_PATCH_COMPLEX_COUNT`` and ``CAB_PATCH_DISABLE_BOUNDS``).  This is a
  controlled variant, not a bit-identical reproduction of the commercial
  firmware.
- ``portable``: the independent partitioned-convolution reference.  It is NOT
  the Hotone cabinet, has no microphone/tone/limiter stages and exists to keep
  a mathematical reference available if the original implementation blocks.

Both backends are built locally under ``dsp-lab/cab/build`` by
``dsp-lab/tools/cab_build.py``.  Nothing is redistributed.
"""
import ctypes as ct
import hashlib
from pathlib import Path
import struct
import subprocess
import sys

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
CAB = LAB / "cab"
BUILD = CAB / "build"
FLOATS = struct.Struct("<128f")


def _load(name):
    if not (BUILD / name).is_file():
        subprocess.run([sys.executable, "-B", str(LAB / "tools" / "cab_build.py")],
                       check=True, capture_output=True, text=True)
    return ct.CDLL(str(BUILD / name))


class _Original:
    def __init__(self, ir_q23, knobs):
        self.lib = _load("cab_p11.dll")
        self.lib.cab_patch_complex_count.restype = ct.c_int
        self.lib.cab_patch_disable_bounds.restype = ct.c_int
        self.lib.cab_set_knobs.argtypes = [ct.POINTER(ct.c_uint16), ct.c_int]
        self.lib.cab_set_ir_q23.argtypes = [ct.POINTER(ct.c_int32), ct.c_int]
        self.lib.cab_init.argtypes = []
        self.lib.cab_process.argtypes = [ct.POINTER(ct.c_float), ct.c_int, ct.c_int]
        values = (ct.c_int32 * len(ir_q23))(*ir_q23)
        self.lib.cab_set_ir_q23(values, len(ir_q23))
        self.set_knobs(knobs)
        self.lib.cab_init()

    def set_knobs(self, knobs):
        values = (ct.c_uint16 * len(knobs))(*knobs)
        self.lib.cab_set_knobs(values, len(knobs))

    def process(self, samples, module_switch):
        buffer = (ct.c_float * 128)(*samples)
        self.lib.cab_process(buffer, 128, 1 if module_switch else 0)
        return list(buffer)


class _Portable:
    def __init__(self, ir_float):
        self.lib = _load("portable_cab.dll")
        self.lib.portable_cab_state_bytes.restype = ct.c_size_t
        self.lib.portable_cab_init.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_float]
        self.lib.portable_cab_set_ir.argtypes = [ct.POINTER(ct.c_float), ct.c_size_t]
        self.lib.portable_cab_process.argtypes = [ct.POINTER(ct.c_float), ct.c_size_t]
        self.lib.portable_cab_reset.argtypes = []
        size = self.lib.portable_cab_state_bytes()
        self._memory = ct.create_string_buffer(size + 16)
        address = (ct.addressof(self._memory) + 7) & ~7
        if not self.lib.portable_cab_init(ct.c_void_p(address), size, 44100.0):
            raise RuntimeError("portable CAB init failed")
        values = (ct.c_float * len(ir_float))(*ir_float)
        if not self.lib.portable_cab_set_ir(values, len(ir_float)):
            raise RuntimeError("portable CAB IR rejected")

    def set_knobs(self, knobs):
        return None

    def process(self, samples, module_switch):
        if not module_switch:
            return list(samples)
        buffer = (ct.c_float * 128)(*samples)
        self.lib.portable_cab_process(buffer, 64)
        return list(buffer)


class CabStage:
    """A Chain-compatible cabinet stage backed by a host build."""

    def __init__(self, model, *, backend="original", raw=None, root=ROOT):
        if backend not in {"original", "portable"}:
            raise ValueError("CAB backend must be original or portable")
        self.model = model
        self.backend = backend
        self.root = Path(root)
        self.values = list(raw) if raw is not None else self.default_raw()
        self.enabled = 1
        self.bypass = 0
        self.ready = False
        self.block = 0
        self._engine = None
        resource = model.get("resource")
        if not resource:
            raise ValueError("CAB model has no IR resource")
        self.resource = resource
        data = (self.root / resource["path"]).read_bytes()
        offset = resource["offset"] + resource["sample_offset"]
        count = resource["samples"]
        self.ir_q23 = list(struct.unpack_from(f"<{count}i", data, offset))
        self.ir_sha256 = hashlib.sha256(
            data[resource["offset"]:resource["offset"] + resource["size"]]).hexdigest()
        self.ir_name = resource.get("display_name")

    def default_raw(self):
        # Raw domains expected by the C copy: mic 0..12, gain 0..255,
        # bass/middle/treble 0..255, low/high cut in the code's units.
        return [0, 200, 0, 0, 0, 0, 65535]

    def update(self, *, raw=None, friendly=None, enabled=None, bypass=None, tempo=None):
        if raw is not None:
            if len(raw) != 7:
                raise ValueError("CAB raw parameters are (mic, gain, bass, mid, treble, lowcut, hicut)")
            self.values = [int(value) for value in raw]
        if friendly:
            for name, value in friendly.items():
                match = next((p for p in self.model["parameters"]
                              if p["name"].casefold() == name.casefold()), None)
                if match is None:
                    raise ValueError(f"unknown CAB parameter {name!r}")
                if isinstance(value, str):
                    raise ValueError(f"{name}: use a raw integer for CAB")
                self.values[match["index"]] = int(value)
        if enabled is not None:
            self.enabled = 1 if enabled else 0
        if bypass is not None:
            self.bypass = int(bypass)
        if self._engine is not None:
            self._engine.set_knobs(self.values)

    def _new_engine(self):
        if self.backend == "original":
            return _Original(self.ir_q23, self.values)
        scale = 1.0 / (1 << 23)
        return _Portable([value * scale for value in self.ir_q23])

    def init(self):
        self._engine = self._new_engine()
        self.ready = True

    def reset(self):
        self.block = 0
        self.init()

    def process_bytes(self, block):
        if not self.ready:
            raise RuntimeError("initialize the CAB stage first")
        if len(block) != FLOATS.size:
            raise ValueError("expected 64 stereo frames (128 float32 scalars)")
        samples = list(FLOATS.unpack(block))
        processed = self._engine.process(samples, bool(self.enabled))
        self.block += 1
        return FLOATS.pack(*processed)

    def describe(self):
        return dict(backend=self.backend, ir_resource=self.model.get("resource"),
                    ir_sha256=self.ir_sha256, ir_name=self.ir_name,
                    raw_parameters=self.values,
                    experimental_variant=self.backend == "original",
                    note=("corrected host copy of the original algorithm; not "
                          "bit-identical to the commercial firmware"
                          if self.backend == "original" else
                          "independent portable reference, not the Hotone cabinet"))
