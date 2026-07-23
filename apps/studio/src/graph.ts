import type { Edge, Node } from '@xyflow/react'
import type { Assignment, Compilation, EligibilityGraph, RequirementNode } from './types'

function visit(node: RequirementNode, depth: number, order: { value: number }, nodes: Node[], edges: Edge[]) {
  const y = order.value++ * 118
  const scope = node.scope_id && node.scope_id !== 'program' ? ` · ${node.scope_id}` : ''
  const dimension = node.consumption_dimension && !['exclusive_slot', 'composite'].includes(node.consumption_dimension)
    ? `\n${node.consumption_dimension}` : ''
  nodes.push({
    id: `req:${node.node_id}`,
    position: { x: depth * 300, y },
    data: { label: `${node.label ?? node.node_id}\n${node.kind}${scope}${dimension}`, semantic: node },
    className: `requirement-node kind-${node.kind}`
  })
  for (const child of node.children ?? []) {
    visit(child, depth + 1, order, nodes, edges)
    edges.push({ id: `tree:${node.node_id}:${child.node_id}`, source: `req:${node.node_id}`, target: `req:${child.node_id}`, type: 'smoothstep' })
  }
  if (node.selector) {
    visit(node.selector, depth + 1, order, nodes, edges)
    edges.push({ id: `selector:${node.node_id}:${node.selector.node_id}`, source: `req:${node.node_id}`, target: `req:${node.selector.node_id}`, label: 'selector', type: 'smoothstep' })
  }
}

export function buildGraph(
  compilation?: Compilation,
  eligibility?: EligibilityGraph,
  assignments: Assignment[] = []
): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = []
  const edges: Edge[] = []
  const program = compilation?.normalized_program
  if (!program) return { nodes, edges }
  visit(program.root, 1, { value: 0 }, nodes, edges)

  const selected = new Set(assignments.map(item => `${item.evidence_id}::${item.requirement_id}`))
  const evidence = eligibility?.evidence ?? []
  evidence.forEach((item, index) => nodes.push({
    id: `ev:${item.canonical_id}`,
    position: { x: 0, y: index * 130 },
    data: { label: `${item.course_id}\n${item.grade ?? item.status} · ${item.origin ?? 'home'}`, semantic: item },
    className: 'evidence-node'
  }))
  for (const edge of eligibility?.edges ?? []) {
    const assigned = selected.has(`${edge.evidence_id}::${edge.requirement_id}`)
    const exception = (edge.exception_refs?.length ?? 0) > 0
    edges.push({
      id: `elig:${edge.evidence_id}:${edge.requirement_id}`,
      source: `ev:${edge.evidence_id}`,
      target: `req:${edge.requirement_id}`,
      label: assigned ? (exception ? 'assigned · exception' : 'assigned') : exception ? `${edge.state} · exception` : edge.state,
      className: assigned ? `allocation-edge ${exception ? 'exception-edge' : ''}` : `eligibility-edge state-${edge.state} ${exception ? 'exception-edge' : ''}`,
      animated: assigned || edge.state === 'unknown' || exception,
      zIndex: assigned ? 10 : exception ? 5 : 1
    })
  }
  return { nodes, edges }
}
