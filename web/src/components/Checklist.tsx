import { number } from '../format'
import type { Check, Rule, Status } from '../types'

const ORDER: Record<Status, number> = { FAIL: 0, PASS: 1, UNKNOWN: 2, 'N/A': 3 }
const WORDS: Record<Status, string> = { PASS: '✓ Pass', FAIL: '✕ Fail', UNKNOWN: '? Not checked', 'N/A': '– Not needed' }
const CEILINGS = new Set(['far', 'far_high'])

function figures(c: Check) {
  if (c.required === null || c.actual === null) return null
  const unit = c.unit ?? ''
  const show = (v: number) => `${number(v, unit === 'm' ? 2 : 0)} ${unit}`
  return <span className="figures">{CEILINGS.has(c.id) ? 'at most' : 'at least'} {show(c.required)}, design has {show(c.actual)}</span>
}

export function Checklist({ checks, rules }: { checks: Check[]; rules: Rule[] }) {
  const byId = new Map(rules.map((r) => [r.id, r]))
  return (
    <ul className="checklist">
      {[...checks].sort((a, b) => ORDER[a.status] - ORDER[b.status]).map((c) => {
        const rule = byId.get(c.rule_id)
        return (
          <li key={c.id} className={`s-${c.status.replace('/', '')}`} data-check={c.id}>
            <span className="status">{WORDS[c.status]}</span>
            <div>
              <p>{c.label}</p>
              {figures(c)}
              {c.note && <span className="why">{c.note}</span>}
              {rule && rule.source_url && <a href={rule.source_url} target="_blank" rel="noreferrer">{rule.document}, {rule.clause}</a>}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
