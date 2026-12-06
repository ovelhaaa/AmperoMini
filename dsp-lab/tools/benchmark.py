"""Measure original overlays with persistent state and guarded execution."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import statistics
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime import DSPFault, FRAMES, Instance, RATE, Store
from runtime.instance import FLOATS
from runtime.memory_map import AUDIO

PRIORITY = (0, 2, 25, 36, 47, 52)


def timer():
    return perf_counter_ns()


def environment():
    cpu = platform.processor()
    if Path("/proc/cpuinfo").is_file():
        cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")), cpu)
    import unicorn
    return dict(platform=platform.platform(), cpu=cpu, python=platform.python_version(),
                unicorn=unicorn.__version__)


def summary(nanos):
    if not nanos:
        return None
    ordered = sorted(nanos)
    return dict(mean_ms=statistics.mean(nanos) / 1e6,
                median_ms=statistics.median(nanos) / 1e6,
                p95_ms=ordered[math.ceil(.95 * len(nanos)) - 1] / 1e6,
                p99_ms=ordered[math.ceil(.99 * len(nanos)) - 1] / 1e6,
                max_ms=max(nanos) / 1e6, total_s=sum(nanos) / 1e9,
                realtime_factor=sum(nanos) / 1e9 / (len(nanos) * FRAMES / RATE))


def input_block(index):
    # Four deterministic segments repeat every 512 blocks, including silence and near full scale.
    amplitude = (.004, .35, .97, 0)[(index // 128) % 4]
    left = [amplitude * math.sin(2 * math.pi * 431 * (index * FRAMES + i) / RATE)
            for i in range(FRAMES)]
    return FLOATS.pack(*(value for x in left for value in (x, x * .625)))


def measure(store, number, blocks, warmup, trace):
    start = timer()
    result = dict(id=number, name=store.describe("AMP", number)["display_name"], trace=trace,
                  init_ok=False, process_ok=False, blocks=0, warmup_blocks=warmup)
    times, warmup_times, transfer_times = [], [], []
    digest = hashlib.sha256()
    peak = energy = squares = scalar_count = invalid = 0
    modified = False
    instance = None
    try:
        instance = Instance(store, "AMP", number, trace=trace)
        result["load_ms"] = (timer() - start) / 1e6
        result["knobs"] = instance.values
        result["overlay_sha256"] = instance.overlay.descriptor["sha256"]
        start = timer()
        instance.init()
        result.update(init_ok=True, init_ms=(timer() - start) / 1e6)
        for n in range(warmup):
            incoming = input_block(n)
            start = timer()
            instance.process_bytes(incoming)
            warmup_times.append(timer() - start)
        machine = instance.machine
        base_instructions = machine.instructions
        for n in range(blocks):
            incoming = input_block(n + warmup)
            start = timer()
            output = instance.process_bytes(incoming)
            times.append(timer() - start)
            digest.update(output)
            modified |= incoming != output
            values = FLOATS.unpack(output)
            for x in values:
                if math.isfinite(x):
                    peak = max(peak, abs(x))
                    energy += x * x
                    scalar_count += 1
                else:
                    invalid += 1
        result["process_ok"] = True
        for _ in range(min(512, blocks)):
            start = timer()
            machine.cpu.mem_write(AUDIO, incoming)
            machine.cpu.mem_read(AUDIO, FLOATS.size)
            transfer_times.append(timer() - start)
        if trace == "full":
            result["instructions_per_block"] = (machine.instructions - base_instructions) / blocks
    except DSPFault as error:
        result["failure"] = error.report
    except ValueError as error:
        result["error"] = str(error)
    if instance:
        result["memory"] = instance.machine.stats()
    result.update(blocks=len(times), audio_s=len(times) * FRAMES / RATE,
                  timing=summary(times), warmup=summary(warmup_times), transfer_only=summary(transfer_times),
                  nonfinite=invalid, peak=peak, rms=math.sqrt(energy / scalar_count) if scalar_count else None,
                  modified=modified, output_sha256=digest.hexdigest() if times else None)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--models", default="0", help="comma-separated AMP IDs, priority or all")
    cli.add_argument("--trace", choices=("full", "reduced", "both"), default="both")
    cli.add_argument("--blocks", type=int, default=12)
    cli.add_argument("--warmup", type=int, default=2)
    cli.add_argument("--repeat", action="store_true")
    args = cli.parse_args()
    if args.blocks <= 0 or args.warmup < 0:
        cli.error("expected positive blocks and nonnegative warmup")
    models = range(55) if args.models == "all" else PRIORITY if args.models == "priority" else [
        int(value) for value in args.models.split(",")]
    modes = ("full", "reduced") if args.trace == "both" else (args.trace,)
    start = timer()
    store = Store()
    result = dict(environment=environment(), extraction_catalog_ms=(timer() - start) / 1e6,
                  package_sha256=store.catalog["package_sha256"], results=[])
    for number in models:
        for trace in modes:
            row = measure(store, number, args.blocks, args.warmup, trace)
            if args.repeat and row["process_ok"]:
                repeat = measure(store, number, args.blocks, args.warmup, trace)
                row["repeat_bit_exact"] = (repeat["process_ok"] and
                                           repeat["output_sha256"] == row["output_sha256"])
                row["repeat_max_abs_error"] = 0.0 if row["repeat_bit_exact"] else None
            result["results"].append(row)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
