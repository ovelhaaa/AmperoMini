"""Test whether each conventional AMP overlay needs the original SDRAM window.

The candidate always runs from a relocated payload with the AMP SDRAM window
deliberately unmapped.  A model is only re-run with the window enabled when it
fails, so a dependency cannot be hidden by mapping memory pre-emptively.
"""
import argparse
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB / "tools"))
sys.path.insert(0, str(LAB))

from analyze_relocation import classify, dynamic_probe  # noqa: E402
from runtime import Store  # noqa: E402
from runtime.differential import (Sequence, execute, multitone_block,  # noqa: E402
                                  noise_block, sine_block)
from runtime.memory_map import SDRAM  # noqa: E402
from runtime.relocation import RelocatedOverlay  # noqa: E402


def amplitude_sequence():
    sequence = Sequence("amplitudes")
    for amplitude in (0.0, 0.004, 0.05, 0.35, 0.7, 0.97):
        sequence.add(sine_block(len(sequence.blocks), amplitude, 431.0))
    return sequence


def parameter_sequence(model):
    sequence = Sequence("parameters")
    definitions = model["parameters"]
    for index, parameter in enumerate(definitions):
        maximum = parameter["max"]
        if isinstance(maximum, dict):
            maximum = maximum["sync_off_on"][0]
        for value in (0, maximum):
            raw = [item["default"] for item in definitions]
            raw[index] = value
            sequence.add(multitone_block(len(sequence.blocks)),
                         {"update": {"raw": raw}})
    sequence.add(noise_block(len(sequence.blocks)))
    return sequence


def continuous_sequence(blocks=32):
    sequence = Sequence("continuous")
    for index in range(blocks):
        sequence.add(noise_block(index, seed=index * 13 + 5))
    return sequence


def attempts_sdram(failure):
    if not failure:
        return False
    values = [failure.get("address")]
    for register in (failure.get("registers") or {}).values():
        values.append(register)
    low = SDRAM["AMP"]
    return any(isinstance(value, int) and low <= value < low + 0x40000 for value in values)


def run_model(store, number, manifest, strategy="itcm"):
    relocated = RelocatedOverlay.build(store, "AMP", number, manifest, strategy)
    model = store.describe("AMP", number)
    scenarios = {
        "amplitudes": amplitude_sequence(),
        "parameters": parameter_sequence(model),
        "continuous": continuous_sequence(),
    }
    row = dict(id=number, name=manifest["name"], display_name=manifest["display_name"],
               scenarios={}, classification=None)
    failed = []
    for name, sequence in scenarios.items():
        without = execute(_instance(relocated, sdram=False), sequence, f"{name}-no-sdram")
        record = dict(blocks=len(without.outputs), failure=without.failure,
                      sdram_attempt=attempts_sdram(without.failure))
        if without.failure and without.failure.get("reason") == "instruction_budget":
            retry = execute(_instance(relocated, sdram=False, budget=1000000),
                            sequence, f"{name}-no-sdram-budget")
            record["budget_retry"] = dict(blocks=len(retry.outputs), failure=retry.failure)
            if not retry.failure:
                without = retry
                record["failure"] = None
        row["scenarios"][name] = record
        if without.failure:
            failed.append((name, sequence, without))
    if not failed:
        row["classification"] = "executed_without_sdram"
        return row
    dependencies = []
    for name, sequence, without in failed:
        with_sdram = execute(_instance(relocated, sdram=True), sequence, f"{name}-sdram")
        row["scenarios"][name]["with_sdram"] = dict(
            blocks=len(with_sdram.outputs), failure=with_sdram.failure)
        if with_sdram.failure:
            step = execute(_instance(relocated, sdram=False, step=True),
                           sequence, f"{name}-no-sdram-step")
            row["scenarios"][name]["step"] = dict(
                blocks=len(step.outputs), failure=step.failure)
            if not step.failure:
                row["scenarios"][name]["emulator_workaround"] = "single-instruction stepping"
                dependencies.append("emulator_workaround")
            else:
                dependencies.append("fails_independently")
        elif attempts_sdram(without.failure):
            dependencies.append("dependent")
        else:
            dependencies.append("conditional")
    if "dependent" in dependencies:
        row["classification"] = "sdram_dependent"
    elif "conditional" in dependencies:
        row["classification"] = "conditional_dependency"
    elif "fails_independently" in dependencies:
        row["classification"] = "fails_independently_of_sdram"
    elif "emulator_workaround" in dependencies:
        row["classification"] = "executed_without_sdram"
        row["emulator_workaround"] = True
    else:
        row["classification"] = "not_determined"
    return row


def _instance(overlay, sdram, step=False, budget=250000):
    from runtime.instance import Instance

    return Instance.from_overlay(overlay, sdram=sdram, step=step, budget=budget)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--models", default="all")
    cli.add_argument("--json", type=Path, default=LAB / "reports" / "m015_sdram.json")
    cli.add_argument("--manifests", type=Path, default=LAB / "reports" / "relocation" / "manifests")
    args = cli.parse_args()
    models = (list(range(55)) if args.models == "all"
              else [int(value) for value in args.models.split(",")])
    store = Store(args.root)
    args.manifests.mkdir(parents=True, exist_ok=True)
    rows = []
    for number in models:
        manifest_path = args.manifests / f"AMP_{number}.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text())
        else:
            manifest = classify(store, "AMP", number,
                                dynamic=dynamic_probe(store, "AMP", number))
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        rows.append(run_model(store, number, manifest))
        print(f"AMP:{number} {rows[-1]['classification']}", flush=True)
    document = dict(schema="ampero-sdram-dependency/1",
                    package_sha256=store.catalog["package_sha256"],
                    amp_sdram_window=hex(SDRAM["AMP"]),
                    amp_sdram_capacity=256 * 1024, rows=rows)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    summary = {}
    for row in rows:
        summary[row["classification"]] = summary.get(row["classification"], 0) + 1
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
