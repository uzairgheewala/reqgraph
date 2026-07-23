from reqgraph.canonical import canonical_json, semantic_fingerprint


def test_canonical_order_is_stable():
    left = {"b": [2, 1], "a": {"z": 2, "y": 1}}
    right = {"a": {"y": 1, "z": 2}, "b": [2, 1]}
    assert canonical_json(left) == canonical_json(right)
    assert semantic_fingerprint(left) == semantic_fingerprint(right)
