import copy
from pathlib import Path

import pytest
import yaml

from usdata import config, synth

with open(Path(__file__).parent.parent / "configs" / "synthetic.yaml") as _fh:
    BASE = yaml.safe_load(_fh)


def make_cfg(tmp_path, **overrides):
    raw = copy.deepcopy(BASE)
    raw["source"]["path"] = str(tmp_path / "in")
    raw["output"]["dir"] = str(tmp_path / "out")
    for section, values in overrides.items():
        raw[section].update(values)
    return config.resolve(raw)


@pytest.fixture
def expected(tmp_path):
    return synth.generate(tmp_path / "in")


@pytest.fixture
def cfg(tmp_path, expected):
    return make_cfg(tmp_path)
