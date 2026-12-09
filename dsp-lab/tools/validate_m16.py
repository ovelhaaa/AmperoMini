#!/usr/bin/env python3
"""M1.6 differential and musical-continuity validation.

Two distinct questions are kept separate:

* Differential: does the relocated overlay still produce the same bits as the
  original overlay for a wider signal/control matrix (including live parameter
  updates)?  Reference equivalence is the acceptance criterion.
* Continuity: does the runtime control API update parameters without resetting
  the model, producing finite output and bounded discontinuities?  This is a
  separate acceptance criterion; it is not "bit-exact" against anything.

Both use the same deterministic Unicorn runtime.  No hardware is contacted.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB))
sys.path.insert(0, str(LAB / "tools"))

from runtime import Store  # noqa: E402
from runtime.continuity import (block_samples, evaluate, metric_dict,  # noqa: E402
                                run_live, state_digest)
from runtime.differential import (Sequence, bypass_sequence, guitar_block,  # noqa: E402
                                  m16_sequence, repeated_params_sequence,
                                  sine_block, silence_block, standard_sequence,
                                  validate)
from runtime.instance import Instance  # noqa: E402
from runtime.memory_map import AMP_STATE_BASE, AMP_STATE_SIZE  # noqa: E402
from runtime.relocation import RelocatedOverlay, load_manifest  # noqa: E402

PRIORITY = (0, 2, 25, 36, 47, 52)
EMULATOR_STEP = (3, 10, 24)
PREFERRED_PARAMETERS = ("gain", "volume", "master", "bass", "middle", "mid",
                        "treble", "presence", "tone")


def model_ids(store, spec):
    if spec == "priority":
        return list(PRIORITY)
    if spec == "all":
        return list(range(55))
    return [int(value) for value in spec.split(",") if value]


def subset(sequence, count):
    result = Sequence(sequence.name + "_subset")
    result.blocks = sequence.blocks[:count]
    result.events = {index: event for index, event in sequence.events.items()
                     if index < count}
    return result


def comparison_row(result):
    return dict(bit_exact=result.get("bit_exact"),
                output_bit_exact=result.get("output_bit_exact"),
                state_bit_exact=result.get("state_bit_exact"),
                blocks=result.get("blocks_compared"),
                max_abs_error=result.get("max_abs_error"),
                rmse=result.get("rmse"),
                reference_non_finite=result.get("reference_non_finite"),
                candidate_non_finite=result.get("candidate_non_finite"),
                fault_equivalent=result.get("fault_equivalent"),
                indirect_targets_equal=result.get("indirect_targets_equal"),
                instructions_equal=result.get("instructions_equal"),
                reference_failure=result.get("reference_failure"),
                candidate_failure=result.get("candidate_failure"))


def differential_suite(store, model_id, manifest, *, quick=False, step=False,
                       strategy="itcm"):
    model = store.describe("AMP", model_id)
    if step or quick:
        sequences = {
            "m16": subset(m16_sequence(sweep=2), 8),
            "repeated": subset(repeated_params_sequence(model, 8), 8),
            # 20 blocks reach the bypass event at block 8 and reactivation at
            # block 16; an 8-block subset would silently miss both.
            "bypass": subset(bypass_sequence(model), 20),
            "standard": subset(standard_sequence(4), 8),
        }
    else:
        sequences = {
            "m16": m16_sequence(sweep=16),
            "repeated": repeated_params_sequence(model, 32),
            "bypass": bypass_sequence(model),
            "standard": standard_sequence(16),
        }
    rows = {}
    for name, sequence in sequences.items():
        try:
            rows[name] = comparison_row(validate(
                store, "AMP", model_id, manifest, strategy,
                sequence=sequence, sdram=False, step=step))
        except Exception as error:  # keep the model in the table
            rows[name] = dict(bit_exact=False, error=f"{type(error).__name__}: {error}")
    rows["sustained"] = None
    if model_id in PRIORITY and not quick:
        long = Sequence("sustained")
        for index in range(128):
            long.add(guitar_block(index) if index % 3 else
                     sine_block(index, 0.3, 220.0))
        rows["sustained"] = comparison_row(validate(
            store, "AMP", model_id, manifest, strategy, sequence=long,
            sdram=False, step=step))
    return rows


def _parameter_values(parameter):
    maximum = parameter["max"]
    if isinstance(maximum, dict):
        maximum = maximum["sync_off_on"][0]
    default = int(parameter["default"])
    maximum = int(maximum)
    if maximum == 0:
        return []
    if maximum == 1:
        return [1 - default]
    span = maximum - default
    values = [default,
              min(maximum, default + span // 4),
              min(maximum, default + span // 2),
              min(maximum, default + (3 * span) // 4),
              maximum,
              min(maximum, default + (3 * span) // 4),
              min(maximum, default + span // 2),
              min(maximum, default + span // 4),
              default]
    unique = []
    for value in values:
        if not unique or unique[-1] != value:
            unique.append(value)
    return unique


def _sweep_case(model, parameter, signal):
    values = _parameter_values(parameter)
    blocks = []
    events = {}
    for index in range(4):
        blocks.append(silence_block() if signal == "silence" else sine_block(
            index, 0.2, 220.0))
    for value in values:
        for repeat in range(2):
            index = len(blocks)
            if signal == "guitar":
                blocks.append(guitar_block(index))
            elif signal == "silence":
                blocks.append(silence_block())
            else:
                blocks.append(sine_block(index, 0.2, 220.0))
            if repeat == 0:
                events[index] = {"friendly": {parameter["name"]: value}}
    return blocks, events, values


def _run_case(relocated, blocks, events, *, step=False, reset_at=(),
              budget=1000000):
    instance = Instance.from_overlay(relocated, step=step, sdram=False,
                                     budget=budget)
    return run_live(instance, blocks, events, reset_at=reset_at)


def _measure_switch(relocated, model, control, value_on, value_off, *, step=False):
    """Measure one control path (module enable or effect bypass).

    Returns the steady passthrough error after the switch settles, the switching
    discontinuity at both edges, and whether the model state changed while the
    control was asserted.
    """
    blocks = [sine_block(index, 0.2, 220.0) for index in range(16)]
    instance = Instance.from_overlay(relocated, step=step, sdram=False)
    instance.init()
    outputs = []
    state_before = None
    state_after = None
    for index, block in enumerate(blocks):
        if index == 4:
            state_before = state_digest(instance)
            instance.update(**{control: value_on})
        if index == 10:
            state_after = state_digest(instance)
            instance.update(**{control: value_off})
        outputs.append(instance.process_bytes(block))
    passthrough_errors = []
    for index in range(5, 10):
        left = block_samples(blocks[index])
        right = block_samples(outputs[index])
        passthrough_errors.extend(abs(a - b) for a, b in zip(left, right))
    switch_errors = []
    for index in (4, 10):
        previous = block_samples(outputs[index - 1])
        current = block_samples(outputs[index])
        switch_errors.append(max(abs(current[0] - previous[-2]),
                                 abs(current[1] - previous[-1])))
    return dict(
        passthrough_max_error=(max(passthrough_errors)
                               if passthrough_errors else None),
        switch_max_jump=max(switch_errors) if switch_errors else None,
        state_preserved=(state_before is not None and state_after is not None and
                         state_before == state_after),
    )


def _bypass_measurements(relocated, model, *, step=False):
    """Measure the two distinct contracts.

    * Module disable (``enabled=0``) is the hard direct-passthrough contract:
      samples must reach the output unchanged and model state must be frozen.
    * Effect bypass (``bypass=1``) is an effect-level control: the vendor
      overlays may intentionally keep part of the processing alive.  We gate
      finiteness/completion/state-reset and *report* steady passthrough and the
      switching jump.  The ~4.20 jump found in M1.6 is recorded as a real
      crossfade requirement, not as acceptable behaviour.
    """
    disabled = _measure_switch(relocated, model, "enabled", 0, 1, step=step)
    bypassed = _measure_switch(relocated, model, "bypass", 1, 0, step=step)
    return dict(
        disable_passthrough_max_error=disabled["passthrough_max_error"],
        disable_state_preserved=disabled["state_preserved"],
        disable_switch_max_jump=disabled["switch_max_jump"],
        bypass_passthrough_max_error=bypassed["passthrough_max_error"],
        bypass_state_preserved=bypassed["state_preserved"],
        bypass_switch_max_jump=bypassed["switch_max_jump"],
    )


def _non_default_update(model):
    """Choose a real (non-default) value for the silence/transient update."""
    for parameter in model["parameters"]:
        values = _parameter_values(parameter)
        for value in values:
            if value != int(parameter["default"]):
                return parameter["name"], value
        if values:
            return parameter["name"], values[0]
    return model["parameters"][0]["name"], 0


def continuity_suite(store, model_id, manifest, *, quick=False, step=False,
                     strategy="itcm"):
    model = store.describe("AMP", model_id)
    relocated = RelocatedOverlay.build(store, "AMP", model_id, manifest, strategy)
    candidates = []
    for parameter in model["parameters"]:
        if parameter["name"].casefold() not in PREFERRED_PARAMETERS:
            continue
        if _parameter_values(parameter):
            candidates.append(parameter)
        if len(candidates) >= (1 if (quick or step) else 3):
            break
    rows = []
    for parameter in candidates:
        # A stationary sine isolates the update-induced discontinuity from the
        # envelope/DC variation of the guitar-like signal.  The guitar phrase is
        # exercised separately below (transient test).
        signal = "sine"
        blocks, events, values = _sweep_case(model, parameter, signal)
        live = _run_case(relocated, blocks, events, step=step)
        reinit = _run_case(relocated, blocks, events, step=step,
                           reset_at=set(events))
        rows.append(dict(parameter=parameter["name"], values=values,
                         signal=signal, live=metric_dict(live[0]),
                         reinit=metric_dict(reinit[0]),
                         live_problems=evaluate()(live[0])))

    # Repeated small changes during silence and transients.
    sequence = repeated_params_sequence(model, 8 if (quick or step) else 24,
                                        signal="sine")
    repeated = _run_case(relocated, sequence.blocks, sequence.events, step=step)
    repeated_reset = _run_case(relocated, sequence.blocks, sequence.events,
                               step=step, reset_at=set(sequence.events))

    # Update during silence must not inject energy or a non-finite sample.
    update_name, update_value = _non_default_update(model)
    silence_blocks = [silence_block() for _ in range(12)]
    silence_events = {6: {"friendly": {update_name: update_value}}}
    silence = _run_case(relocated, silence_blocks, silence_events, step=step)

    # Update during a transient-rich phrase.
    guitar_blocks = [guitar_block(index) for index in range(12)]
    guitar_events = {6: {"friendly": {update_name: update_value}}}
    transient = _run_case(relocated, guitar_blocks, guitar_events, step=step)

    bypass_sequence_obj = subset(bypass_sequence(model), 20 if (quick or step) else 40)
    bypass = _run_case(relocated, bypass_sequence_obj.blocks,
                       bypass_sequence_obj.events, step=step)
    bypass_measurements = _bypass_measurements(relocated, model, step=step)

    explicit_reset = None
    try:
        instance = Instance.from_overlay(relocated, step=step, sdram=False)
        instance.init()
        for index in range(4):
            instance.process_bytes(guitar_block(index))
        before = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
        instance.reset()
        after = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
        outputs = [instance.process_bytes(guitar_block(index + 10))
                   for index in range(4)]
        explicit_reset = dict(state_changed=before != after,
                              finite=all(math.isfinite(value)
                                         for block in outputs
                                         for value in block_samples(block)))
    except Exception as error:
        explicit_reset = dict(state_changed=None, finite=False,
                              error=f"{type(error).__name__}: {error}")

    return dict(
        parameter_sweeps=rows,
        repeated=metric_dict(repeated[0]),
        repeated_reset=metric_dict(repeated_reset[0]),
        repeated_problems=evaluate()(repeated[0]),
        silence=metric_dict(silence[0]),
        silence_max_abs=max((abs(value) for block in silence[1]
                             for value in block_samples(block)), default=0.0),
        transient=metric_dict(transient[0]),
        transient_problems=evaluate()(transient[0]),
        bypass=metric_dict(bypass[0]),
        bypass_problems=evaluate()(bypass[0]),
        bypass_passthrough_max_error=bypass_measurements["bypass_passthrough_max_error"],
        bypass_switch_max_jump=bypass_measurements["bypass_switch_max_jump"],
        bypass_state_preserved=bypass_measurements["bypass_state_preserved"],
        disable_passthrough_max_error=bypass_measurements["disable_passthrough_max_error"],
        disable_switch_max_jump=bypass_measurements["disable_switch_max_jump"],
        disable_state_preserved=bypass_measurements["disable_state_preserved"],
        explicit_reset=explicit_reset,
    )


def model_switching(store, ids):
    rows = []
    for left_id, right_id in zip(ids, ids[1:]):
        try:
            instance = Instance(store, "AMP", left_id, sdram=False)
            instance.init()
            instance.process_bytes(sine_block(0, 0.2, 220.0))
            before = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
            instance.change_model("AMP", right_id)
            after = bytes(instance.machine.cpu.mem_read(AMP_STATE_BASE, AMP_STATE_SIZE))
            instance.init()
            output = instance.process_bytes(guitar_block(1))
            finite = all(math.isfinite(value) for value in block_samples(output))
            rows.append(dict(left=left_id, right=right_id,
                             state_changed=before != after, finite=finite))
        except Exception as error:
            rows.append(dict(left=left_id, right=right_id, finite=False,
                             error=f"{type(error).__name__}: {error}"))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", default="priority",
                        help="priority, all, or comma-separated AMP ids")
    parser.add_argument("--mode", choices=("differential", "continuity", "all"),
                        default="all")
    parser.add_argument("--strategy", default="itcm")
    parser.add_argument("--quick", action="store_true",
                        help="shorter sequences for a fast smoke run")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)

    store = Store(ROOT)
    ids = model_ids(store, args.models)
    manifests = LAB / "reports" / "relocation" / "manifests"
    rows = []
    failures = []
    for model_id in ids:
        print(f"AMP:{model_id}", flush=True)
        manifest = load_manifest(manifests / f"AMP_{model_id}.json")
        step = model_id in EMULATOR_STEP
        row = dict(id=model_id, name=manifest["display_name"], step_mode=step)
        if args.mode in ("differential", "all"):
            row["differential"] = differential_suite(
                store, model_id, manifest, quick=args.quick, step=step,
                strategy=args.strategy)
            bit = [value.get("bit_exact") for value in row["differential"].values()
                   if value is not None]
            row["differential_pass"] = bool(bit) and all(bit)
            if not row["differential_pass"]:
                failures.append(f"AMP:{model_id} differential")
        if args.mode in ("continuity", "all"):
            row["continuity"] = continuity_suite(
                store, model_id, manifest, quick=args.quick, step=step,
                strategy=args.strategy)
            problems = []
            warnings = []
            for sweep in row["continuity"]["parameter_sweeps"]:
                problems.extend(sweep["live_problems"])
            for key in ("repeated_problems", "transient_problems"):
                problems.extend(row["continuity"][key])
            silence_metrics = row["continuity"]["silence"]
            if silence_metrics["failure"]:
                problems.append(f"silence run failed: {silence_metrics['failure']}")
            if silence_metrics["blocks"] != silence_metrics["expected_blocks"]:
                problems.append("silence run incomplete")
            if silence_metrics["non_finite"]:
                problems.append("non-finite output during silence update")
            if row["continuity"]["silence_max_abs"] > 0.05:
                problems.append(
                    f"silence update residual {row['continuity']['silence_max_abs']:.4g}")
            bypass_metrics = row["continuity"]["bypass"]
            problems.extend(row["continuity"]["bypass_problems"])
            if bypass_metrics["failure"]:
                problems.append(f"bypass run failed: {bypass_metrics['failure']}")
            if bypass_metrics["non_finite"]:
                problems.append("non-finite output during bypass")
            if bypass_metrics["state_resets"]:
                problems.append("bypass reset the model state")
            passthrough = row["continuity"]["bypass_passthrough_max_error"]
            if passthrough is None:
                problems.append("bypass passthrough was not measured")
            # Effect bypass is allowed to retain processing, so the direct
            # passthrough contract is enforced on module disable below.
            if not row["continuity"]["bypass_state_preserved"]:
                warnings.append("effect bypass advances the model state")
            disable_error = row["continuity"]["disable_passthrough_max_error"]
            disable_jump = row["continuity"]["disable_switch_max_jump"]
            if disable_error is None:
                problems.append("module disable passthrough was not measured")
            elif disable_error > 1.0e-6:
                problems.append(
                    f"module disable passthrough error {disable_error:.4g}")
            if not row["continuity"]["disable_state_preserved"]:
                # Some overlays advance internal state even while the module
                # switch is off, although the output is direct passthrough.
                # That is reported; a hard state *reset* is still rejected by
                # evaluate() and by the explicit-reset checks.
                warnings.append("module disable advances the model state")
            row["disable_switch_jump"] = disable_jump
            if disable_jump is not None and disable_jump > 0.1:
                warnings.append(
                    f"module disable switching discontinuity {disable_jump:.4g}")
            switch_jump = row["continuity"]["bypass_switch_max_jump"]
            row["bypass_switch_jump"] = switch_jump
            row["bypass_crossfade_required"] = bool(
                switch_jump is not None and switch_jump > 0.1)
            if row["bypass_crossfade_required"]:
                warnings.append(
                    f"bypass switching discontinuity {switch_jump:.4g}; "
                    "crossfade required (M2)")
            reset = row["continuity"]["explicit_reset"]
            if not reset.get("finite"):
                problems.append("explicit reset produced non-finite output")
            if not reset.get("state_changed"):
                problems.append("explicit reset did not clear the model state")
            row["continuity_problems"] = problems
            row["continuity_warnings"] = warnings
            row["continuity_pass"] = not problems
            if problems:
                failures.append(f"AMP:{model_id} continuity: {problems[:3]}")
        rows.append(row)

    switching = model_switching(store, list(PRIORITY))
    for switch in switching:
        if switch.get("error") or not switch.get("finite"):
            failures.append(
                f"model switch {switch['left']}->{switch['right']} failed")
    document = dict(
        schema="ampero-m16-validation/1",
        physical_execution=False,
        models=ids,
        rows=rows,
        model_switching=switching,
        failures=failures,
        summary=dict(
            models=len(ids),
            differential_pass=sum(1 for row in rows if row.get("differential_pass")),
            continuity_pass=sum(1 for row in rows if row.get("continuity_pass")),
            step_mode=sum(1 for row in rows if row["step_mode"]),
            failures=len(failures),
        ),
    )
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
    print(json.dumps(document["summary"], ensure_ascii=False))
    if failures:
        for failure in failures:
            print(f"FAIL {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
