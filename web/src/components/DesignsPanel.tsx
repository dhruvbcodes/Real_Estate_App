import { area, metres, number } from '../format'
import type { Design, Result } from '../types'
import { Checklist } from './Checklist'

interface Props { result: Result; selected: Design | undefined; onSelect: (id: string) => void }

export function DesignsPanel({ result, selected, onSelect }: Props) {
  const unknown = selected?.checks.filter((c) => c.status === 'UNKNOWN').length ?? 0
  return (
    <section className="designs">
      <h2>Designs that fit</h2>
      {result.designs.length === 0 && <p className="error">No design passes every checked rule on this plot.</p>}
      {result.designs.length === 1 && <p className="note">Only one distinct design fits.</p>}
      <div className="tabs" role="tablist">
        {result.designs.map((d) => (
          <button key={d.id} role="tab" aria-selected={d.id === selected?.id} onClick={() => onSelect(d.id)} data-testid={`design-${d.id}`}>
            <span>{d.label}</span>
            <small>{area(d.gfa_m2)}</small>
          </button>
        ))}
      </div>
      {selected && (
        <>
          <dl className="facts">
            <div><dt>Floors</dt><dd>{selected.floors}</dd></div>
            <div><dt>Height</dt><dd>{metres(selected.height_m)}</dd></div>
            <div><dt>Floor area</dt><dd>{area(selected.gfa_m2)}</dd></div>
            <div><dt>Ratio</dt><dd>{number(selected.far, 2)} : 1</dd></div>
            <div><dt>Ground covered</dt><dd>{area(selected.footprint_m2)}</dd></div>
            <div><dt>Open ground</dt><dd>{area(selected.open_space_m2)}</dd></div>
          </dl>
          <p className="note">Passes every rule that was checked. {unknown} {unknown === 1 ? 'item is' : 'items are'} not checked.</p>
          <Checklist checks={selected.checks} rules={result.rules} />
        </>
      )}
      {result.attempts.length > 0 && (
        <details>
          <summary>Forms that did not work ({result.attempts.length})</summary>
          <ul>{result.attempts.map((a) => <li key={a.id}><strong>{a.id.replaceAll('_', ' ')}:</strong> {a.reason}</li>)}</ul>
        </details>
      )}
    </section>
  )
}
