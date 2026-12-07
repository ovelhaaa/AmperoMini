#!/usr/bin/env python3
"""Aggregate M1.6 machine-readable results and check counter consistency.

Reads the reports produced by the validation/benchmark tools and writes
``reports/m16_summary.json``.  It never upgrades the milestone to hardware
verified: physical execution is a separate gate.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
REPORTS = LAB / "reports"


def read(name):
    path = REPORTS / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def main() -> int:
    differential = read("m16_differential.json")
    continuity = read("m16_continuity.json")
    benchmark = read("m16_benchmark.json")
    priority = read("m16_priority_full.json")
    fir = read("m16_cab_fir_bench.json")
    firmware = read("m16_firmware.json")
    assets_manifest = LAB / "targets" / "stm32h743" / "build" / "generated" / "assets" / "amp_assets_manifest.json"
    assets = (json.loads(assets_manifest.read_text(encoding="utf-8"))
              if assets_manifest.is_file() else None)
    map_path = LAB / "targets" / "stm32h743" / "build" / "firmware.map"
    firmware_built = map_path.is_file()

    inconsistencies = []
    differential_rows = differential["rows"] if differential else []
    continuity_rows = continuity["rows"] if continuity else []
    benchmark_rows = benchmark["rows"] if benchmark else []

    differential_pass = sum(1 for row in differential_rows if row.get("differential_pass"))
    continuity_pass = sum(1 for row in continuity_rows if row.get("continuity_pass"))
    step_models = sorted(row["id"] for row in differential_rows if row.get("step_mode"))
    if differential and len(differential_rows) != 55:
        inconsistencies.append(
            f"differential covers {len(differential_rows)} models, expected 55")
    if differential and differential_pass != 55:
        inconsistencies.append(
            f"differential passes {differential_pass}/55")
    if continuity and len(continuity_rows) != 55:
        inconsistencies.append(
            f"continuity covers {len(continuity_rows)} models, expected 55")
    if continuity and continuity_pass != 55:
        inconsistencies.append(f"continuity passes {continuity_pass}/55")
    if benchmark and len([row for row in benchmark_rows if "error" not in row]) != 55:
        inconsistencies.append("benchmark does not cover 55 models")

    continuity_metrics = []
    live_resets = 0
    reset_resets = 0
    silence_max = 0.0
    for row in continuity_rows:
        suite = row.get("continuity")
        if not suite:
            continue
        for sweep in suite["parameter_sweeps"]:
            continuity_metrics.append(sweep["live"])
            live_resets += sweep["live"]["state_resets"]
            reset_resets += sweep["reinit"]["state_resets"]
        continuity_metrics.append(suite["repeated"])
        live_resets += suite["repeated"]["state_resets"]
        reset_resets += suite["repeated_reset"]["state_resets"]
        silence_max = max(silence_max, suite["silence_max_abs"])

    if continuity_metrics and live_resets != 0:
        inconsistencies.append(f"live continuity shows {live_resets} state resets")

    benchmark_ok = [row for row in benchmark_rows if "error" not in row]
    jit_bench = [row for row in benchmark_ok if not row["step_mode"]]
    instruction_values = sorted(row["instructions_per_block_native"] for row in jit_bench)

    document = dict(
        schema="ampero-m16-summary/1",
        milestone="M1.6",
        status="SOFTWARE_QUALIFIED",
        hardware_status="HARDWARE_READY",
        hardware_verified=False,
        physical_execution=False,
        note=("Host/emulator evidence only. Physical STM32H743 execution is a "
              "separate acceptance gate."),
        differential=dict(
            models=len(differential_rows),
            pass_count=differential_pass,
            step_models=step_models,
            sequences=sorted({name for row in differential_rows
                              for name in (row.get("differential") or {})}),
            failures=[failure for failure in (differential or {}).get("failures", [])],
            model_switching=(differential or {}).get("model_switching"),
        ),
        continuity=dict(
            models=len(continuity_rows),
            pass_count=continuity_pass,
            live_state_resets=live_resets,
            reset_path_state_resets=reset_resets,
            silence_max_abs=silence_max,
            max_boundary_jump=max((m["max_boundary_jump"] for m in continuity_metrics),
                                  default=0.0),
            max_boundary_ratio=max((m["max_boundary_ratio"] for m in continuity_metrics),
                                   default=0.0),
            max_dc_step=max((m["max_dc_step"] for m in continuity_metrics), default=0.0),
            min_energy_ratio=min((m["min_energy_ratio"] for m in continuity_metrics),
                                 default=0.0),
            possible_clicks=sum(m["possible_clicks"] for m in continuity_metrics),
            failures=[failure for failure in (continuity or {}).get("failures", [])],
        ),
        benchmark=dict(
            models=len(benchmark_ok),
            step_models=sorted(row["id"] for row in benchmark_ok if row["step_mode"]),
            instructions_per_block=dict(
                min=instruction_values[0] if instruction_values else 0,
                median=statistics.median(instruction_values) if instruction_values else 0,
                max=instruction_values[-1] if instruction_values else 0,
            ),
            note="Unicorn guest instructions and host wall time; not Cortex-M7 cycles.",
        ),
        cabinet=dict(
            fir_benchmark=fir,
        ),
        firmware=dict(
            built=firmware_built,
            profile=(firmware or {}).get("profile", (assets or {}).get("profile")),
            asset_count=(firmware or {}).get("asset_count", (assets or {}).get("count")),
            asset_set_sha256=(firmware or {}).get("asset_set_sha256",
                                                 (assets or {}).get("set_sha256")),
            size=(firmware or {}).get("size"),
        ),
        priority_full_trace=(
            None if priority is None else dict(
                models=priority.get("models"),
                rows=[dict(id=row["id"],
                           full_trace_bit_exact=row.get("full_trace_bit_exact"),
                           long_bit_exact=row.get("long_bit_exact"),
                           classification=row.get("classification"))
                      for row in priority.get("rows", [])],
            )
        ),
        inconsistencies=inconsistencies,
    )
    output = REPORTS / "m16_summary.json"
    output.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(json.dumps(dict(status=document["status"],
                          hardware=document["hardware_status"],
                          differential=document["differential"]["pass_count"],
                          continuity=document["continuity"]["pass_count"],
                          inconsistencies=inconsistencies), ensure_ascii=False))
    return 0 if not inconsistencies else 1


if __name__ == "__main__":
    raise SystemExit(main())
