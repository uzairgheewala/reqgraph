import type { Edge, Node } from '@xyflow/react'
import type { Evaluation, RequirementNode } from './types'

function visit(node: RequirementNode, depth: number, order: { value: number }, nodes: Node[], edges: Edge[]) {
  const y = order.value++ * 105
  nodes.push({
    id: `req:${node.node_id}`,
    position: { x: depth * 280, y },
    data: { label: `${node.label ?? node.node_id}\n${node.kind}` },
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

export function buildGraph(evaluation?: Evaluation): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = []
  const edges: Edge[] = []
  const program = evaluation?.compilation.normalized_program
  if (!program) return { nodes, edges }
  visit(program.root, 1, { value: 0 }, nodes, edges)

  const evidence = evaluation?.eligibility_graph?.evidence ?? []
  evidence.forEach((item, index) => nodes.push({
    id: `ev:${item.canonical_id}`,
    position: { x: 0, y: index * 115 },
    data: { label: `${item.course_id}\n${item.grade ?? item.status}` },
    className: 'evidence-node'
  }))
  for (const edge of evaluation?.eligibility_graph?.edges ?? []) {
    edges.push({
      id: `elig:${edge.evidence_id}:${edge.requirement_id}`,
      source: `ev:${edge.evidence_id}`,
      target: `req:${edge.requirement_id}`,
      label: edge.state,
      className: `eligibility-edge state-${edge.state}`,
      animated: edge.state === 'unknown'
    })
  }
  return { nodes, edges }
}
