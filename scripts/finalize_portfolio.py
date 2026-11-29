"""Validate the release candidate and reuse completed public presentations."""

import argparse
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from src.data.config import ROOT
from src.data.pipeline import digest
from src.forecasting.experiment import json_file
from src.forecasting.snapshot import read_json

PORTFOLIO = ROOT / "portfolio/final"
PDFS = {
    "Integrated_Commercial_Planning_Work_Sample.pdf": 15,
    "Executive_Decision_Brief.pdf": 2,
    "role_specific/Merchandising_and_Demand_Planning.pdf": 1,
    "role_specific/Commercial_Analytics_and_BI.pdf": 1,
    "role_specific/Commercial_Finance_and_FPA.pdf": 1,
}
ULTIMATE_PDFS = {"Erica_Hsieh_Luxury_Merchandising_Demand_Planning_Work_Sample.pdf": 15}
PUBLIC_REPO_URL = "https://github.com/ericashieh0308-creator/AI-Luxury-Merchandising-Demand-Planning"
DOCUMENTS = {
    "README.md", "career/resume-bullets.md", "career/linkedin.md", "demo/demo-and-deployment.md",
    "interview/interview-guide.md", "evidence/release-checklist.md",
}
MANIFEST = "artifact-manifest.json"
PRIVATE_SUFFIXES = {".pbix", ".pbit", ".xlsx", ".xlsm", ".db", ".sqlite", ".sqlite3", ".parquet",
                    ".csv", ".duckdb", ".zip", ".pem", ".key"}
PRIVATE_PREFIXES = ("data/raw/", "data/staging/", "data/processed/", "data/synthetic/",
                    "data/reference/", "models/", "output/")
LINK = re.compile(r"\]\(([^\s)]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
CREDENTIAL = re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
                        r"AKIA[A-Z0-9]{16}|sk-(?:proj-)?[A-Za-z0-9_-]{32,}|"
                        r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
LOCAL_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]+Users[\\/]+|/home/[^/\s]+/)")


def dependencies_ready():
    for name in ("requirements.txt", "requirements-presentation.txt", "requirements-portfolio.txt"):
        for project, pin in re.findall(r"^([\w-]+)==([^\s]+)$", (ROOT / name).read_text(), re.M):
            try:
                if version(project) != pin:
                    return False
            except PackageNotFoundError:
                return False
    return True


def check_links(paths):
    count = 0
    for source in paths:
        for link in LINK.findall(source.read_text(encoding="utf-8")):
            target = urlsplit(link)
            if target.scheme or target.netloc:
                continue
            destination = (source.parent / unquote(target.path)).resolve() if target.path else source
            if not destination.is_relative_to(ROOT) or not destination.exists():
                raise ValueError(f"Broken internal link in {source.name}: {link}")
            if target.fragment and destination.suffix == ".md":
                headings = HEADING.findall(destination.read_text(encoding="utf-8"))
                anchors = {re.sub(r"[^\w -]", "", item.lower()).replace(" ", "-") for item in headings}
                if unquote(target.fragment) not in anchors:
                    raise ValueError(f"Broken Markdown anchor in {source.name}: {link}")
            count += 1
    return count


def publication_audit():
    from scripts.check_language import excluded

    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True).split("\0")
    count = 0
    for name in filter(None, tracked):
        path = Path(name)
        if path.name != ".gitkeep" and (
            path.suffix.lower() in PRIVATE_SUFFIXES or name.startswith(PRIVATE_PREFIXES)
            or path.name.endswith(".local.toml") or path.name in {"secrets.toml", "kaggle.json"}
            or path.name.startswith(".env") and path.name != ".env.example"
        ):
            raise ValueError(f"Unapproved file in the Git index: {name}")
        if not excluded(path):
            value = (ROOT / path).read_text(encoding="utf-8-sig")
            if CREDENTIAL.search(value):
                raise ValueError(f"Credential-like text found in {name}")
            if (name == "README.md" or name.startswith("portfolio/final/")) and LOCAL_PATH.search(value):
                raise ValueError(f"Local user path found in {name}")
        count += 1
    protection = subprocess.run(
        ["git", "check-ignore", "-q", "--", "Luxury_Merchandising_Demand_Planning_FINAL.pbix"], cwd=ROOT
    )
    if protection.returncode != 0:
        raise ValueError("The local FINAL.pbix must be ignored")
    return count


