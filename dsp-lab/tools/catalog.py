"""Correlate package indexes with the tables used by the MCU."""
import re

from audit import initializer, items, sha, source, strings

# Group order used by config.h. Each tuple follows the MCU table spelling.
GROUPS = {
    "FX1": ("fx1", "FX1", "FX1", "FX1", "FX1"),
    "FX2": ("fx2", "FX2", "FX2", "FX2", "FX2"),
    "AMP": ("amp", "AMP", "AMP", "AMP", "AMP"),
    "NR": ("noise_reduction", "NR", "NR", "NR", "NR"),
    "CAB": ("ir_cab", "IR_CAB", "IR_CAB", "CAB", "CAB"),
    "EQ": ("eq", "EQ", "EQ", "EQ", "EQ"),
    "FX3": ("fx3_mod", "FX3", "FX3_MOD", "FX3", "FX3"),
    "DLY": ("delay", "DLY", "DLY", "DLY", "DLY"),
    "RVB": ("reverb", "REVB", "REVB", "REB", "RVB"),
}


def integer(expression, symbols):
    # The inspected tables use only addition/subtraction of literals and enum symbols.
    expression = expression.strip()
    if expression in symbols:
        return symbols[expression]
    for operator, sign in (("+", 1), ("-", -1)):
        if operator in expression[1:]:
            left, right = expression.split(operator, 1)
            return integer(left, symbols) + sign * integer(right, symbols)
    return int(expression, 0)


def enums(text):
    values = {name: int(value, 0) for name, value in
              re.findall(r"^#define\s+(\w+_CATEGORY_\w+)\s+(0x\w+|\d+)", text, re.M)}
    for enum in re.findall(r"\benum\s*\{([^}]+)\}", text):
        number = -1
        for item in enum.split(","):
            symbol, _, expression = item.strip().partition("=")
            if symbol.strip():
                number = integer(expression, values) if expression else number + 1
                values[symbol.strip()] = number
    return values


def maxima(text, symbols):
    function = re.search(r"^uint32_t GetParaMaxVal\w+\([^\n]+\n\{(.*?)^\}", text, re.M | re.S)[1]
    cases = re.split(r"\b(?:case\s+(.*?):|\s*(default):)", function, flags=re.S)
    pending = []
    result = {}
    for index in range(1, len(cases), 3):
        expression, default, body = cases[index:index + 3]
        if default:
            key = None
        else:
            fields = re.search(r"\((\w+)\)\)\s*<<\s*\d+.*?\((\d+(?:-\d+)?)\)", expression)
            if not fields:
                raise ValueError(f"unrecognized maximum case: {expression}")
            key = (integer(fields[1], symbols), integer(fields[2], symbols))
        pending.append(key)
        numbers = [int(value) for value in re.findall(r"MaxVal\s*=\s*(\d+)\s*;", body)]
        if numbers:
            for key in pending:
                result[key] = numbers[0] if len(numbers) == 1 else {"sync_off_on": numbers}
            pending.clear()
    if pending or None not in result:
        raise ValueError("incomplete maxima switch")
    return result


def relative_path(path, root):
    """POSIX-style path so catalog goldens are platform independent."""
    return path.relative_to(root).as_posix()


def factory_ir(root):
    path = root / "Tools/Bin/SysWavIR.bin"
    data = path.read_bytes()
    stride = 32 + 1024 * 4
    if len(data) != 60 * stride:
        raise ValueError("unexpected factory IR bank size")
    return [dict(path=relative_path(path, root), offset=offset, size=stride,
                 display_name=data[offset:offset + 32].split(b"\0", 1)[0].decode("ascii"),
                 sample_offset=offset + 32, samples=1024, encoding="signed Q23 in LE int32")
            for offset in range(0, len(data), stride)]


