import type { Result } from '../types'

export function RulesPanel({ result }: { result: Result }) {
  const road = result.setbacks.filter((s) => s.kind === 'road')
  return (
    <section>
      {road.length > 0 && (
        <details>
          <summary>Setbacks on this plot</summary>
          <table>
            <thead><tr><th>Side</th><th>Up to 9 m high</th><th>Above 9 m</th><th>Tall or very large</th></tr></thead>
            <tbody>
              {result.setbacks.map((s) => (
                <tr key={s.edge_index}>
                  <td>{s.edge_index + 1} {s.kind}</td>
                  <td>{+s.ordinary_low_m.toFixed(2)} m</td><td>{+s.ordinary_high_m.toFixed(2)} m</td><td>{+s.high_large_m.toFixed(2)} m</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">Road sides also step back with height: half the floor’s height, less the road width.</p>
        </details>
      )}
      <details>
        <summary>Rules used and not used ({result.rules.length})</summary>
        <ul className="rules">
          {result.rules.map((r) => (
            <li key={r.id}>
              <p>{r.label}{r.verified && r.value !== null ? `: ${r.value} ${r.unit ?? ''}` : ''}{!r.verified && <strong> (not applied)</strong>}</p>
              <span className="why">{r.notes}</span>
              {r.source_url ? <a href={r.source_url} target="_blank" rel="noreferrer">{r.document}, {r.clause}</a> : <span className="why">{[r.document, r.clause].filter(Boolean).join(', ')}</span>}
            </li>
          ))}
        </ul>
      </details>
    </section>
  )
}
