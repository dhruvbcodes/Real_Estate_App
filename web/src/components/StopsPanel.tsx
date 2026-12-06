import { area, lead, number } from '../format'
import type { LimitKind, RegimeId, Result } from '../types'

const ROWS: { kind: LimitKind; key: 'far_m2' | 'space_m2' | 'open_space_m2' | 'cap_m2'; label: string }[] = [
  { kind: 'far', key: 'far_m2', label: 'Floor area ratio' },
  { kind: 'setbacks_height', key: 'space_m2', label: 'Setbacks and height' },
  { kind: 'open_space', key: 'open_space_m2', label: 'With open ground kept' },
  { kind: 'regime_cap', key: 'cap_m2', label: 'Size ceiling on this path' },
]

export const REGIME_NAMES: Record<RegimeId, string> = { ordinary: 'Below 23 m and 10,000 m²', high_large: 'Tall or very large' }

/** Four ceilings drawn to one scale; the shortest bar is what stops you. */
export function StopsPanel({ result }: { result: Result }) {
  const b = result.binding
  if (!b) return null
  const scale = Math.max(b.far_m2, b.cap_m2) * 1.15
  const [first, rest] = lead(b.text)
  return (
    <section className="stops">
      <h2>What stops you</h2>
      <p className="headline" data-testid="headline"><strong>{first}</strong>{rest && <span> {rest}</span>}</p>
      <dl className="bars">
        {ROWS.filter((r) => r.kind !== 'regime_cap' || b.limit === 'regime_cap' || b.cap_m2 < b.far_m2 - 0.5).map((r) => {
          const value = b[r.key]
          const binds = r.kind === b.limit
          return (
            <div key={r.key} className={binds ? 'binds' : ''}>
              <dt>{r.label}{binds && <strong> stops you</strong>}</dt>
              <dd>
                <span className="track"><span style={{ transform: `scaleX(${Math.min(1, value / scale)})` }} className={value > scale ? 'over' : ''} /></span>
                <span className="value" data-testid={`limit-${r.kind}`}>{area(value)}</span>
              </dd>
            </div>
          )
        })}
      </dl>
      <p className="note">
        Floor area ceilings for the path “{REGIME_NAMES[b.regime]}”. Each is an upper bound.
        {b.best_design_m2 > 0 && <> Largest design actually fitted: <strong data-testid="best">{area(b.best_design_m2)}</strong>.</>}
      </p>
      {result.what_if.length > 0 && (
        <ul className="whatif">
          {result.what_if.map((w) => (
            <li key={w.label}>
              <span>{w.label}</span>
              <span className={w.delta_m2 > 0.5 ? 'up' : w.delta_m2 < -0.5 ? 'down' : ''}>
                {Math.abs(w.delta_m2) <= 0.5 ? 'no change' : `${w.delta_m2 > 0 ? '+' : '−'}${number(Math.abs(w.delta_m2))} m²`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
