"""Musical-continuity measurements for live AMP parameter changes.

These metrics describe what the runtime actually does; they are not a claim of
perceptual transparency.  The hard acceptance gates are: every sample finite,
no full state reset during an ordinary parameter update, and no silent dropout
when a parameter remains in a non-muting range.  The discontinuity indicators
(click ratio, boundary jump, DC step) are reported per model and parameter so
they can be reviewed and compared with the reinit behaviour that M1.5 used.
"""
from dataclasses import dataclass, field
import math

from .instance import FLOATS, SAMPLES
from .memory_map import AMP_STATE_BASE, AMP_STATE_SIZE


def state_digest(instance):
    return bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))


def block_samples(block):
    return FLOATS.unpack(block)


def _percentile(sorted_values, percent):
    if not sorted_values:
        return 0.0
    rank = int(math.ceil(percent / 100.0 * len(sorted_values)))
    rank = min(max(rank, 1), len(sorted_values))
    return sorted_values[rank - 1]


def _rms(values):
    if not values:
        return 0.0
    return math.sqrt(sum(value * value for value in values) / len(values))


def _mean(values):
    return sum(values) / len(values) if values else 0.0


@dataclass
class RunMetrics:
    blocks: int
    expected_blocks: int
    samples: int
    non_finite: int
    max_step: float
    step_p999: float
    max_boundary_jump: float
    max_boundary_ratio: float
    max_dc: float
    max_dc_step: float
    min_energy_ratio: float
    max_energy_ratio: float
    state_resets: int
    possible_clicks: int
    details: list = field(default_factory=list)
    failure: dict = None


def _analyse_outputs(outputs, update_blocks, state_resets, expected_blocks):
    channels = ([], [])
    block_rms = []
    block_dc = []
    non_finite = 0
    for index, block in enumerate(outputs):
        values = block_samples(block)
        left = values[0::2]
        right = values[1::2]
        channels[0].extend(left)
        channels[1].extend(right)
        non_finite += sum(1 for value in values if not math.isfinite(value))
        block_rms.append(max(_rms(left), _rms(right)))
        block_dc.append(max(abs(_mean(left)), abs(_mean(right))))

    steps = []
    for channel in channels:
        steps.extend(abs(channel[index] - channel[index - 1])
                     for index in range(1, len(channel)))
    ordered = sorted(steps)
    step_p999 = _percentile(ordered, 99.9)
    max_step = ordered[-1] if ordered else 0.0

    max_jump = 0.0
    max_ratio = 0.0
    max_dc_step = 0.0
    min_energy_ratio = float("inf")
    max_energy_ratio = 0.0
    possible_clicks = 0
    details = []
    for block_index in update_blocks:
        if block_index <= 0 or block_index >= len(outputs):
            continue
        previous = block_samples(outputs[block_index - 1])
        current = block_samples(outputs[block_index])
        jumps = [abs(current[0] - previous[-2]), abs(current[1] - previous[-1])]
        jump = max(jumps)
        # Local first-difference scale: 4 blocks before and after the update.
        # Each channel must be compared with the previous sample of the SAME
        # channel; the M1.6 loop repeated channel 0 twice and could report a
        # false click when only the right channel moved.
        local = []
        low = max(1, block_index - 4)
        high = min(len(outputs), block_index + 4)
        for index in range(low, high):
            values = block_samples(outputs[index])
            for channel in (0, 1):
                local.extend(abs(values[position] - values[position - 2])
                             for position in range(channel + 2, len(values), 2))
        local.sort()
        local_p999 = _percentile(local, 99.9)
        ratio = jump / max(local_p999, 1e-9)
        pre_rms = _rms([value for block in outputs[max(0, block_index - 4):block_index]
                        for value in block_samples(block)])
        post_rms = _rms([value for block in outputs[block_index:block_index + 4]
                         for value in block_samples(block)])
        # Signed DC difference per channel, then absolute value.  Taking the
        # absolute value of each side first would report 0.2 for a -0.2 -> +0.2
        # step instead of the real 0.4 step.
        pre_blocks = outputs[max(0, block_index - 4):block_index]
        post_blocks = outputs[block_index:block_index + 4]
        channel_steps = []
        for channel in (0, 1):
            pre_dc = _mean([_mean(block_samples(block)[channel::2])
                            for block in pre_blocks]) if pre_blocks else 0.0
            post_dc = _mean([_mean(block_samples(block)[channel::2])
                             for block in post_blocks]) if post_blocks else 0.0
            channel_steps.append(abs(post_dc - pre_dc))
        max_dc_step = max(max_dc_step, max(channel_steps, default=0.0))
        pre_dc = max(abs(_mean(block_samples(block)[0::2])) for block in pre_blocks) \
            if pre_blocks else 0.0
        post_dc = max(abs(_mean(block_samples(block)[0::2])) for block in post_blocks)
        energy_ratio = post_rms / pre_rms if pre_rms > 1e-12 else (
            1.0 if post_rms <= 1e-12 else float("inf"))
        min_energy_ratio = min(min_energy_ratio, energy_ratio)
        max_energy_ratio = max(max_energy_ratio, energy_ratio)
        max_jump = max(max_jump, jump)
        max_ratio = max(max_ratio, ratio)
        click = jump > 0.1 and ratio > 6.0
        possible_clicks += 1 if click else 0
        details.append(dict(block=block_index, boundary_jump=jump,
                            local_p999=local_p999, ratio=ratio,
                            energy_ratio=energy_ratio,
                            dc_before=pre_dc, dc_after=post_dc,
                            channel_dc_steps=channel_steps,
                            possible_click=click))
    return RunMetrics(
        blocks=len(outputs),
        expected_blocks=expected_blocks,
        samples=sum(len(block_samples(block)) for block in outputs),
        non_finite=non_finite,
        max_step=max_step,
        step_p999=step_p999,
        max_boundary_jump=max_jump,
        max_boundary_ratio=max_ratio,
        max_dc=max(block_dc) if block_dc else 0.0,
        max_dc_step=max_dc_step,
        min_energy_ratio=(min_energy_ratio if min_energy_ratio != float("inf") else 1.0),
        max_energy_ratio=(max_energy_ratio if max_energy_ratio != float("inf") else 1.0),
        state_resets=state_resets,
        possible_clicks=possible_clicks,
        details=details,
    )


