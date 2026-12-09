#!/usr/bin/env python3
"""Render representative WAV files for manual listening of parameter changes.

The files are generated test signals, not sampled or copyrighted audio.  They
are written below dsp-lab/build/continuity/ (git-ignored).  Numerical tests are
the acceptance evidence; these files are for human review only.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB))
sys.path.insert(0, str(LAB / "tools"))

from runtime import Store  # noqa: E402
from runtime import wav  # noqa: E402
from runtime.continuity import run_live  # noqa: E402
from runtime.differential import guitar_block, sine_block, silence_block  # noqa: E402
from runtime.instance import Instance  # noqa: E402
from runtime.relocation import RelocatedOverlay, load_manifest  # noqa: E402

PRIORITY = (0, 2, 25, 36, 47, 52)


def parameter_values(parameter):
    maximum = parameter["max"]
    if isinstance(maximum, dict):
        maximum = maximum["sync_off_on"][0]
    default = parameter["default"]
    maximum = int(maximum)
    if maximum == 0:
        return []
    if maximum == 1:
        return [1 - default]
    span = maximum - default
    return [default, default + span // 4, default + span // 2,
            default + (3 * span) // 4, maximum,
            default + (3 * span) // 4, default + span // 2,
            default + span // 4, default]


def build_case(model):
    parameter = model["parameters"][0]
    values = parameter_values(parameter)
    blocks = []
    events = {}
    for index in range(4):
        blocks.append(silence_block())
    for index in range(4):
        blocks.append(guitar_block(index))
    for value in values:
        for repeat in range(2):
            block_index = len(blocks)
            blocks.append(guitar_block(block_index))
            if repeat == 0:
                events[block_index] = {"friendly": {parameter["name"]: value}}
    for index in range(4):
        blocks.append(sine_block(index + 40, 0.2, 220.0))
    return blocks, events, parameter["name"], values


def render(values):
    body, clipped = wav.encode(values, format="pcm24")
    return body, clipped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", default="priority")
    parser.add_argument("--out", type=Path, default=LAB / "build" / "continuity")
    parser.add_argument("--json", type=Path,
                        default=LAB / "reports" / "m16_continuity_render.json")
    args = parser.parse_args(argv)

    store = Store(ROOT)
    ids = (list(PRIORITY) if args.models == "priority" else
           list(range(55)) if args.models == "all" else
           [int(value) for value in args.models.split(",")])
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for model_id in ids:
        model = store.describe("AMP", model_id)
        manifest = load_manifest(
            LAB / "reports" / "relocation" / "manifests" / f"AMP_{model_id}.json")
        relocated = RelocatedOverlay.build(store, "AMP", model_id, manifest, "itcm")
        blocks, events, parameter, values = build_case(model)
        live = run_live(Instance.from_overlay(relocated, sdram=False),
                        blocks, events)
        reset = run_live(Instance.from_overlay(relocated, sdram=False),
                         blocks, events, reset_at=set(events))
        for label, run in (("live", live), ("reset", reset)):
            metrics = run[0]
            if metrics.failure or metrics.blocks != metrics.expected_blocks:
                print(f"AMP:{model_id} {label} run incomplete: "
                      f"{metrics.blocks}/{metrics.expected_blocks} blocks "
                      f"{metrics.failure}", file=sys.stderr)
                return 1
        stem = f"amp{model_id}_gain_sweep"
        def flatten(blocks):
            result = []
            for block in blocks:
                result.extend(struct.unpack(f"<{len(block) // 4}f", block))
            return result
        input_values = flatten(blocks)
        output_values = flatten(live[1])
        reset_values = flatten(reset[1])
        input_body, input_clipped = render(input_values)
        output_body, output_clipped = render(output_values)
        reset_body, reset_clipped = render(reset_values)
        (args.out / "input_guitar_gain_sweep.wav").write_bytes(input_body)
        (args.out / f"{stem}_live.wav").write_bytes(output_body)
        (args.out / f"{stem}_reset.wav").write_bytes(reset_body)
        rows.append(dict(
            id=model_id, name=model["display_name"], parameter=parameter,
            values=values,
            input=dict(peak=max(abs(value) for value in input_values),
                       rms=math.sqrt(sum(value * value for value in input_values) /
                                     len(input_values)),
                       clipped=input_clipped),
            live=dict(peak=max(abs(value) for value in output_values),
                      rms=math.sqrt(sum(value * value for value in output_values) /
                                    len(output_values)),
                      clipped=output_clipped,
                      file=_relative(args.out / f"{stem}_live.wav")),
            reset=dict(peak=max(abs(value) for value in reset_values),
                       rms=math.sqrt(sum(value * value for value in reset_values) /
                                     len(reset_values)),
                       clipped=reset_clipped,
                       file=_relative(args.out / f"{stem}_reset.wav")),
            note=("generated guitar-like signal and gain sweep; the _reset file "
                  "reproduces the old parameter+full-reset behaviour"),
        ))
    document = dict(schema="ampero-m16-continuity-render/1",
                    physical_execution=False,
                    input_file=_relative(args.out / "input_guitar_gain_sweep.wav"),
                    rows=rows)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(models=len(rows), out=str(args.out),
                          json=str(args.json)), ensure_ascii=False))
    return 0


def _relative(path):
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
