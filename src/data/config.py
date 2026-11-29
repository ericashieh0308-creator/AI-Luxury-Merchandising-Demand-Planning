"""Load project configuration with paths independent of the caller's directory."""

from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: Path = ROOT / "config" / "planning.toml") -> dict:
    with path.open("rb") as handle:
        return tomllib.load(handle)
