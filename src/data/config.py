"""Load project configuration with paths independent of the caller's directory."""

from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: Path = ROOT / "config" / "planning.toml") -> dict:
    with path.open("rb") as handle:
        return tomllib.load(handle)

def load_layered_config(default, override=None):
    """Apply a partial TOML override, including files written with a UTF-8 BOM."""
    base = load_config(default)
    if override is None or override.resolve() == default.resolve():
        return base

    def merge(original, changes):
        for key, value in changes.items():
            if isinstance(value, dict) and isinstance(original.get(key), dict):
                merge(original[key], value)
            else:
                original[key] = value

    merge(base, tomllib.loads(override.read_text(encoding="utf-8-sig")))
    return base
