"""Validate relocated AMP overlays against the original Unicorn execution.

For every model the tool builds an audited manifest, relocates the payload to
the selected H743 bases, and compares reference and candidate runs block by
block (outputs, DTCM state, failures).  The original base stays unmapped for
the candidate and the AMP SDRAM window stays unmapped during the independence
tests.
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
from runtime.differential import (Sequence, noise_block, sine_block,  # noqa: E402
                                  standard_sequence, transition_sequence, validate)
from runtime.relocation import STRATEGIES  # noqa: E402

PRIORITY = (0, 2, 25, 36, 47, 52)


def long_sequence(blocks=512):
    sequence = Sequence("long")
    for index in range(blocks):
        if index % 97 == 0:
            sequence.add(sine_block(index, 0.004, 110.0))
        elif index % 97 == 33:
            sequence.add(sine_block(index, 0.97, 431.0))
        else:
            sequence.add(noise_block(index, seed=index * 7 + 1))
    return sequence


def usage(stats):
    spans = stats.get("data_spans") or {}
    state = spans.get("DTCM:r"), spans.get("DTCM:w")
    bounds = [value for value in state if value]
    used = None
    if bounds:
        used = min(item[0] for item in bounds), max(item[1] for item in bounds)
    return dict(dtcm_observed_bytes=(used[1] - used[0]) if used else None,
                dtcm_observed_range=[hex(used[0]), hex(used[1])] if used else None,
                stack_bytes=stats.get("stack_bytes"), mapped_bytes=stats.get("mapped_bytes"))


def classify_model(manifest, results, step_result=None):
    if manifest["unresolved_critical"]:
        return "UNRESOLVED_REFERENCE"
    if not results:
        return "STATIC_ANALYSIS_ONLY"
    bit = [row for row in results.values() if row.get("bit_exact")]
    if len(bit) == len(results):
        return "RELOCATION_VALIDATED"
    if bit:
        return "RELOCATION_PARTIAL"
    if step_result and step_result.get("bit_exact"):
        return "RELOCATION_VALIDATED"
    if all(row.get("fault_equivalent") for row in results.values()):
        return "EMULATOR_LIMITATION"
    if any(row.get("reference_failure") for row in results.values()):
        return "FAILED"
    if all(row.get("output_bit_exact") for row in results.values()):
        return "RELOCATION_PARTIAL"
    return "FAILED"


def sdram_class(model, with_sdram, without_sdram, step_bit_exact=None):
    if without_sdram and without_sdram.get("bit_exact"):
        return "no_sdram_in_scenarios"
    if step_bit_exact:
        # The only failure is the Unicorn translation limitation, which also
        # occurs with SDRAM mapped; stepping executes without SDRAM.
        return "no_sdram_in_scenarios"
    if without_sdram and with_sdram and with_sdram.get("bit_exact") and not without_sdram.get("bit_exact"):
        return "sdram_dependent"
    if without_sdram and with_sdram and without_sdram.get("fault_equivalent"):
        return "fails_independently_of_sdram"
    if without_sdram and without_sdram.get("reference_failure"):
        return "not_determined"
    return "not_determined"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--models", default="priority", help="priority, all or comma-separated")
    cli.add_argument("--strategies", default="itcm,axi")
    cli.add_argument("--blocks", type=int, default=24)
    cli.add_argument("--long", type=int, default=0, help="extra sustained blocks for priority models")
    cli.add_argument("--extended", action="store_true", help="long runs and full-trace parity")
    cli.add_argument("--json", type=Path)
    cli.add_argument("--manifests", type=Path, default=LAB / "reports" / "relocation" / "manifests")
    args = cli.parse_args()
    models = (list(range(55)) if args.models == "all" else list(PRIORITY) if args.models == "priority"
              else [int(value) for value in args.models.split(",")])
    strategies = [value.strip() for value in args.strategies.split(",") if value.strip()]
    for strategy in strategies:
        if strategy not in STRATEGIES:
            cli.error(f"unknown strategy {strategy}")
    args.manifests.mkdir(parents=True, exist_ok=True)
    store = Store(args.root)
    rows, details = [], {}
    for number in models:
        print(f"AMP:{number}", flush=True)
        dynamic = dynamic_probe(store, "AMP", number)
        manifest = classify(store, "AMP", number, dynamic=dynamic)
        (args.manifests / f"AMP_{number}.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        results = {}
        for strategy in strategies:
            results[strategy] = validate(store, "AMP", number, manifest, strategy,
                                         sequence=standard_sequence(args.blocks), sdram=False)
        transitions = validate(store, "AMP", number, manifest, strategies[0],
                               sequence=transition_sequence(store.describe("AMP", number)),
                               sdram=False)
        with_sdram = validate(store, "AMP", number, manifest, strategies[0], sdram=True)
        step_result = None
        if (all(item.get("fault_equivalent") for item in results.values())
                and not any(item.get("bit_exact") for item in results.values())):
            # Unicorn's translator rejects one valid AMP:24 branch.  Single
            # instruction stepping avoids that boundary and still compares the
            # original and relocated code on the same architectural state.
            step_result = validate(store, "AMP", number, manifest, strategies[0],
                                   sequence=standard_sequence(args.blocks), sdram=False, step=True)
            if not transitions.get("bit_exact"):
                transitions = validate(store, "AMP", number, manifest, strategies[0],
                                       sequence=transition_sequence(store.describe("AMP", number)),
                                       sdram=False, step=True)
        long_result = None
        if args.long and number in PRIORITY:
            long_result = validate(store, "AMP", number, manifest, strategies[0],
                                   sequence=long_sequence(args.long), sdram=False)
        full_trace = None
        if args.extended and number in PRIORITY:
            full_trace = validate(store, "AMP", number, manifest, strategies[0],
                                  sequence=standard_sequence(6), trace="full", sdram=False)
        candidate_stats = results[strategies[0]].get("candidate_stats") or {}
        row = dict(
            id=number, name=manifest["name"], display_name=manifest["display_name"],
            size=manifest["origin"]["size"], sha256=manifest["origin"]["sha256"],
            absolute_references=sum(1 for item in manifest["references"]
                                    if item["action"] == "relocate"),
            patches=results[strategies[0]]["patches"],
            preserved=sum(1 for item in manifest["references"] if item["action"] == "preserve"),
            unresolved=len(manifest["unresolved_critical"]),
            original_ok=not results[strategies[0]].get("reference_failure"),
            relocated_itcm=results.get("itcm", {}).get("bit_exact"),
            relocated_axi=results.get("axi", {}).get("bit_exact"),
            bit_exact=bool(results.get("itcm", {}).get("bit_exact") and
                           results.get("axi", {}).get("bit_exact")),
            fault_equivalent=all(item.get("fault_equivalent") for item in results.values()),
            transitions=transitions.get("bit_exact"),
            sdram=sdram_class(number, with_sdram, results[strategies[0]],
                              step_result.get("bit_exact") if step_result else None),
            sdram_with_mapped=with_sdram.get("bit_exact"),
            sdram_without_mapped=results[strategies[0]].get("bit_exact"),
            long_blocks=long_result.get("blocks_compared") if long_result else None,
            long_bit_exact=long_result.get("bit_exact") if long_result else None,
            full_trace_bit_exact=full_trace.get("bit_exact") if full_trace else None,
            step_bit_exact=step_result.get("bit_exact") if step_result else None,
            step_blocks=step_result.get("blocks_compared") if step_result else None,
            **usage(candidate_stats),
            classification=classify_model(manifest, results, step_result),
        )
        rows.append(row)
        details[str(number)] = dict(manifest=dict(
            instructions=manifest["instructions"], functions=manifest["functions"],
            code_ranges=len(manifest["code_ranges"]), literal_pools=len(manifest["literal_pools"]),
            scatter_tables=len(manifest["scatter_tables"])),
            results=results, transitions=transitions, with_sdram=with_sdram,
            long=long_result, full_trace=full_trace, step=step_result)
    document = dict(schema="ampero-relocation-validation/1",
                    package_sha256=store.catalog["package_sha256"],
                    strategies=strategies, models=models, rows=rows, details=details)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    summary = dict(models=len(rows),
                   validated=sum(row["classification"] == "RELOCATION_VALIDATED" for row in rows),
                   partial=sum(row["classification"] == "RELOCATION_PARTIAL" for row in rows),
                   emulator=sum(row["classification"] == "EMULATOR_LIMITATION" for row in rows),
                   unresolved=sum(row["classification"] == "UNRESOLVED_REFERENCE" for row in rows),
                   failed=sum(row["classification"] == "FAILED" for row in rows),
                   patches=sum(row["patches"] for row in rows),
                   no_sdram=sum(row["sdram"] == "no_sdram_in_scenarios" for row in rows))
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
