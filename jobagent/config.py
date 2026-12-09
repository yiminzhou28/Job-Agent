from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
OUTPUT = ROOT / "output"


def load_yaml(name: str) -> dict:
    p = CONFIG / name
    if not p.exists():
        example = CONFIG / name.replace(".yaml", ".example.yaml")
        if example.exists():
            p = example
        else:
            raise FileNotFoundError(p)
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def profile() -> dict:
    return load_yaml("profile.yaml")


def search() -> dict:
    return load_yaml("search.yaml")