def inspect_pdf(path, pages, *, ultimate=False):
    import pymupdf

    from scripts.check_language import findings

    with pymupdf.open(path) as doc:
        credential_ok = (
            ultimate and doc.embfile_count() == 1
            and doc.embfile_info(0).get("name") == "Content Credentials"
            and digest(path) == "9f4e1082f86c43b68df64dedac13ff02819ca0e7f060c327b7431382c42e13d2"
        )
        if (len(doc) != pages or doc.is_encrypted or
                (doc.embfile_count() and not credential_ok) or doc.get_toc()):
            raise ValueError(f"Unexpected public PDF structure in {path.name}")
        for page in doc:
            bounds = page.rect
            content = page.get_text("blocks")
            value = page.get_text()
            if (not content or (page.get_links() and not ultimate) or len(value) < 300 or LOCAL_PATH.search(value)
                    or CREDENTIAL.search(value) or list(findings(path.name, value))):
                raise ValueError(f"Unexpected PDF content in {path.name}, page {page.number+1}")
            if ultimate:
                # Author-approved applicant PDF: permit only links to the public project.
                for link in page.get_links():
                    if (link.get("kind") != pymupdf.LINK_URI
                            or not link.get("uri", "").startswith(PUBLIC_REPO_URL)):
                        raise ValueError(f"Unapproved PDF link in {path.name}, page {page.number+1}")
            for x0, y0, x1, y1, *_ in content:
                footer = ultimate and y0 >= bounds.height-45 and y1 <= bounds.height-18
                if x0 < 36 or y0 < 28 or x1 > bounds.width-35 or (y1 > bounds.height-37 and not footer):
                    raise ValueError(f"PDF page text crosses the margins in {path.name}, page {page.number+1}")
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(0.65, 0.65), alpha=False)
            if pixmap.color_count() < 20:
                raise ValueError(f"PDF page failed to render in {path.name}, page {page.number+1}")
    return pages


def render_pdfs(folder, bundle):
    from scripts.portfolio_report import executive, flagship, role_briefs

    (folder / "role_specific").mkdir(parents=True, exist_ok=True)
    flagship(folder / "Integrated_Commercial_Planning_Work_Sample.pdf", bundle)
    executive(folder / "Executive_Decision_Brief.pdf", bundle)
    role_briefs(folder / "role_specific", bundle)


def verify_metrics(bundle, checks):
    from scripts.portfolio_report import pct, policy_note, usd
    from src.presentation.kpis import scope

    _, policy, _, _, _ = scope(bundle["tables"])
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for label, key in (("Baseline", "baseline"), ("Forecast-driven", "forecast"), ("Optimized", "optimized")):
        row = policy[key]
        expected = f'| {label} | {pct(row["fill_rate"])} | {usd(row["total_relevant_cost_cents"])} |'
        if expected not in readme:
            raise ValueError(f"README policy summary differs from approved data: {label}")
    values = {row["metric"]: row["canonical_python"] for row in checks}
    if (pct(values["gross_margin"]) not in readme or usd(values["investment"]) not in readme
            or "tie on both measures" not in policy_note(policy)
            or f'{values["fill_delta"]*100:.1f} percentage points' not in readme
            or pct(-values["cost_delta"]/policy["baseline"]["total_relevant_cost_cents"]) not in readme):
        raise ValueError("README finance, tie, or comparison evidence differs from approved data")


