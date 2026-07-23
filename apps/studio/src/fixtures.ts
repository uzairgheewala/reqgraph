export const defaultProgram = `schema_version: requirement-program.v1
program_id: demo:major-minor-audit
version: "2026"
title: Multidimensional Major and Minor Audit
catalog_id: catalog:2026
effective_interval:
  valid_from: 2026-01-01
  valid_until: 2026-12-31
courses:
  - course_id: DEMO:CSE:151B
    version: "2026"
    title: Deep Learning
    subject: CSE
    number: 151B
    units: 4
    level: 151
    tags: [upper_division, ml]
root:
  kind: all_of
  node_id: degree-root
  label: Degree requirements
  children:
    - kind: exact_course
      node_id: major-core
      label: Machine-learning core
      scope_id: major
      course_id: DEMO:CSE:151B
      constraints:
        minimum_grade: C-
    - kind: course_selector
      node_id: minor-elective
      label: Minor upper-division elective
      scope_id: minor
      required_tags: [upper_division]
    - kind: credit_minimum
      node_id: degree-credits
      label: Degree credits
      scope_id: degree
      credits: 4
    - kind: gpa_minimum
      node_id: major-gpa
      label: Major GPA
      scope_id: major
      minimum_gpa: 3.0
      minimum_graded_credits: 4
    - kind: distinct_count
      node_id: subject-breadth
      label: Subject breadth
      scope_id: degree
      count: 1
      distinct_by: subject
`

export const defaultEvidence = `schema_version: evidence-snapshot.v1
snapshot_id: snapshot:major-minor
version: "1"
student_id: student:demo
observed_at: 2026-07-01T12:00:00Z
items:
  - evidence_id: attempt:flexible
    course_id: DEMO:CSE:151B
    course_version: "2026"
    status: completed
    grade: A
    units_earned: 4
    residency: home
    origin: home
`

export const defaultPolicies = `schema_version: academic-policy-set.v1
policy_id: demo-policy
version: "2026"
repeat_rule: highest_grade
allow_in_progress_provisional: true
overlap_rules:
  - rule_id: major-minor-overlap
    left_scope_id: major
    right_scope_id: minor
    consumption_dimension: exclusive_slot
    mode: prohibited
`

export const defaultExceptions = `schema_version: exception-set.v1
exception_set_id: demo-exceptions
version: "1"
student_id: student:demo
exceptions:
  - kind: sharing_permission
    exception_id: exception:share-cse151b
    evidence_id: attempt:flexible
    left_scope_id: major
    right_scope_id: minor
    approved_by: Department committee
    reason: Approved major/minor overlap
`

export const defaultContext = `schema_version: temporal-context.v1
as_of: 2026-07-01
requested_catalog_id: catalog:2026
requested_program_version: "2026"
`

export const defaultScenario = `schema_version: scenario.v1
scenario_id: ALC-002-studio
version: "1"
title: Alternating-path greedy counterexample
description: A flexible item must be preserved for the narrow requirement.
intent:
  families: [ALC, ELG, OBJ, EXP]
  behaviors_under_test: [alternating_path, greedy_counterexample]
construction:
  mode: kernel
  kernel:
    schema_version: semantic-kernel.v1
    kernel_id: ALC-002-studio
    title: Alternating-path greedy counterexample
    requirements:
      - requirement_id: broad
        demand: 1
        label: Broad elective
      - requirement_id: narrow
        demand: 1
        label: Narrow core
    evidence:
      - evidence_id: flexible
        course_id: course:A-flexible
        label: Flexible evidence
      - evidence_id: broad-only
        course_id: course:Z-broad-only
        label: Broad-only evidence
    eligibility:
      - evidence_id: flexible
        requirement_id: broad
        state: eligible
      - evidence_id: flexible
        requirement_id: narrow
        state: eligible
      - evidence_id: broad-only
        requirement_id: broad
        state: eligible
    root_kind: all_of
query:
  kind: compare_backends
execution_profiles:
  - profile_id: greedy
    backend: greedy
  - profile_id: exhaustive
    backend: exhaustive
  - profile_id: matching
    backend: matching
oracle:
  kinds: [expectation, exhaustive, differential]
  authoritative_backend: exhaustive
  compare_backends: [greedy, exhaustive, matching]
expectations:
  allowed_root_statuses: [satisfied]
  required_assignments:
    - evidence_id: flexible
      requirement_id: narrow
    - evidence_id: broad-only
      requirement_id: broad
  require_valid_solution: true
  require_optimal: true
  require_backend_agreement: false
tags: [builtin, adversarial, alternating-path]
`
