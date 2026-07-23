import type { ExceptionOverlay, PolicyResolution } from '../types'

export function OverlayPanel({ policy, exceptions }: {
  policy?: PolicyResolution
  exceptions?: ExceptionOverlay
}) {
  if (!policy && !exceptions) return <div className="empty-state">Execute with policies or exceptions to inspect effective overlays.</div>
  return <div className="overlay-grid">
    <section><h3>Policy resolution</h3><pre>{JSON.stringify(policy ?? {}, null, 2)}</pre></section>
    <section><h3>Exception overlay</h3><pre>{JSON.stringify(exceptions ?? {}, null, 2)}</pre></section>
  </div>
}
