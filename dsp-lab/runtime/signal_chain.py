"""Ordered stages with opt-in MainDSP routing for the noise gate."""
from .instance import FLOATS


class Chain:
    def __init__(self, stages, *, nr_sidechain=False):
        self.stages = dict(stages)
        if len(self.stages) != len(stages):
            raise ValueError("duplicate stage names")
        self.nr_sidechain = nr_sidechain

    def process_bytes(self, block):
        original = block
        for name, stage in self.stages.items():
            if self.nr_sidechain and name == "NR" and stage.enabled:
                routed = list(FLOATS.unpack(block))
                routed[1::2] = FLOATS.unpack(original)[0::2]
                block = FLOATS.pack(*routed)
            block = stage.process_bytes(block)
        return block