def run_live(instance, blocks, events, *, reset_at=()):
    """Process `blocks` applying `events[index]` as live updates.

    ``reset_at`` runs ``instance.reinit()`` at those indices instead of the live
    update, providing the M1.5 comparison point.
    """
    instance.init()
    outputs = []
    state_resets = 0
    update_blocks = []
    failure = None
    try:
        for index, block in enumerate(blocks):
            event = events.get(index)
            if event:
                before = state_digest(instance)
                payload = event.get("update", event) if isinstance(event, dict) else event
                instance.update(**payload)
                if index in reset_at:
                    # M1.5 firmware behaviour for PARAMS: clear the 6 KiB state
                    # slot and run init again.  ``reset`` is the explicit full
                    # reset; ``reinit`` (no state clear) is a different path.
                    instance.reset()
                after = state_digest(instance)
                if before != after:
                    state_resets += 1
                update_blocks.append(index)
            outputs.append(instance.process_bytes(block))
    except Exception as error:  # DSPFault or runtime limit
        failure = dict(reason=str(error))
    metrics = _analyse_outputs(outputs, update_blocks, state_resets, len(blocks))
    metrics.failure = failure
    return metrics, outputs


def metric_dict(metrics):
    return dict(blocks=metrics.blocks, expected_blocks=metrics.expected_blocks,
                samples=metrics.samples,
                non_finite=metrics.non_finite, max_step=metrics.max_step,
                step_p999=metrics.step_p999,
                max_boundary_jump=metrics.max_boundary_jump,
                max_boundary_ratio=metrics.max_boundary_ratio,
                max_dc=metrics.max_dc, max_dc_step=metrics.max_dc_step,
                min_energy_ratio=metrics.min_energy_ratio,
                max_energy_ratio=metrics.max_energy_ratio,
                state_resets=metrics.state_resets,
                possible_clicks=metrics.possible_clicks,
                details=metrics.details, failure=metrics.failure)


def evaluate(gate=True):
    """Hard-gate evaluation used by the tool and tests."""
    def check(metrics):
        problems = []
        if metrics.failure:
            problems.append(f"runtime failure: {metrics.failure}")
        if metrics.blocks != metrics.expected_blocks:
            problems.append(
                f"incomplete run: {metrics.blocks}/{metrics.expected_blocks} blocks")
        if metrics.non_finite:
            problems.append(f"{metrics.non_finite} non-finite samples")
        if metrics.state_resets:
            problems.append(f"{metrics.state_resets} state resets")
        if metrics.min_energy_ratio < 0.01:
            problems.append(f"dropout energy ratio {metrics.min_energy_ratio:.4g}")
        if metrics.max_dc_step > 0.25:
            problems.append(f"large DC step {metrics.max_dc_step:.4g}")
        if metrics.max_dc > 0.75:
            problems.append(f"extreme DC offset {metrics.max_dc:.4g}")
        return problems
    return check if gate else (lambda metrics: [])