def catalog(root, data, entries):
    audio = root / "MainMCU/Audio"
    header = source(audio / "algorithm_id_map.h")
    symbols = enums(header)
    categories = {}
    for enum in re.findall(r"\benum\s*\{([^}]+)\}", header):
        category = None
        for item in enum.split(","):
            label, _, expression = item.strip().partition("=")
            if expression:
                match = re.search(r"\w+_CATEGORY_(\w+)", expression)
                category = match[1] if match else None
            categories[label.strip()] = category
    encodings = source(audio / "algorithm_id_map.c")
    defaults = source(audio / "effect_parameter_defaults.c")
    algorithms = []
    ir_bank = factory_ir(root)
    for type_id, (group, names) in enumerate(GROUPS.items()):
        file, display, param, code, default = names
        path = audio / f"{file}_parameters.c"
        text = source(path)
        labels = ([ir["display_name"] for ir in ir_bank] if group == "CAB"
                  else strings(text, display + "_AlgorName"))
        parameter_tables = items(text, param + "_AlgorParaName")
        default_tables = items(defaults, default + "_ParaDefaultValue")
        encode_table = items(encodings, code + "_TYPE_Encode")
        upper = maxima(text, symbols)
        minimum = re.search(r"GetParaMainVal\w+\([^\n]+\n\{\s*return 0;\s*}", text)
        modules = {entry["id"]: entry for entry in entries if entry["group"] == group}
        count = len(encode_table)
        if count != len(parameter_tables) or count != len(default_tables):
            raise ValueError(f"{group}: inconsistent table lengths")
        for i, encoded in enumerate(encode_table):
            params = strings(text, parameter_tables[i])
            values = [integer(value, symbols) for value in items(defaults, default_tables[i])]
            if len(values) != len(params):
                raise ValueError(f"{group}[{i}]: inconsistent parameter count")
            symbol = encoded.removesuffix("_PC_Encode")
            internal_symbol = symbol if symbols.get(symbol) == i else next(
                (key for key, value in symbols.items()
                 if key.startswith(symbol.split("_TYPE_")[0] + "_TYPE_")
                 and value == i and not key.endswith("_PC_Encode")), None)
            named = i < len(labels)
            kind = "source_cabinet" if group == "CAB" else "binary_overlay"
            if group in {"AMP", "FX1", "FX2"} and i >= 55:
                kind = "sound_clone_overlay"
            algorithms.append(dict(
                group=group, type_id=type_id, id=i, symbol=internal_symbol,
                display_name=labels[i] if named else None, pc_symbol=encoded,
                editor_category=categories.get(encoded) if kind != "sound_clone_overlay" else None,
                pc_encode=symbols[encoded], implementation=kind,
                parameters=[
                    dict(index=j, name=name, default=values[j], min=0 if minimum else None,
                         max=upper.get((0xFFFF if group == "CAB" else i, j), upper[None]))
                    for j, name in enumerate(params)],
                module=modules.get(i) if group != "CAB" else None,
                resource=ir_bank[i] if group == "CAB" and named else None,
                parameter_source=relative_path(path, root),
            ))
    return dict(schema_version=1, package_sha256=sha(data), algorithms=algorithms,
                provenance=["MainMCU/Audio/algorithm_id_map.h", "MainMCU/Audio/algorithm_id_map.c",
                            "MainMCU/Audio/effect_parameter_defaults.c",
                            "MainDSP/Project/Memory/memory_layout.h",
                            "Components/Effects/ADSP_Algor.c"],
                unused_cab_overlay=next(e for e in entries if e["group"] == "CAB"))

def markdown(result):
    rows = result["algorithms"]
    lines = [
        "# Catálogo preliminar", "",
        "IDs zero-based por grupo. Nomes da interface, símbolos e nomes internos são campos "
        "independentes. Os offsets são decimais e relativos ao arquivo de origem. "
        "Em CAB, referem-se ao banco de IRs. Traços indicam um valor indisponível ou inaplicável. "
        "Parâmetros, endereços de entrada, códigos do editor e hashes estão no [JSON](algorithms.json).", "",
    ]
    for group in GROUPS:
        lines += [
            f"## {group}", "",
            "| ID | Nome de fábrica | Identificador | Nome no overlay | Offset | Bytes |",
            "|---:|---|---|---|---:|---:|",
        ]
        for row in rows:
            if row["group"] != group:
                continue
            item = row["module"] or row["resource"] or {}
            lines.append(
                f"| {row['id']} | {row['display_name'] or '—'} | `{row['symbol'] or row['pc_symbol']}` "
                f"| {item.get('embedded_name') or '—'} | {item.get('offset', '—')} | {item.get('size', '—')} |"
            )
        lines.append("")
    return "\n".join(lines)
