# Extending ReqGraph

A new semantic primitive must update the complete closure of the system:

1. typed requirement or policy model;
2. structural and semantic compiler validation;
3. normalization and canonical serialization;
4. capability extraction;
5. eligibility or problem construction;
6. every supporting solver backend or explicit unsupported assessment;
7. independent validation;
8. native explanation facts;
9. public JSON Schema;
10. scenario family coverage, generators, transformations, and bounded oracles where applicable;
11. compatibility and migration documentation.

Avoid a generic executable-expression escape hatch. When semantics cannot be represented faithfully by the existing algebra, introduce a deliberate typed primitive and declare its backend support.
