"""Tests run on a small world: a copy of config/ with fewer days and less traffic."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import yaml

_root = Path(tempfile.mkdtemp(prefix="aag-test-"))
shutil.copytree(Path(__file__).resolve().parents[1] / "config", _root / "config")
_w = yaml.safe_load((_root / "config/world.yml").read_text())
_w.update(days=9, burn_in_days=3, existing_accounts=5000)
_w["legit"].update(signups_per_day=300, logins_per_day=600)
(_root / "config/world.yml").write_text(yaml.safe_dump(_w))
_a = yaml.safe_load((_root / "config/attackers.yml").read_text())
_a["campaigns_per_season"] = {"bulk_signup": 2, "takeover": 1}
_a["probe_signups"] = 12
(_root / "config/attackers.yml").write_text(yaml.safe_dump(_a))
os.environ["AAG_ROOT"] = str(_root)
os.environ["OMP_NUM_THREADS"] = "1"
