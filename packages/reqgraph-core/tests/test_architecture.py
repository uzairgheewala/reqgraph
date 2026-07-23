from pathlib import Path


def test_core_has_no_framework_imports():
    root = Path(__file__).resolve().parents[1] / "src" / "reqgraph"
    forbidden = ("import django", "from django", "import flask", "from flask", "import fastapi", "from fastapi")
    offenders = []
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        if any(token in text for token in forbidden):
            offenders.append(path.name)
    assert offenders == []
