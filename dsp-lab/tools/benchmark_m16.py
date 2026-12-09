#!/usr/bin/env python3
"""M1.6 host benchmark for the AMP and cabinet engines.

IMPORTANT: this tool runs on the host.  Its Unicorn instruction counts and
wall-clock times are preliminary indicators, NOT measured Cortex-M7 cycles.
The only cycle counts that may be reported as hardware performance come from
the firmware's DWT instrumentation on a physical board.

The recovered AMP ABI processes exactly 64 interleaved stereo frames (128
scalars) per call.  The requested 32/64/128/256-sample block sizes are reported
as native-call aggregates; a 32-frame block would require an ABI change and is
not claimed as supported.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB))
sys.path.insert(0, str(LAB / "tools"))

from runtime import Store  # noqa: E402
from runtime.differential import guitar_block, noise_block, sine_block  # noqa: E402
from runtime.instance import Instance  # noqa: E402
from runtime.relocation import RelocatedOverlay  # noqa: E402

PRIORITY = (0, 2, 25, 36, 47, 52)
EMULATOR_STEP = (3, 10, 24)
FRAMES = 64
SCALARS = 128


def block_for(index):
    if index % 4 == 0:
        return sine_block(index, 0.3, 220.0)
    if index % 4 == 1:
        return guitar_block(index)
    return noise_block(index, seed=index + 1)


def measure_instructions(relocated, blocks, step=False):
    instance = Instance.from_overlay(relocated, trace="full", sdram=False, step=step)
    instance.init()
    init_instructions = instance.machine.instructions
    per_block = []
    for block in blocks:
        before = instance.machine.instructions
        instance.process_bytes(block)
        per_block.append(instance.machine.instructions - before)
    return dict(init=init_instructions, per_block=per_block,
                mean=statistics.fmean(per_block) if per_block else 0)


def measure_wall(relocated, blocks, step=False):
    instance = Instance.from_overlay(relocated, trace="reduced", sdram=False, step=step)
    start = time.perf_counter()
    instance.init()
    init_seconds = time.perf_counter() - start
    times = []
    for block in blocks:
        start = time.perf_counter()
        instance.process_bytes(block)
        times.append(time.perf_counter() - start)
    return dict(init_seconds=init_seconds, per_block=times,
                mean=statistics.fmean(times) if times else 0.0,
                median=statistics.median(times) if times else 0.0,
                maximum=max(times) if times else 0.0)


def measure_update(instance, iterations=1000):
    raw = list(instance.values)
    start = time.perf_counter()
    for index in range(iterations):
        raw[0] = (raw[0] + 1) % 101
        instance.update(raw=raw)
    elapsed = time.perf_counter() - start
    return dict(iterations=iterations, total_seconds=elapsed,
                seconds_per_update=elapsed / iterations,
                updates_per_second=iterations / elapsed if elapsed else None)


def measure_switch(store, model_ids, iterations=8):
    times = []
    for index in range(iterations):
        model_id = model_ids[index % len(model_ids)]
        start = time.perf_counter()
        instance = Instance(store, "AMP", model_id, sdram=False)
        instance.init()
        instance.process_bytes(sine_block(index, 0.2, 220.0))
        times.append(time.perf_counter() - start)
    return dict(iterations=iterations, mean_seconds=statistics.fmean(times),
                maximum=max(times))


def cabinet_benchmark(store, blocks, repeats=3):
    """Time the corrected host cabinet copy over the requested blocks."""
    from runtime.cab import CabStage

    model = next((row for row in store.models.values()
                  if row.get("group") == "CAB" and row.get("resource")), None)
    if model is None:
        return dict(available=False, reason="catalog has no CAB IR resource")
    try:
        stage = CabStage(model, backend="original")
        stage.init()
        samples = [bytearray(block) for block in blocks]
        times = []
        for _ in range(repeats):
            for block in samples:
                start = time.perf_counter()
                stage.process_bytes(bytes(block))
                times.append(time.perf_counter() - start)
        return dict(available=True, model=model.get("display_name"),
                    blocks=len(times), median_seconds=statistics.median(times),
                    mean_seconds=statistics.fmean(times),
                    max_seconds=max(times),
                    seconds_per_sample=statistics.median(times) / SCALARS,
                    backend="original (corrected host copy)")
    except Exception as error:
        return dict(available=False, reason=f"{type(error).__name__}: {error}")


def amp_cab_benchmark(store, blocks):
    """Time AMP:0 followed by the cabinet for the same block set."""
    from runtime.cab import CabStage

    model = next((row for row in store.models.values()
                  if row.get("group") == "CAB" and row.get("resource")), None)
    amp_model = store.describe("AMP", 0)
    manifest = json.loads(
        (LAB / "reports" / "relocation" / "manifests" / "AMP_0.json").read_text())
    relocated = RelocatedOverlay.build(store, "AMP", 0, manifest, "itcm")
    if model is None:
        return dict(available=False, reason="catalog has no CAB IR resource")
    try:
        amp = Instance.from_overlay(relocated, sdram=False)
        amp.init()
        cab = CabStage(model, backend="original")
        cab.init()
        times = []
        for block in blocks:
            start = time.perf_counter()
            amp_out = amp.process_bytes(block)
            cab.process_bytes(amp_out)
            times.append(time.perf_counter() - start)
        return dict(available=True, amp_model=amp_model["display_name"],
                    blocks=len(times), median_seconds=statistics.median(times),
                    max_seconds=max(times),
                    seconds_per_sample=statistics.median(times) / SCALARS)
    except Exception as error:
        return dict(available=False, reason=f"{type(error).__name__}: {error}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", default="priority")
    parser.add_argument("--blocks", type=int, default=8)
    parser.add_argument("--json", type=Path,
                        default=LAB / "reports" / "m16_benchmark.json")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args(argv)

    store = Store(ROOT)
    ids = (list(PRIORITY) if args.models == "priority" else
           list(range(55)) if args.models == "all" else
           [int(value) for value in args.models.split(",")])
    blocks = [block_for(index) for index in range(args.blocks)]
    rows = []
    for model_id in ids:
        print(f"AMP:{model_id}", flush=True)
        model = store.describe("AMP", model_id)
        relocated = RelocatedOverlay.build(
            store, "AMP", model_id,
            json.loads((LAB / "reports" / "relocation" / "manifests" /
                        f"AMP_{model_id}.json").read_text()),
            "itcm")
        step = model_id in EMULATOR_STEP
        try:
            instructions = measure_instructions(relocated, blocks[:2], step=step)
            wall = measure_wall(relocated, blocks, step=step)
            instance = Instance.from_overlay(relocated, sdram=False, step=step)
            instance.init()
            update = measure_update(instance, 500)
            rows.append(dict(
                id=model_id, name=model["display_name"], step_mode=step,
                instructions=instructions, wall=wall,
                instruction_blocks=len(instructions["per_block"]),
                timing_blocks=len(wall["per_block"]),
                instructions_per_sample=instructions["mean"] / SCALARS,
                instructions_per_block_native=instructions["mean"],
                host_ns_per_sample=(wall["median"] * 1e9) / SCALARS,
                update=update,
            ))
        except Exception as error:
            rows.append(dict(id=model_id, name=model["display_name"],
                             step_mode=step, error=f"{type(error).__name__}: {error}"))

    switching = measure_switch(store, ids[:min(6, len(ids))])
    document = dict(
        schema="ampero-m16-benchmark/1",
        physical_execution=False,
        note=("Host Unicorn instruction counts and host wall-clock timings are "
              "preliminary indicators, not measured Cortex-M7 performance. "
              "DWT cycle counts are produced only by the firmware on hardware."),
        coverage=dict(
            instruction_blocks=2,
            timing_blocks=len(blocks),
            explanation=("Instruction counts use the first two deterministic "
                         "blocks per model; wall-clock timing uses the full "
                         "block list.  The two counts are reported separately "
                         "in every row."),
        ),
        native_block=dict(frames=FRAMES, scalars=SCALARS,
                          supported_block_sizes=[64],
                          aggregate_block_sizes=[128, 256],
                          unsupported_block_sizes=[32],
                          explanation=("The recovered ABI processes 64 frames per "
                                       "call; 128/256 are 2/4 native calls and 32 "
                                       "would need an ABI change.")),
        block_sizes={str(size): ("native" if size == 64 else
                                 "aggregate" if size in (128, 256) else
                                 "unsupported") for size in (32, 64, 128, 256)},
        models=ids,
        rows=rows,
        model_switching=switching,
        cabinet=cabinet_benchmark(store, blocks),
        amp_cab=amp_cab_benchmark(store, blocks),
        summary=dict(
            models=len(rows),
            completed=sum(1 for row in rows if "error" not in row),
            step_mode=sum(1 for row in rows if row["step_mode"]),
            max_instructions_per_block=max(
                (row["instructions"]["mean"] for row in rows if "error" not in row),
                default=0),
            max_host_ns_per_block=max(
                (row["wall"]["maximum"] * 1e9 for row in rows if "error" not in row),
                default=0),
        ),
    )
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8") as handle:
            handle.write("id,name,instructions_per_block,instructions_per_sample,"
                         "host_ns_per_sample,step_mode\n")
            for row in rows:
                if "error" in row:
                    continue
                handle.write(f"{row['id']},{row['name']},"
                             f"{row['instructions_per_block_native']:.3f},"
                             f"{row['instructions_per_sample']:.3f},"
                             f"{row['host_ns_per_sample']:.3f},"
                             f"{int(row['step_mode'])}\n")
    print(json.dumps(document["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
