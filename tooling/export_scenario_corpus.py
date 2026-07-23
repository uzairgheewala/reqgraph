from pathlib import Path

from reqgraph_scenarios.corpus import export_builtin_corpus

root = Path(__file__).resolve().parents[1] / "examples" / "scenarios" / "corpus"
for target in export_builtin_corpus(root):
    print(target)
