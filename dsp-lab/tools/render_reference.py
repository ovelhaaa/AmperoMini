"""Render the M1.5 reference chains and record hashes, gain and peaks.

Runs the offline renderer in separate processes so each configuration is
reproducible exactly as on the command line.  Nothing is normalised; the
recorded peak/RMS come from the renderer itself.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
TOOL = LAB / "tools" / "render.py"

CHAINS = (
    ("amp_isolated", ["--amp", "0"]),
    ("cab_isolated", ["--cab", "0"]),
    ("cab_portable", ["--cab", "0", "--cab-backend", "portable"]),
    ("amp_cab", ["--amp", "0", "--cab", "0"]),
    ("nr_amp_cab", ["--nr", "0", "--amp", "0", "--cab", "0"]),
)


def _relative(path):
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def run(input_path, output_path, options):
    command = [sys.executable, "-B", str(TOOL), "--input", str(input_path),
               "--output", str(output_path), *options]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(command)} failed:\n{result.stderr}")
    return json.loads(result.stdout)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, default=LAB / "build" / "renders")
    cli.add_argument("--json", type=Path, default=LAB / "reports" / "m015_render.json")
    args = cli.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, options in CHAINS:
        first = run(args.input, args.output_dir / f"{name}.wav", options)
        second = run(args.input, args.output_dir / f"{name}.repeat.wav", options)
        rows.append(dict(name=name, options=options, **{
            key: first[key] for key in ("frames", "blocks", "format", "peak", "rms",
                                        "duration_s", "clipped_scalars", "stages",
                                        "input_gain", "output_gain",
                                        "input_sha256", "output_sha256", "package_sha256")},
            repeat_bit_exact=first["output_sha256"] == second["output_sha256"],
            output=_relative(args.output_dir / f"{name}.wav")))
    document = dict(schema="ampero-render-reference/1", input=_relative(args.input),
                    chains=rows)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps([{key: row[key] for key in ("name", "peak", "rms", "output_sha256",
                                                "repeat_bit_exact")} for row in rows]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
