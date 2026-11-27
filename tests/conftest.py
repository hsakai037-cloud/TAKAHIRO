import shutil
from pathlib import Path

import pytest

from growth.config import load_config

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def cfg(tmp_path):
    """サンプルの config.toml と examples/data/ を一時フォルダにコピーして使う。"""
    shutil.copy(ROOT / "config.toml", tmp_path / "config.toml")
    shutil.copytree(ROOT / "examples" / "data", tmp_path / "data")
    return load_config(tmp_path / "config.toml")
