"""Relocate one original overlay to an STM32H743 execution base.

The original payload is read from the checkout, its hash is checked against the
analysis manifest, and only the references recorded in that manifest are
rewritten.  The relocated payload is written below a local, git-ignored build
directory; the patch report is deterministic and auditable.
"""
import argparse
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB / "tools"))
sys.path.insert(0, str(LAB))

from runtime.relocation import (STRATEGIES, load_manifest, relocate,  # noqa: E402
                                sha256, validate_manifest)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--group", default="AMP")
    cli.add_argument("--id", type=int, required=True)
    cli.add_argument("--strategy", choices=tuple(STRATEGIES), default="itcm")
    cli.add_argument("--manifest", type=Path, help="analysis manifest accepted as audit input")
    cli.add_argument("--manifest-out", type=Path,
                     help="where --analyze writes the generated manifest")
    cli.add_argument("--out", type=Path, default=LAB / "build" / "overlays")
    cli.add_argument("--reports", type=Path, default=LAB / "build" / "reports")
    cli.add_argument("--analyze", action="store_true",
                     help="run the dynamic analyzer when no manifest is given")
    args = cli.parse_args()

    from runtime import Store

    try:
        store = Store(args.root)
        overlay = store.overlay(args.group, args.id)
        block = bytes(overlay.code)
        if args.manifest is None:
            if not args.analyze:
                raise ValueError("--manifest is required unless --analyze is used")
            from analyze_relocation import classify, dynamic_probe

            dynamic = dynamic_probe(store, args.group, args.id)
            manifest = classify(store, args.group, args.id, dynamic=dynamic)
            manifest_path = args.manifest_out or (
                LAB / "reports" / "relocation" / "manifests" / f"{args.group}_{args.id}.json")
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                     encoding="utf-8")
        else:
            manifest = load_manifest(args.manifest)
            validate_manifest(manifest, block, args.group, args.id)
        strategy = STRATEGIES[args.strategy]
        relocated, report = relocate(block, manifest, strategy["base"],
                                     capacity=strategy["capacity"])
        args.out.mkdir(parents=True, exist_ok=True)
        args.reports.mkdir(parents=True, exist_ok=True)
        stem = f"{args.group}_{args.id}_{args.strategy}"
        payload = args.out / f"{stem}.bin"
        payload.write_bytes(relocated)
        report.update(strategy=dict(name=args.strategy, base=strategy["base"],
                                    capacity=strategy["capacity"], region=strategy["region"]),
                      group=args.group, id=args.id,
                      manifest=int(manifest.get("instructions", 0)))
        (args.reports / f"{stem}.patches.json").write_text(
            json.dumps(report, indent=2) + "\n")
        print(json.dumps(dict(payload=str(payload), sha256=sha256(relocated),
                              patches=report["patch_count"], strategy=args.strategy,
                              base=strategy["base"], size=len(relocated)),
                         ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
