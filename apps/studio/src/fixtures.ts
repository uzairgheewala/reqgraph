export const defaultProgram = `schema_version: requirement-program.v1
program_id: demo:alternating-path
version: "1"
title: Greedy Allocation Counterexample
courses:
  - course_id: DEMO:CSE:151B
    version: "1"
    title: Deep Learning
    units: 4
    level: 151
    tags: [upper_division, ml]
  - course_id: DEMO:PHIL:174
    version: "1"
    title: Philosophy of Science
    units: 4
    level: 174
    tags: [upper_division]
root:
  kind: all_of
  node_id: degree-root
  label: Degree requirements
  children:
    - kind: course_selector
      node_id: broad-elective
      label: Upper-division elective
      required_tags: [upper_division]
    - kind: course_selector
      node_id: ml-core
      label: Machine-learning core
      required_tags: [ml]
`

export const defaultEvidence = `schema_version: evidence-snapshot.v1
snapshot_id: snapshot:alternating-path
version: "1"
student_id: student:demo
items:
  - evidence_id: attempt:flexible
    course_id: DEMO:CSE:151B
    status: completed
    grade: A
    units_earned: 4
    residency: home
  - evidence_id: attempt:general
    course_id: DEMO:PHIL:174
    status: completed
    grade: A-
    units_earned: 4
    residency: home
`

export const defaultPolicies = `schema_version: evidence-policy-set.v1
policy_id: demo-policy
version: "1"
repeat_rule: highest_grade
allow_in_progress_provisional: true
`
