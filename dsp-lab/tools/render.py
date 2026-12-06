"""Render a 44.1 kHz WAVE through original overlays."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime import DSPFault, FRAMES, Instance, SAMPLES, Store
from runtime.cab import CabStage
from runtime.instance import FLOATS
from runtime.signal_chain import Chain
from runtime.parameters import presentation
from runtime.wav import decode, encode


def spec(value):
    group, sep, model = value.partition(":")
    if not sep or not model.isdecimal():
        raise argparse.ArgumentTypeError("expected GROUP:ID")
    return group.upper(), int(model)


def assignment(value):
    name, sep, label = value.partition("=")
    if not sep or not name.strip() or not label.strip():
        raise argparse.ArgumentTypeError("expected NAME=VALUE")
    label = label.strip()
    try:
        return name.strip(), int(label)
    except ValueError:
        return name.strip(), label


def events(path, stage_names, blocks):
    if path is None:
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, list):
        raise ValueError("automation must be a list")
    result = {}
    for event in data:
        if not isinstance(event, dict):
            raise ValueError("expected an automation event object")
        changes = dict(event)
        index, stage = changes.pop("block", None), changes.pop("stage", None)
        if type(index) is not int or not 0 <= index < blocks or stage not in stage_names:
            raise ValueError("automation event references an invalid block or stage")
        if not changes or changes.keys() - {"raw", "friendly", "enabled", "bypass", "tempo"}:
            raise ValueError("automation event has unsupported fields")
        result.setdefault(index, []).append((stage, changes))
    return result


def render(samples, chain, automation, input_gain=1.0, output_gain=1.0):
    if len(samples) % 2 or not all(map(math.isfinite, (input_gain, output_gain))):
        raise ValueError("invalid stereo samples or gain")
    result = []
    for n, start in enumerate(range(0, len(samples), SAMPLES)):
        for stage, changes in automation.get(n, ()):
            chain.stages[stage].update(**changes)
        values = [x * input_gain for x in samples[start:start + SAMPLES]]
        count = len(values)
        block = FLOATS.pack(*values, *([0.0] * (SAMPLES - count)))
        processed = FLOATS.unpack(chain.process_bytes(block))
        result.extend(x * output_gain for x in processed[:count])
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--amp", type=int)
    cli.add_argument("--nr", type=int)
    cli.add_argument("--cab", type=int)
    cli.add_argument("--cab-backend", choices=("original", "portable"), default="original")
    cli.add_argument("--cab-params", help="comma-separated raw CAB knobs (mic,gain,bass,mid,treble,lowcut,hicut)")
    cli.add_argument("--model", type=spec)
    cli.add_argument("--list-amps", action="store_true")
    cli.add_argument("--list-cabs", action="store_true")
    cli.add_argument("--describe", type=spec)
    cli.add_argument("--params", help="comma-separated raw knobs for AMP or isolated model")
    cli.add_argument("--set", dest="initial_parameters", action="append", type=assignment,
                     help="initial named parameter NAME=VALUE (repeatable)")
    cli.add_argument("--automation", type=Path)
    cli.add_argument("--format", choices=("float32", "pcm24"), default="float32")
    cli.add_argument("--input-gain", type=float, default=1, help="explicit linear scalar")
    cli.add_argument("--output-gain", type=float, default=1, help="explicit linear scalar")
    cli.add_argument("--budget", type=int, default=250000)
    cli.add_argument("--tempo", type=int, default=500)
    args = cli.parse_args()
    try:
        store = Store()
        if args.describe:
            model = store.describe(*args.describe)
            print(json.dumps({**model, "presentation": presentation(model)},
                             ensure_ascii=False, indent=2))
            return 0
        if args.list_amps or args.list_cabs:
            groups = ({"AMP"} if args.list_amps else set()) | ({"CAB"} if args.list_cabs else set())
            for (group, number), model in store.models.items():
                if group in groups:
                    print(f"{group}:{number}  {model['display_name'] or model['symbol']}")
            return 0
        if args.input is None or args.output is None or args.input.resolve() == args.output.resolve():
            raise ValueError("distinct input and output paths are required")
        if args.model and (args.nr is not None or args.amp is not None or args.cab is not None):
            raise ValueError("use --model alone or --nr/--amp/--cab")
        selected = [args.model] if args.model else [(g, i) for g, i in
                    (("NR", args.nr), ("AMP", args.amp)) if i is not None]
        if not selected and args.cab is None:
            raise ValueError("select --amp, --nr, --cab or --model")
        if args.output.exists() and args.output.samefile(args.input):
            raise ValueError("input and output refer to the same file")
        input_bytes = args.input.read_bytes()
        samples, input_channels = decode(input_bytes)
        stages = [(group, Instance(store, group, number, budget=args.budget))
                  for group, number in selected]
        if args.cab is not None:
            model = store.describe("CAB", args.cab)
            if model["implementation"] != "source_cabinet":
                raise ValueError(f"CAB:{args.cab} has no source implementation")
            raw = [int(value) for value in args.cab_params.split(",")] if args.cab_params else None
            stages.append(("CAB", CabStage(model, backend=args.cab_backend, raw=raw)))
        parameter_stage = next((stage for _, stage in reversed(stages)
                                if isinstance(stage, Instance)), None)
        primary = parameter_stage or stages[-1][1]
        for _, stage in stages:
            stage.update(tempo=args.tempo)
        if args.params or args.initial_parameters:
            if parameter_stage is None:
                raise ValueError("--params/--set apply to NR/AMP, not to the CAB stage")
            parameter_stage.update(
                raw=[int(value) for value in args.params.split(",")] if args.params else None,
                friendly=dict(args.initial_parameters or []))
        config = {}
        for group, stage in stages:
            if isinstance(stage, Instance):
                config[group] = dict(id=stage.model["id"], params=stage.values,
                                     overlay_sha256=stage.overlay.descriptor["sha256"])
            else:
                config[group] = dict(id=stage.model["id"], params=stage.values,
                                     **stage.describe())
        automation = events(args.automation, {g for g, _ in stages},
                            (len(samples) + SAMPLES - 1) // SAMPLES)
        for _, stage in stages:
            stage.init()
        output = render(samples, Chain(stages, nr_sidechain=not args.model and len(stages) > 1),
                        automation, args.input_gain, args.output_gain)
        payload, clipping = encode(output, args.format)
        args.output.write_bytes(payload)
        peak = max((abs(value) for value in output), default=0.0)
        energy = sum(value * value for value in output)
        print(json.dumps(dict(input_channels=input_channels, output_channels=2,
                              frames=len(output) // 2, blocks=primary.block, format=args.format,
                              clipped_scalars=clipping, stages=config, automation=automation,
                              peak=peak, rms=math.sqrt(energy / len(output)) if output else 0.0,
                              duration_s=len(output) / 2 / 44100,
                              input_gain=args.input_gain, output_gain=args.output_gain, tempo=args.tempo,
                              input_sha256=hashlib.sha256(input_bytes).hexdigest(),
                              output_sha256=hashlib.sha256(payload).hexdigest(),
                              package_sha256=store.catalog["package_sha256"]), ensure_ascii=False))
        return 0
    except DSPFault as error:
        cli.exit(1, json.dumps(error.report) + "\n")
    except (ValueError, OSError, RuntimeError, TypeError, OverflowError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
