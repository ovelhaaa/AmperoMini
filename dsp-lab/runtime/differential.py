"""Differential execution of an original overlay and its relocated candidate."""
from dataclasses import dataclass, field
import hashlib
import math
import struct

from .instance import FLOATS, SAMPLES, Instance
from .memory_map import AMP_STATE_SIZE, PAGE
from .relocation import STRATEGIES, RelocatedOverlay


def noise_block(index, seed=0x51A7):
    values = []
    for frame in range(SAMPLES // 2):
        n = index * 64 + frame
        left = (((n * 1103515245 + seed) >> 16) & 0x7FFF) / 16384.0 - 1.0
        values.extend((left * 0.35, left * 0.22))
    return FLOATS.pack(*values)


def sine_block(index, amplitude, frequency, phase=0.0, right=0.625, rate=44100):
    values = []
    for frame in range(SAMPLES // 2):
        sample = amplitude * math.sin(2 * math.pi * frequency * (index * 64 + frame) / rate + phase)
        values.extend((sample, sample * right))
    return FLOATS.pack(*values)


def multitone_block(index, amplitude=0.25, rate=44100):
    values = []
    tones = (110.0, 431.0, 997.0, 3100.0)
    for frame in range(SAMPLES // 2):
        n = index * 64 + frame
        sample = sum(amplitude * math.sin(2 * math.pi * tone * n / rate + tone)
                     for tone in tones) / len(tones)
        values.extend((sample, sample))
    return FLOATS.pack(*values)


def impulse_block():
    values = [0.0] * SAMPLES
    values[0], values[1] = 0.5, 0.25
    return FLOATS.pack(*values)


def ramp_block(index):
    values = []
    for frame in range(SAMPLES // 2):
        n = index * 64 + frame
        left = 0.97 * ((n % 512) / 256.0 - 1.0)
        values.extend((left, left))
    return FLOATS.pack(*values)


@dataclass
class Sequence:
    """Ordered blocks and control events used for both executions."""

    name: str
    blocks: list = field(default_factory=list)
    events: dict = field(default_factory=dict)

    def add(self, block, event=None):
        index = len(self.blocks)
        self.blocks.append(block)
        if event:
            self.events[index] = event


def standard_sequence(blocks=24, *, continuous=True):
    sequence = Sequence("standard")
    sequence.add(FLOATS.pack(*([0.0] * SAMPLES)))
    sequence.add(impulse_block())
    for index in range(blocks):
        phase = index % 6
        if phase == 0:
            sequence.add(sine_block(index, 0.004, 431.0))
        elif phase == 1:
            sequence.add(sine_block(index, 0.35, 431.0))
        elif phase == 2:
            sequence.add(sine_block(index, 0.97, 97.0))
        elif phase == 3:
            sequence.add(multitone_block(index))
        elif phase == 4:
            sequence.add(noise_block(index))
        else:
            sequence.add(ramp_block(index))
    if continuous:
        for index in range(max(8, blocks)):
            sequence.add(noise_block(1000 + index, seed=index))
    return sequence


def transition_sequence(model):
    """Parameters, enable, bypass, reinit, reset and amplitude transitions."""
    definitions = model["parameters"]
    defaults = [parameter["default"] for parameter in definitions]
    first = definitions[0]
    maximum = first["max"]
    if isinstance(maximum, dict):
        maximum = maximum["sync_off_on"][0]
    if maximum > defaults[0]:
        alternative = maximum
    elif maximum == 1:
        alternative = 1 - defaults[0]
    else:
        alternative = max(0, defaults[0] // 2)
    sequence = Sequence("transitions")
    for index in range(8):
        sequence.add(sine_block(index, 0.2, 220.0))
    sequence.add(sine_block(9, 0.2, 220.0),
                 {"update": {"friendly": {first["name"]: alternative}}})
    sequence.add(sine_block(10, 0.2, 220.0))
    sequence.add(sine_block(11, 0.2, 220.0), {"update": {"raw": defaults}})
    sequence.add(sine_block(12, 0.2, 220.0), {"update": {"enabled": 0}})
    sequence.add(sine_block(13, 0.2, 220.0))
    sequence.add(sine_block(14, 0.2, 220.0), {"update": {"enabled": 1, "bypass": 1}})
    sequence.add(sine_block(15, 0.2, 220.0))
    sequence.add(sine_block(16, 0.2, 220.0), {"update": {"bypass": 0}, "reinit": True})
    sequence.add(sine_block(17, 0.2, 220.0))
    sequence.add(sine_block(18, 0.2, 220.0), {"reset": True})
    sequence.add(sine_block(19, 0.2, 220.0))
    sequence.add(impulse_block(), {"update": {"friendly": {first["name"]: defaults[0]}}})
    for index in range(4):
        sequence.add(sine_block(20 + index, 0.97, 660.0))
    return sequence


def _apply(instance, event):
    if event is None:
        return
    if event.get("reset"):
        instance.reset()
        return
    if event.get("reinit"):
        instance.reinit()
        return
    if "update" in event:
        instance.update(**event["update"])


def _state(instance):
    region = next(region for region in instance.machine.regions if region.name == "DTCM")
    return bytes(instance.machine.cpu.mem_read(region.start, region.size))


@dataclass
class Run:
    name: str
    outputs: list
    states: list
    digest: str
    output_digest: str
    blocks: int
    failure: dict = None
    stats: dict = None
    base: int = 0
    size: int = 0


def execute(instance, sequence, label):
    outputs, states = [], []
    digest = hashlib.sha256()
    output_digest = hashlib.sha256()
    failure = None
    try:
        instance.init()
        states.append(_state(instance))
        for index, block in enumerate(sequence.blocks):
            _apply(instance, sequence.events.get(index))
            processed = instance.process_bytes(block)
            outputs.append(processed)
            states.append(_state(instance))
            digest.update(processed)
            output_digest.update(bytes(processed))
    except Exception as error:  # DSPFault or runtime limit
        failure = getattr(error, "report", None) or dict(reason=str(error))
    descriptor = instance.overlay.descriptor
    return Run(label, outputs, states, digest.hexdigest(), output_digest.hexdigest(),
               len(outputs), failure, instance.machine.stats() if instance.machine else None,
               descriptor["base"], descriptor["size"])


def normalize_fault(fault, base, size):
    """Express a fault report in base-relative terms for A/B comparison."""
    if not fault:
        return None

    def norm(value):
        return value - base if isinstance(value, int) and base <= value <= base + size else value

    instruction = fault.get("instruction") or ""
    return dict(reason=fault.get("reason"), instruction=instruction.split(" ")[0],
                phase=fault.get("phase"), block=fault.get("block"),
                pc=norm(fault.get("pc")), lr=norm(fault.get("lr")),
                address=norm(fault.get("address")),
                registers={name: norm(value)
                           for name, value in (fault.get("registers") or {}).items()})


def _normalized_spans(stats, delta):
    spans = {}
    for key, (low, high) in ((stats or {}).get("data_spans") or {}).items():
        if key.rsplit(":", 1)[0] in ("overlay", "descriptor"):
            low, high = low + delta, high + delta
        spans[key] = [low, high]
    return spans


def compare_runs(reference, candidate):
    common = min(len(reference.outputs), len(candidate.outputs))
    max_error = 0.0
    squared = 0.0
    count = 0
    first_difference = None
    for index in range(common):
        left = FLOATS.unpack(reference.outputs[index])
        right = FLOATS.unpack(candidate.outputs[index])
        for position, (a, b) in enumerate(zip(left, right)):
            difference = abs(a - b)
            max_error = max(max_error, difference)
            squared += difference * difference
            count += 1
            if difference and first_difference is None:
                first_difference = dict(block=index, scalar=position, reference=a, candidate=b)
    state_differences = [index for index in range(min(len(reference.states), len(candidate.states)))
                         if reference.states[index] != candidate.states[index]]
    fault_equivalent = None
    if reference.failure and candidate.failure:
        left = normalize_fault(reference.failure, reference.base, reference.size)
        right = normalize_fault(candidate.failure, candidate.base, candidate.size)
        fault_equivalent = left == right
    reference_spans = _normalized_spans(reference.stats, 0)
    candidate_spans = _normalized_spans(candidate.stats, reference.base - candidate.base)
    return dict(
        bit_exact=reference.digest == candidate.digest and
                  not reference.failure and not candidate.failure and
                  len(reference.outputs) == len(candidate.outputs),
        output_bit_exact=all(a == b for a, b in zip(reference.outputs, candidate.outputs)),
        state_bit_exact=not state_differences,
        state_differences=state_differences[:16],
        blocks_compared=common, reference_blocks=len(reference.outputs),
        candidate_blocks=len(candidate.outputs),
        max_abs_error=max_error, rmse=math.sqrt(squared / count) if count else None,
        first_difference=first_difference, fault_equivalent=fault_equivalent,
        memory_spans_equal=reference_spans == candidate_spans,
        reference_spans=reference_spans, candidate_spans=candidate_spans,
        reference_failure=reference.failure, candidate_failure=candidate.failure,
        reference_output_sha256=reference.output_digest,
        candidate_output_sha256=candidate.output_digest,
        reference_state_sha256=hashlib.sha256(b"".join(reference.states)).hexdigest(),
        candidate_state_sha256=hashlib.sha256(b"".join(candidate.states)).hexdigest(),
    )


def build_pair(store, group, model_id, manifest, strategy):
    """Reference instance at the original base and candidate at the new base."""
    original = store.overlay(group, model_id)
    reference = Instance.from_overlay(original)
    relocated = RelocatedOverlay.build(store, group, model_id, manifest, strategy)
    candidate = Instance.from_overlay(relocated)
    return reference, candidate, relocated


def old_base_mapped(candidate):
    old_base = candidate.overlay.descriptor["original_base"]
    return any(page == (old_base & -PAGE) for page in candidate.machine.pages)


def validate(store, group, model_id, manifest, strategy="itcm", *, sequence=None,
             trace="reduced", sdram=False, step=False):
    reference_machine = Instance.from_overlay(store.overlay(group, model_id),
                                              trace=trace, sdram=sdram, step=step)
    relocated = RelocatedOverlay.build(store, group, model_id, manifest, strategy)
    candidate_machine = Instance.from_overlay(relocated, trace=trace, sdram=sdram, step=step)
    sequence = sequence or standard_sequence()
    reference = execute(reference_machine, sequence, "original")
    candidate = execute(candidate_machine, sequence, "relocated")
    result = compare_runs(reference, candidate)
    result.update(group=group, id=model_id, strategy=strategy,
                  sequence=sequence.name, trace=trace, sdram=sdram, step=step,
                  original_base=store.overlay(group, model_id).descriptor["base"],
                  relocated_base=STRATEGIES[strategy]["base"],
                  old_base_mapped=old_base_mapped(candidate_machine),
                  patches=relocated.patches["patch_count"],
                  relocated_sha256=relocated.patches["sha256_relocated"],
                  reference_stats=reference.stats, candidate_stats=candidate.stats)
    if trace == "full" and not reference.failure and not candidate.failure:
        base = store.overlay(group, model_id).descriptor["base"]
        delta = STRATEGIES[strategy]["base"] - base
        normalized = sorted((address - delta, target - delta)
                            for address, target in candidate_machine.machine.indirect)
        result["indirect_targets_equal"] = (
            sorted(reference_machine.machine.indirect) == normalized)
        result["instructions_equal"] = (
            reference_machine.machine.instructions == candidate_machine.machine.instructions)
    return result
