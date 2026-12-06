"""One isolated overlay with state persistent across 64-frame calls."""
import struct

from .emulator import Machine
from .memory_map import AUDIO, BYPASS, ENABLE, EXT, KNOBS, TEMPO
from .parameters import controls, knobs, uint

RATE, FRAMES, CHANNELS = 44100, 64, 2
SAMPLES = FRAMES * CHANNELS
FLOATS = struct.Struct(f"<{SAMPLES}f")


class Instance:
    def __init__(self, store, group, model_id, *, trace="reduced", budget=250000, fpscr=0,
                 sdram=True, step=False):
        self.store = store
        self.settings = dict(trace=trace, budget=budget, fpscr=fpscr, sdram=sdram, step=step)
        self.destroyed = False
        self.change_model(group, model_id)

    def change_model(self, group, model_id):
        self._open()
        self._adopt(self.store.overlay(group, model_id))

    def _adopt(self, overlay):
        values = knobs(overlay.model)
        machine = Machine(overlay, **self.settings)
        self.overlay, self.values, self.machine = overlay, values, machine
        self.enabled, self.bypass, self.tempo = 1, 0, 500
        self.ready, self.block = False, 0

    @classmethod
    def from_overlay(cls, overlay, *, trace="reduced", budget=250000, fpscr=0, sdram=True,
                     step=False):
        """Run an explicit overlay (for example a relocated payload)."""
        instance = cls.__new__(cls)
        instance.store = None
        instance.settings = dict(trace=trace, budget=budget, fpscr=fpscr, sdram=sdram, step=step)
        instance.destroyed = False
        instance._adopt(overlay)
        return instance

    @property
    def model(self):
        return self.overlay.model

    def _open(self):
        if self.destroyed:
            raise RuntimeError("instance destroyed")

    def update(self, *, raw=None, friendly=None, enabled=None, bypass=None, tempo=None):
        self._open()
        values = knobs(self.model, self.values if raw is None else raw, friendly)
        enable = self.enabled if enabled is None else int(enabled) if type(enabled) is bool else enabled
        bypass = self.bypass if bypass is None else uint(bypass, 255, "bypass ABI byte")
        tempo = self.tempo if tempo is None else uint(tempo, 65535, "tap tempo ABI")
        self.enabled = uint(enable, 1, "enable")
        self.values, self.bypass, self.tempo = values, bypass, tempo
        controls(self.machine.cpu, self.values, self.bypass, self.enabled, self.tempo)

    def _init(self, phase):
        self._open()
        self.ready = False
        self.update()
        self.machine.call(self.overlay.descriptor["init"], phase, self.block, KNOBS, TEMPO)
        self.ready = True

    def init(self):
        if self.ready:
            raise RuntimeError("instance already initialized; use reinit or reset")
        self._init("init")

    def reinit(self):
        self._init("reinit")

    def reset(self):
        self._open()
        self.machine = Machine(self.overlay, **self.settings)
        self.block = 0
        self._init("reset")

    def destroy(self):
        self.ready, self.destroyed, self.machine = False, True, None

    def process_bytes(self, block):
        if not self.ready:
            raise RuntimeError("initialize the instance first")
        if len(block) != FLOATS.size:
            raise ValueError("expected 64 stereo frames (512 bytes of interleaved float32)")
        cpu = self.machine.cpu
        cpu.mem_write(AUDIO, block)
        try:
            self.machine.call(self.overlay.descriptor["process"], "process", self.block,
                              AUDIO, SAMPLES, KNOBS, BYPASS, ENABLE, TEMPO, EXT)
        except RuntimeError:
            self.ready = False
            raise
        self.block += 1
        return bytes(cpu.mem_read(AUDIO, FLOATS.size))

    def process(self, values):
        return FLOATS.unpack(self.process_bytes(FLOATS.pack(*values)))
