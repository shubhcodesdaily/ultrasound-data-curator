import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_docs_reference_existing_tests():
    text = (ROOT / "docs" / "traceability.md").read_text()
    named = set(re.findall(r"`(test_[a-z0-9_]+)`", text))
    available = set()
    for f in (ROOT / "tests").glob("test_*.py"):
        available |= set(re.findall(r"^def (test_[a-z0-9_]+)", f.read_text(), re.M))
    assert named, "traceability.md references no tests"
    assert named <= available, f"missing tests: {sorted(named - available)}"
