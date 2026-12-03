"""Loads config/*.yml. Each package reads only the files it owns (see AGENTS.md)."""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path
from typing import Any

import yaml


def _root() -> Path:
    env = os.environ.get("AAG_ROOT")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parents[2]
    return here if (here / "config").is_dir() else Path.cwd()


ROOT = _root()
CONFIG = ROOT / "config"
REPORTS = ROOT / "reports"


@cache
def load(name: str) -> dict[str, Any]:
    data = yaml.safe_load((CONFIG / f"{name}.yml").read_text(encoding="utf-8"))
    assert isinstance(data, dict), name
    return data


def world() -> dict[str, Any]:
    return load("world")


def attackers() -> dict[str, Any]:
    return load("attackers")


def defence() -> dict[str, Any]:
    return load("defence")


def privacy() -> dict[str, Any]:
    return load("privacy")


def lab() -> dict[str, Any]:
    return load("lab")


def seeds() -> dict[str, list[int]]:
    return load("seeds")