def review_portfolio(bundle, *, write=False):
    from src.presentation.data import DEMO

    identity = {"approved_bundle_sha256": digest(DEMO / "bundle.json"),
                "report_source_sha256": digest(ROOT / "scripts/portfolio_report.py")}
    manifest = PORTFOLIO / MANIFEST
    expected = read_json(manifest) if manifest.exists() else {}
    names = set(PDFS) | set(ULTIMATE_PDFS) | DOCUMENTS
    if write or not manifest.exists() or any(not (PORTFOLIO / item).exists() for item in PDFS):
        with TemporaryDirectory(dir=PORTFOLIO, prefix=".pdf-build-") as folder:
            folder = Path(folder)
            render_pdfs(folder, bundle)
            for name, pages in PDFS.items():
                inspect_pdf(folder / name, pages)
                destination = PORTFOLIO / name
                if not destination.is_file() or digest(destination) != digest(folder / name):
                    (folder / name).replace(destination)
    recorded = {
        "release": "Phase 7 release candidate", "publication_scope": "Approved synthetic analytics and authored documentation",
        "inputs": identity,
        "files": {name: {"sha256": digest(PORTFOLIO / name)} |
                  ({"pages": (PDFS | ULTIMATE_PDFS)[name]} if name in (PDFS | ULTIMATE_PDFS) else {}) for name in sorted(names)},
    }
    if write or not manifest.exists():
        json_file(manifest, recorded)
    elif expected != recorded:
        raise ValueError("Portfolio files differ from the approved manifest. Review changes and use --write to refresh it.")
    actual = {path.relative_to(PORTFOLIO).as_posix() for path in PORTFOLIO.rglob("*") if path.is_file()}
    if actual != names | {MANIFEST}:
        raise ValueError("Unexpected or missing files in the portfolio release directory")
    return (sum(inspect_pdf(PORTFOLIO / name, pages) for name, pages in PDFS.items())
            + sum(inspect_pdf(PORTFOLIO / name, pages, ultimate=True) for name, pages in ULTIMATE_PDFS.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate reviewed PDFs and the artifact manifest.")
    parser.add_argument("--check-dependencies", action="store_true")
    args = parser.parse_args()
    if args.check_dependencies:
        return 0 if dependencies_ready() else 1

    from scripts.check_language import main as check_language
    from src.presentation import powerbi, workbook
    from src.presentation.data import load_public
    from src.presentation.kpis import calculate, reconcile
    from src.presentation.workflow import WORKBOOK_NAME, build

    bundle = load_public()
    checks = reconcile(bundle["tables"])
    verify_metrics(bundle, checks)
    pages = review_portfolio(bundle, write=args.write)
    tracked = publication_audit()
    links = check_links([ROOT / "README.md", *sorted(PORTFOLIO.rglob("*.md"))])
    if check_language():
        return 1

    package = build(ROOT / "output/phase6", ROOT / "output/phase45", public_only=True) / "public"
    excel = workbook.validate(package / WORKBOOK_NAME, calculate(bundle["tables"]))
    bi = powerbi.validate(package / "PowerBI")
    print(f"Portfolio index and {pages} PDF pages: {PORTFOLIO}")
    print(f"Artifact manifest: {PORTFOLIO / MANIFEST}")
    print(f"Verified {links} internal links, {tracked} tracked release paths, and {len(checks)} canonical KPIs.")
    print(f"Excel: {package / WORKBOOK_NAME}")
    print(f"Excel validated {excel['worksheets']} sheets, {excel['formulas']} formulas, "
          f"{excel['quarters']} quarter groups, and {excel['cached_kpis']} default KPI caches.")
    print(f"Power BI: {package / 'PowerBI' / (powerbi.NAME + '.pbip')}")
    print(f"Power BI validated {bi['pages']} pages, {bi['measures']} measures, and "
          f"{bi['official_schema_documents']} Microsoft schema documents.")
    print("For a fresh local PBIP with configured paths: python -m scripts.configure_powerbi")
    print("Launch the public demo: python -m streamlit run streamlit_public.py")
    print("Pending native checks: Excel recalculation and full Power BI Desktop refresh and interaction validation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
