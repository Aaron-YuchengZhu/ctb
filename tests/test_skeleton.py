"""Phase 0 (P0-1) skeleton checks. No business logic, no Excel assertions here."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent

DIRS = [
    "core", "modules", "interfaces/workbuddy", "interfaces/manual",
    "tests", "tests/fixtures", "config", "output", "docs",
]
DOCS = [
    "PROJECT_CHARTER.md", "DEVELOPMENT_CONSTRAINTS.md", "ARCHITECTURE.md",
    "API_CONTRACTS.md", "ACCEPTANCE_CRITERIA.md", "PROJECT_PROGRESS.md",
    "DECISIONS_NEEDED.md",
]


def test_directory_skeleton_exists():
    for rel in DIRS:
        assert (ROOT / rel).is_dir(), f"missing directory: {rel}"
    for rel in ["core", "modules", "interfaces/workbuddy", "interfaces/manual", "config", "output"]:
        assert (ROOT / rel / ".gitkeep").is_file(), f"missing .gitkeep: {rel}"


def test_requirements_pinned_exactly():
    lines = [ln.strip() for ln in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith("#")]
    assert lines, "requirements.txt is empty"
    assert set(lines) == {"openpyxl==3.1.5", "PyYAML==6.0.2", "pytest==8.3.4"}
    for ln in lines:
        assert re.search(r"==\d+\.\d+\.\d+$", ln), f"not an exact version pin: {ln}"
        assert ">=" not in ln and "<=" not in ln and "~=" not in ln


def test_readme_exists_and_nonempty():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Demand Roll Forward" in text
    for token in ["data_only=False", "Demand", "output/processed", "Python 3.11"]:
        assert token in text, f"README missing: {token}"


def test_governance_docs_present_nonempty():
    for doc in DOCS:
        p = ROOT / "docs" / doc
        assert p.is_file() and p.stat().st_size > 0, f"missing/empty doc: {doc}"


def test_desensitized_fixtures_present():
    fix = ROOT / "tests" / "fixtures"
    for name in ["input_sample.xlsx", "ctb_sample.xlsx", "README.md"]:
        p = fix / name
        assert p.is_file() and p.stat().st_size > 0, f"missing/empty fixture: {name}"
