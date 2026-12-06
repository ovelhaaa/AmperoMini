"""Catalog domains and verified presentation adapters."""
import struct

from .memory_map import BYPASS, ENABLE, KNOBS, TEMPO


# Display strings in GetParaValDisplayAMP, indexed by the stored value.
DISPLAY = {
    ("AMP", model, index): ("Off", "On")
    for model, index in ((2, 5), (3, 3), (4, 1), (7, 5), (47, 1))
}
DISPLAY["AMP", 11, 5] = ("Cool", "Hot")
DISPLAY["AMP", 48, 3] = ("220Hz", "450Hz", "800Hz", "1.6kHz", "3kHz")
SYNC_DEPENDENCY = {
    ("FX3", 8, 1): 5, ("FX3", 8, 4): 6,
    ("DLY", 11, 2): 6, ("DLY", 11, 4): 5,
    ("DLY", 12, 2): 6, ("DLY", 12, 4): 5,
}


def presentation(model):
    return {p["name"]: dict(enumerate(DISPLAY[model["group"], model["id"], p["index"]]))
            for p in model["parameters"] if (model["group"], model["id"], p["index"]) in DISPLAY}


def uint(value, maximum, label):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"{label}: expected integer 0..{maximum}, got {value!r}")
    return value


def knobs(model, raw=None, friendly=None):
    definitions = model["parameters"]
    values = [p["default"] for p in definitions] if raw is None else list(raw)
    if len(values) != len(definitions):
        raise ValueError(f"expected {len(definitions)} parameters")
    if friendly:
        by_name = {p["name"].casefold(): p for p in definitions}
        for name, value in friendly.items():
            parameter = by_name.get(name.casefold())
            if parameter is None:
                raise ValueError(f"unknown parameter {name!r}")
            if isinstance(value, str):
                labels = DISPLAY.get((model["group"], model["id"], parameter["index"]), ())
                accepted = {label.casefold(): i for i, label in enumerate(labels)}
                if value.casefold() not in accepted:
                    raise ValueError(f"{name}: expected a raw integer or one of {list(labels)}")
                value = accepted[value.casefold()]
            values[parameter["index"]] = value
    sync = [i for i, p in enumerate(definitions) if p["name"].casefold() == "sync"]
    for p, value in zip(definitions, values):
        maximum = p["max"]
        if isinstance(maximum, dict):
            index = SYNC_DEPENDENCY.get((model["group"], model["id"], p["index"]),
                                        sync[0] if len(sync) == 1 else None)
            if index is None or type(values[index]) is not int or values[index] not in (0, 1):
                raise ValueError(f"{p['name']}: Sync domain unavailable")
            maximum = maximum["sync_off_on"][values[index]]
        uint(value, maximum, p["name"])
    return values


def controls(cpu, values, bypass, enabled, tempo):
    cpu.mem_write(KNOBS, struct.pack("<15H", *values, *([0] * (15 - len(values)))))
    cpu.mem_write(BYPASS, bytes([bypass]))
    cpu.mem_write(ENABLE, bytes([enabled]))
    cpu.mem_write(TEMPO, struct.pack("<H", tempo))
