"""Build the CAB host harness: four algorithm variants plus portable CAB.

Outputs (all under dsp-lab/cab/build/, never redistributed):

    cab_p00.dll / cab_bounds_p00.exe   both patches off (original behaviour)
    cab_p10.dll / cab_bounds_p10.exe   CAB_PATCH_COMPLEX_COUNT only
    cab_p01.dll / cab_bounds_p01.exe   CAB_PATCH_DISABLE_BOUNDS only
    cab_p11.dll / cab_bounds_p11.exe   both patches on
    portable_cab.dll

The algorithm copy is compiled with -O0 so the self-assignment in the unfixed
disabled branch is not optimised away (gcc preserves it only at -O0); the
reference FFT/filter/harness code is compiled with -O2.  No floating-point
contraction or fast-math is enabled, so results are IEEE single precision.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Dict, List, Tuple

import cab_generate

ROOT = Path(__file__).resolve().parents[2]
CAB = ROOT / "dsp-lab/cab"
BUILD = CAB / "build"
WINDOWS = sys.platform == "win32"
EXPORT_FLAGS = ["-Wl,--export-all-symbols"] if WINDOWS else []

VARIANTS = {
    "p00": (0, 0),
    "p10": (1, 0),
    "p01": (0, 1),
    "p11": (1, 1),
}

SOURCES = [
    CAB / "cabinet_ir_host.c",
    CAB / "host_support.c",
    CAB / "cmsis_reference.c",
    CAB / "cab_harness.c",
    CAB / "cab_bounds_probe.c",
    CAB / "portable_cab.c",
    CAB / "cab_host.h",
    CAB / "cab_guards.h",
    CAB / "portable_cab.h",
]

COMMON = [
    "-std=c11",
    "-ffp-contract=off",
    "-fno-fast-math",
    "-Wall",
    "-Wextra",
    "-Wno-unused-parameter",
    "-Wno-missing-braces",
]
if not WINDOWS:
    # The variants are linked into a shared object on Linux as well; without
    # -fPIC the x86-64 linker rejects R_X86_64_PC32 relocations.
    COMMON.append("-fPIC")

INCLUDES = ["-I", str(CAB)]


class BuildError(RuntimeError):
    pass


def gcc() -> str | None:
    return shutil.which("gcc")


def _run(command: List[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError(
            "command failed (exit %d): %s\n%s\n%s"
            % (result.returncode, " ".join(command), result.stdout, result.stderr)
        )
    return result


def _stamp() -> str:
    digest = hashlib.sha256()
    for source in SOURCES:
        digest.update(source.name.encode())
        digest.update(source.read_bytes())
    digest.update(repr(COMMON).encode())
    digest.update(repr(sorted(VARIANTS.items())).encode())
    for tool in ("gcc",):
        path = shutil.which(tool)
        digest.update((path or "missing").encode())
    return digest.hexdigest()


def _objects(variant: str, complex_patch: int, disable_patch: int) -> Tuple[List[str], List[str]]:
    directory = BUILD / variant
    directory.mkdir(parents=True, exist_ok=True)
    defines = [
        f"-DCAB_PATCH_COMPLEX_COUNT={complex_patch}",
        f"-DCAB_PATCH_DISABLE_BOUNDS={disable_patch}",
        "-DCAB_BUILD_API",
    ]
    algorithm = directory / "cabinet_ir_host.o"
    _run([gcc(), *COMMON, *defines, *INCLUDES, "-O0", "-c", str(CAB / "cabinet_ir_host.c"),
          "-o", str(algorithm)])
    common_objects = []
    for name in ("host_support.c", "cmsis_reference.c", "cab_harness.c"):
        obj = directory / (Path(name).stem + ".o")
        _run([gcc(), *COMMON, *defines, *INCLUDES, "-O2", "-c", str(CAB / name), "-o", str(obj)])
        common_objects.append(obj)
    probe = directory / "cab_bounds_probe.o"
    _run([gcc(), *COMMON, *defines, *INCLUDES, "-O2", "-c", str(CAB / "cab_bounds_probe.c"),
          "-o", str(probe)])
    objects = [algorithm, *common_objects]
    return objects, [*objects, probe]


def ensure_built(force: bool = False) -> Dict[str, object]:
    compiler = gcc()
    if compiler is None:
        raise BuildError("gcc is not available")
    # Regenerate the copy from the vendor source first; this makes a missing or
    # stale dsp-lab/cab/cabinet_ir_host.c a build-time concern only.
    cab_generate.generate(write=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    stamp_path = BUILD / "stamp.txt"
    expected = _stamp()
    outputs: List[Path] = []
    for variant in VARIANTS:
        outputs.append(BUILD / f"cab_{variant}.dll")
        outputs.append(BUILD / f"cab_bounds_{variant}.exe")
    outputs.append(BUILD / "portable_cab.dll")
    stale = force or not stamp_path.exists() or stamp_path.read_text().strip() != expected
    stale = stale or any(not path.exists() for path in outputs)
    if stale:
        for variant, (complex_patch, disable_patch) in VARIANTS.items():
            objects, probe_objects = _objects(variant, complex_patch, disable_patch)
            dll = BUILD / f"cab_{variant}.dll"
            _run([compiler, "-shared", "-o", str(dll), *map(str, objects),
                  *EXPORT_FLAGS, "-static-libgcc", "-lm"])
            exe = BUILD / f"cab_bounds_{variant}.exe"
            _run([compiler, "-o", str(exe), *map(str, probe_objects),
                  "-static-libgcc", "-lm"])
        portable = BUILD / "portable_cab.dll"
        _run([compiler, *COMMON, "-DPORTABLE_CAB_BUILD", *INCLUDES, "-O2", "-shared",
              "-o", str(portable), str(CAB / "portable_cab.c"),
              *EXPORT_FLAGS, "-static-libgcc", "-lm"])
        stamp_path.write_text(expected, encoding="ascii")
    version = subprocess.run([compiler, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    return {
        "gcc": version,
        "build_dir": str(BUILD),
        "variants": {
            variant: {
                "complex_count_patch": complex_patch,
                "disable_bounds_patch": disable_patch,
                "dll": str(BUILD / f"cab_{variant}.dll"),
                "bounds_probe": str(BUILD / f"cab_bounds_{variant}.exe"),
            }
            for variant, (complex_patch, disable_patch) in VARIANTS.items()
        },
        "portable_dll": str(BUILD / "portable_cab.dll"),
        "rebuilt": stale,
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    info = ensure_built(force=args.force)
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
