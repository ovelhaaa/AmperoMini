"""In-process, revision-checked firmware resources."""
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
# The M0 parser remains the single source for the on-disk package format.
sys.path.insert(0, str(LAB / "tools"))
from audit import parse, read_array, sha


@dataclass(frozen=True)
class Overlay:
    model: dict
    code: memoryview

    @property
    def descriptor(self):
        return self.model["module"]


@lru_cache(maxsize=2)
def _resources(root):
    data = read_array(root / "Components/Effects/ADSP_Algor.c")
    index = {(entry["group"], entry["id"]): entry for entry in parse(data)}
    catalog = json.loads((LAB / "catalog/algorithms.json").read_text())
    if sha(data) != catalog["package_sha256"]:
        raise ValueError("package SHA-256 differs from the M0 catalog")
    return data, index, catalog


class Store:
    def __init__(self, root=ROOT):
        self.data, self.index, self.catalog = _resources(Path(root).resolve())
        self.models = {(row["group"], row["id"]): row for row in self.catalog["algorithms"]}

    def describe(self, group, model_id):
        try:
            return deepcopy(self.models[group.upper(), model_id])
        except KeyError as error:
            raise ValueError(f"unknown model {group}:{model_id}") from error

    def overlay(self, group, model_id):
        model = self.describe(group, model_id)
        if model["implementation"] != "binary_overlay":
            raise ValueError(f"{group}:{model_id}: unsupported implementation {model['implementation']}")
        descriptor = self.index[model["group"], model_id]
        if descriptor != model["module"]:
            raise ValueError("overlay descriptor differs from the catalog")
        offset = descriptor["offset"]
        return Overlay(model, memoryview(self.data)[offset:offset + descriptor["size"]])
