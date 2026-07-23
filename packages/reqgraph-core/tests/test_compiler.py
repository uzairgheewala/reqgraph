from reqgraph.common import ArtifactStatus
from reqgraph.compiler import compile_program


def test_compile_and_normalize(simple_program_data):
    nested = dict(simple_program_data)
    nested["root"] = {
        "kind": "all_of",
        "node_id": "outer",
        "children": [simple_program_data["root"]],
    }
    result = compile_program(nested)
    assert result.status == ArtifactStatus.VALID
    assert result.normalized_program is not None
    assert result.normalized_program.root.node_id == "outer"
    assert len(result.normalized_program.root.children) == 2
    assert result.semantic_fingerprint


def test_unknown_group_is_diagnostic(simple_program_data):
    data = dict(simple_program_data)
    data["root"] = {"kind": "course_group", "node_id": "group-node", "group_id": "missing"}
    result = compile_program(data)
    assert result.status == ArtifactStatus.INVALID
    assert any(d.code == "REQ-E002" for d in result.diagnostics)
