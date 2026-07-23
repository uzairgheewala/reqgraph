# Architectural Boundaries

1. `reqgraph-core` contains semantic values and pure transformations only.
2. Django may depend on core; core may not import Django.
3. Studio consumes versioned JSON artifacts; it does not reimplement compilation or evaluation.
4. Raw evidence and canonical evidence remain distinct.
5. Eligibility and allocation remain distinct. Milestone A implements eligibility only.
6. Human-readable explanations are projections of structured facts.
7. Invalid, unsupported, indeterminate, and resource-limited states must never be collapsed.
