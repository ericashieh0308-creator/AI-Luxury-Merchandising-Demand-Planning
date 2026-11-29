"""Check tracked project text for unexpected letters and selected spelling variants."""

from pathlib import Path, PurePosixPath
import re
import subprocess
import unicodedata

from src.data.config import ROOT


# Data and third-party content retain their original language.
EXCLUDED_ROOTS = (
    "data/raw", "data/staging", "data/processed", "output", "tests/fixtures/source",
)
THIRD_PARTY_DIRS = {"third_party", "vendor", "vendored"}
# These deliverables require manual review in their authoring applications.
BINARY_SUFFIXES = {
    ".docx", ".gif", ".ico", ".jpeg", ".jpg", ".mp4", ".pdf", ".pbix", ".png",
    ".pptx", ".webp", ".xlsx", ".xlsm", ".zip", ".pbit",
}
ORIGINAL_NAMES = {
    "docs/project-charter.md": ("L\u2019Or\u00e9al", "Est\u00e9e Lauder"),
}
SPELLINGS = {
    "analysed": "analyzed",
    "behaviour": "behavior",
    "cancelled": "canceled",
    "colour": "color",
    "labelled": "labeled",
    "modelling": "modeling",
    "normalisation": "normalization",
    "optimisation": "optimization",
    "organisation": "organization",
    "summarise": "summarize",
}
SPELLING_PATTERN = re.compile(
    r"\b(?:" + "|".join(SPELLINGS) + r")\b", flags=re.IGNORECASE,
)


def excluded(path: PurePosixPath) -> bool:
    if path.name == ".gitkeep":
        return False
    return (
        any(path.is_relative_to(root) for root in EXCLUDED_ROOTS)
        or bool(THIRD_PARTY_DIRS.intersection(path.parts[:-1]))
        or path.suffix.lower() in BINARY_SUFFIXES
    )


def findings(path: str, text: str):
    for line_number, line in enumerate(text.splitlines(), start=1):
        for name in ORIGINAL_NAMES.get(path, ()):
            line = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", "", line)
        unexpected = sorted({
            char for char in line if not char.isascii()
            and unicodedata.category(char)[0] in {"L", "M"}
        })
        if unexpected:
            codes = ", ".join(f"U+{ord(char):04X}" for char in unexpected)
            yield line_number, f"Review unexpected non-ASCII letters or marks ({codes})"
        # Limit spelling checks to prose files. Source code may quote upstream identifiers.
        if PurePosixPath(path).suffix.lower() in {".md", ".rst"}:
            for match in SPELLING_PATTERN.finditer(line):
                expected = SPELLINGS[match[0].lower()]
                yield line_number, f"Use American English spelling '{expected}' for '{match[0]}'"


def main(root: Path = ROOT) -> int:
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached"], cwd=root,
    ).decode("utf-8")
    checked = failures = skipped = 0
    for name in sorted(set(tracked.split("\0")) - {""}):
        path = PurePosixPath(name)
        if excluded(path):
            skipped += 1
            continue
        checked += 1
        try:
            content = (root / name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            print(f"{name}: could not read tracked file as UTF-8 text")
            failures += 1
            continue
        for line, finding in findings(name, content):
            print(f"{name}:{line}: {finding}")
            failures += 1
    print(f"Language check reviewed {checked} tracked files, excluded {skipped}, and found {failures} issues.")
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
