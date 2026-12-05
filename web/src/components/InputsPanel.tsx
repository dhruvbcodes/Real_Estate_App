import { useEffect, useState } from 'react'
import { number } from '../format'
import type { DrawMode } from '../map/draw'
import type { BuildingType, Frontage, RoadCandidate } from '../types'

export interface Sample { id: string; label: string; plot: { type: 'Polygon'; coordinates: number[][][] }; building_type: BuildingType }

interface Props {
  hasPlot: boolean
  areaM2: number | null
  mode: DrawMode
  onMode: (mode: DrawMode) => void
  onClear: () => void
  samples: Sample[]
  onSample: (sample: Sample) => void
  onPaste: (text: string) => string | null
  buildingType: BuildingType
  onBuildingType: (type: BuildingType) => void
  floorHeight: number
  onFloorHeight: (height: number) => void
  roads: RoadCandidate[]
  roadsLoading: boolean
  roadsError?: string
  frontages: Frontage[]
  onWidth: (index: number, width: number | null) => void
  onRemoveRoad: (index: number) => void
  onUseRoad: (road: RoadCandidate) => void
  assumptions: string[]
}

/** A number box that lets people type freely and reports only usable values. */
function NumberBox({ value, onValue, min, max, label }: { value: number | null; onValue: (v: number | null) => void; min: number; max: number; label: string }) {
  const [text, setText] = useState(value === null ? '' : String(value))
  useEffect(() => {
    setText((now) => (Number(now) === value && now !== '' ? now : value === null ? '' : String(value)))
  }, [value])
  const parsed = Number(text)
  const wrong = text !== '' && !(Number.isFinite(parsed) && parsed >= min && parsed <= max)
  return (
    <span className="numberbox">
      <input
        aria-label={label} inputMode="decimal" value={text} aria-invalid={wrong} placeholder="enter"
        onChange={(e) => {
          setText(e.target.value)
          const v = Number(e.target.value)
          if (e.target.value === '') onValue(null)
          else if (Number.isFinite(v) && v >= min && v <= max) onValue(v)
        }}
      />
      <span>m</span>
      {wrong && <em role="alert">Use {min} to {max}.</em>}
    </span>
  )
}

export function InputsPanel(p: Props) {
  const [pasted, setPasted] = useState('')
  const [pasteError, setPasteError] = useState<string | null>(null)
  const used = new Set(p.frontages.map((f) => f.road_id))
  const others = p.roads.filter((r) => !used.has(r.road_id))
  const roadOf = (id: string | null) => p.roads.find((r) => r.road_id === id)

  return (
    <aside className="panel inputs" aria-label="Your plot">
      <header>
        <h1>What can this plot hold?</h1>
        <p>Early study for condominiums and offices in Bangkok zone ย.9, around Huai Khwang.</p>
      </header>

      <section>
        <h2>Plot {p.areaM2 !== null && <span className="figure">{number(p.areaM2)} m²</span>}</h2>
        <div className="row">
          <button onClick={() => p.onMode(p.mode === 'draw' ? 'view' : 'draw')} aria-pressed={p.mode === 'draw'}>
            {p.mode === 'draw' ? 'Cancel drawing' : 'Draw new plot'}
          </button>
          <button onClick={() => p.onMode(p.mode === 'edit' ? 'view' : 'edit')} aria-pressed={p.mode === 'edit'} disabled={!p.hasPlot}>
            {p.mode === 'edit' ? 'Done editing' : 'Edit corners'}
          </button>
          <button onClick={p.onClear} disabled={!p.hasPlot}>Clear</button>
        </div>
        {p.mode === 'draw' && <p className="hint">Click each corner. Click the first corner again, or press Enter, to finish.</p>}
        {p.mode === 'edit' && <p className="hint">Drag a corner to move it. Drag a middle dot to add one. Right-click a corner to delete it.</p>}
        <div className="samples">
          <span>Or try a sample:</span>
          {p.samples.map((s) => <button key={s.id} className="plain" onClick={() => p.onSample(s)}>{s.label}</button>)}
        </div>
        <details>
          <summary>Paste coordinates</summary>
          <textarea aria-label="GeoJSON polygon" rows={4} value={pasted} onChange={(e) => setPasted(e.target.value)}
            placeholder='{"type":"Polygon","coordinates":[[[100.574,13.7785], …]]}' />
          <button onClick={() => setPasteError(p.onPaste(pasted))}>Use these coordinates</button>
          {pasteError && <p className="error" role="alert">{pasteError}</p>}
        </details>
      </section>

      <section>
        <h2>Building</h2>
        <div className="segmented" role="group" aria-label="Building type">
          {(['condo', 'office'] as const).map((t) => (
            <button key={t} aria-pressed={p.buildingType === t} onClick={() => p.onBuildingType(t)}>
              {t === 'condo' ? 'Condominium' : 'Office'}
            </button>
          ))}
        </div>
        <label className="line">Floor to floor
          <NumberBox label="Floor to floor height" value={p.floorHeight} min={2.4} max={6} onValue={(v) => v !== null && p.onFloorHeight(v)} />
        </label>
      </section>

      <section>
        <h2>Road frontage</h2>
        {!p.hasPlot && <p className="hint">Draw a plot first.</p>}
        {p.roadsLoading && <p className="hint">Looking for roads beside the plot…</p>}
        {p.roadsError && <p className="error" role="alert">{p.roadsError}</p>}
        {p.hasPlot && !p.roadsLoading && p.frontages.length === 0 && (
          <p className="hint">No road chosen. Click the plot side that touches a road.</p>
        )}
        {p.frontages.map((f, i) => {
          const road = roadOf(f.road_id)
          return (
            <div className="road" key={`${f.road_id}-${f.edge_indexes.join('.')}`}>
              <div>
                <strong lang="th">{road?.name ?? 'Road you marked'}</strong>
                <button className="plain" onClick={() => p.onRemoveRoad(i)}>Remove</button>
              </div>
              <p>Plot side {f.edge_indexes.map((e) => e + 1).join(', ')}</p>
              <label className="line">Right-of-way
                <NumberBox label={`Road width for side ${f.edge_indexes.map((e) => e + 1).join(', ')}`} value={f.width_m} min={0.5} max={200} onValue={(v) => p.onWidth(i, v)} />
              </label>
              <p className="source">
                {road && road.width_m === f.width_m && f.width_m !== null ? 'From city data' : f.width_m === null ? 'The city data has no width for this road' : 'Entered by you'}
                {road && road.width_m !== null && road.width_m !== f.width_m && (
                  <button className="plain" onClick={() => p.onWidth(i, road.width_m)}>Use city value {road.width_m} m</button>
                )}
              </p>
            </div>
          )
        })}
        {others.length > 0 && (
          <details>
            <summary>Other road records nearby ({others.length})</summary>
            {others.map((r) => (
              <button key={r.road_id} className="plain block" onClick={() => p.onUseRoad(r)}>
                <span lang="th">{r.name ?? 'Unnamed road'}</span>, {r.width_m === null ? 'width unknown' : `${r.width_m} m`}, side {r.suggested_edges.map((e) => e + 1).join(', ')}
              </button>
            ))}
          </details>
        )}
        <p className="hint">Click any plot side on the map to mark or unmark it as road.</p>
      </section>

      {p.assumptions.length > 0 && (
        <section>
          <details>
            <summary>Assumptions behind the numbers</summary>
            <ul>{p.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          </details>
        </section>
      )}
    </aside>
  )
}
