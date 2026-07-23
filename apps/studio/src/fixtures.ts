export const defaultProgram = `schema_version: requirement-program.v1
program_id: demo:data-science-bs
version: "1"
title: Data Science BS Demo
courses:
  - course_id: DEMO:DSC:180A
    version: "1"
    title: Capstone A
    units: 4
    level: 180
    tags: [upper_division, capstone]
  - course_id: DEMO:DSC:180B
    version: "1"
    title: Capstone B
    units: 4
    level: 180
    tags: [upper_division, capstone]
  - course_id: DEMO:CSE:151B
    version: "1"
    title: Deep Learning
    units: 4
    level: 151
    tags: [upper_division, ml]
groups:
  - group_id: ds-capstone
    course_ids: [DEMO:DSC:180A, DEMO:DSC:180B]
root:
  kind: all_of
  node_id: degree-root
  label: Degree requirements
  children:
    - kind: exact_course
      node_id: capstone-a
      label: Complete Capstone A
      course_id: DEMO:DSC:180A
      constraints:
        minimum_grade: C-
    - kind: exact_course
      node_id: capstone-b
      label: Complete Capstone B
      course_id: DEMO:DSC:180B
      constraints:
        minimum_grade: C-
    - kind: credit_minimum
      node_id: upper-division-credits
      label: Upper-division credits
      credits: 8
      selector:
        kind: course_selector
        node_id: upper-division-selector
        required_tags: [upper_division]
`

export const defaultEvidence = `schema_version: evidence-snapshot.v1
snapshot_id: snapshot:demo
version: "1"
student_id: student:demo
items:
  - evidence_id: attempt:180A
    course_id: DEMO:DSC:180A
    status: completed
    grade: A-
    units_earned: 4
    residency: home
  - evidence_id: attempt:180B
    course_id: DEMO:DSC:180B
    status: completed
    grade: B+
    units_earned: 4
    residency: home
  - evidence_id: attempt:151B
    course_id: DEMO:CSE:151B
    status: in_progress
    units_earned: 4
    residency: home
`

export const defaultPolicies = `schema_version: evidence-policy-set.v1
policy_id: demo-policy
version: "1"
repeat_rule: highest_grade
allow_in_progress_provisional: true
`
