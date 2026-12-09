"""Export one original or relocated overlay payload as a local .bin file.

The exported bytes are written under a local, git-ignored directory together
with a JSON sidecar recording base, size, hashes, entry points and patches.
Nothing proprietary is added to the repository.
"""
import argparse
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB / "tools"))
sys.path.insert(0, str(LAB))

from runtime import Store  # noqa: E402
from runtime.relocation import (STRATEGIES, load_manifest, relocate,  # noqa: E402
                                sha256)


def manifest_for(store, group, model_id, path, analyze):
    if path is not None:
        return load_manifest(path)
    default = LAB / "reports" / "relocation" / "manifests" / f"{group}_{model_id}.json"
    if default.is_file():
        return load_manifest(default)
    if not analyze:
        raise ValueError(f"missing manifest {default}; rerun with --analyze")
    from analyze_relocation import classify, dynamic_probe

    return classify(store, group, model_id,
                    dynamic=dynamic_probe(store, group, model_id))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--group", default="AMP")
    cli.add_argument("--id", type=int, required=True)
    cli.add_argument("--variant", choices=("original", "itcm", "axi", "all"), default="all")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--analyze", action="store_true")
    cli.add_argument("--out", type=Path, default=LAB / "build" / "exports")
    args = cli.parse_args()

    try:
        store = Store(args.root)
        overlay = store.overlay(args.group, args.id)
        # Store.describe() normalises the group; use the canonical value for
        # manifest lookup, analysis, filenames and the sidecar identity.
        group = overlay.model["group"]
        block = bytes(overlay.code)
        descriptor = overlay.descriptor
        if sha256(block) != descriptor["sha256"]:
            raise ValueError("overlay hash differs from the catalog")
        variants = ("original", "itcm", "axi") if args.variant == "all" else (args.variant,)
        manifest = None
        if any(name != "original" for name in variants):
            manifest = manifest_for(store, group, args.id, args.manifest, args.analyze)
        args.out.mkdir(parents=True, exist_ok=True)
        exports = []
        for name in variants:
            if name == "original":
                data, base, report = block, descriptor["base"], None
                suffix = "original"
            else:
                strategy = STRATEGIES[name]
                data, report = relocate(block, manifest, strategy["base"],
                                        capacity=strategy["capacity"])
                base, suffix = strategy["base"], name
            # Entry points are position dependent.  Record the relocated value
            # for every variant, not only the original descriptor addresses.
            delta = base - descriptor["base"]
            entry_init = descriptor["init"] + delta
            entry_process = descriptor["process"] + delta
            path = args.out / f"{group}_{args.id}_{suffix}.bin"
            path.write_bytes(data)
            exports.append(dict(
                variant=suffix, path=_relative(path), base=base, size=len(data),
                sha256=sha256(data), init=entry_init, process=entry_process,
                patches=report["patch_count"] if report else 0,
                patches_report=(report["patches"] if report else []),
            ))
        document = dict(schema="ampero-overlay-export/1", group=group, id=args.id,
                        name=overlay.model.get("display_name") or overlay.model.get("symbol"),
                        package_sha256=store.catalog["package_sha256"],
                        original_sha256=descriptor["sha256"],
                        original_base=descriptor["base"], original_size=descriptor["size"],
                        init=descriptor["init"], process=descriptor["process"],
                        init_note="top-level init/process are original-image addresses; "
                                  "use each export's init/process values",
                        exports=exports,
                        note="local export; proprietary payload, do not commit or redistribute")
        sidecar = args.out / f"{group}_{args.id}_export.json"
        sidecar.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
        print(json.dumps({key: document[key] for key in
                          ("group", "id", "name", "original_sha256", "exports")},
                         ensure_ascii=False))
        print(f"sidecar: {_relative(sidecar)}")
        return 0
    except (OSError, ValueError, KeyError) as error:
        cli.exit(1, f"{error}\n")


def _relative(path):
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
