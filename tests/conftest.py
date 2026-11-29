import pytest

from src.data.config import ROOT, load_config
from src.data.synthetic import generate


@pytest.fixture
def demo():
    config = load_config()
    sources = set(load_config(ROOT / "config" / "sources.toml"))
    return generate(config["demo"]), config, sources
