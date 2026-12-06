import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { analyze, fetchAhead, getRoads, preselected, questionFor } from './api'
import { DesignsPanel } from './components/DesignsPanel'
import { InputsPanel, type Sample } from './components/InputsPanel'
import { RulesPanel } from './components/RulesPanel'
import { REGIME_NAMES, StopsPanel } from './components/StopsPanel'
import { createLatest, type LatestState } from './latest'
import type { DrawMode } from './map/draw'
import { MapView } from './map/MapView'
import { cleanRing, parsePlotText, polygonOf, ringAreaM2, type Ring } from './plot'
import type { AnalyzeRequest, BuildingType, Frontage, RegimeId, Result, RoadCandidate, RoadsReply } from './types'

type Keyed<T> = { key: string; value: T }
const EMPTY = { stale: false }
const SLOW_AFTER_MS = 4000

function useLatest<I, O>(run: (input: I, signal: AbortSignal) => Promise<O>) {
  const [state, setState] = useState<LatestState<O>>(EMPTY)
  const runner = useRef<ReturnType<typeof createLatest<I, O>> | null>(null)
  runner.current ??= createLatest<I, O>(run, setState)
  useEffect(() => () => runner.current?.dispose(), [])
  return [state, runner.current] as const
}

const MESSAGES: Record<Exclude<Result['status'], 'ok'>, string> = {
  unsupported_zone: 'This plot is not fully inside zone ย.9-5 (the dashed outline). Only that zone is covered.',
  needs_frontage: 'Click the plot side that touches a road. Without a road nothing can be worked out.',
  needs_road_width: 'Enter the width of the road. Without it the setbacks and the height limit are unknown.',
}

export default function App() {
  const [ring, setRing] = useState<Ring | null>(null)
  const [mode, setMode] = useState<DrawMode>('view')
  const [focus, setFocus] = useState(0)
  const [buildingType, setBuildingType] = useState<BuildingType>('condo')
  const [floorHeight, setFloorHeight] = useState(3)
  const [chosen, setChosen] = useState<Keyed<Frontage[]>>({ key: '', value: [] })
  const [samples, setSamples] = useState<Sample[]>([])
  const [designId, setDesignId] = useState<string>('')
  const [regimeId, setRegimeId] = useState<RegimeId | null>(null)
  const [showSpace, setShowSpace] = useState(true)
  const [showExisting, setShowExisting] = useState(false)
  const [flat, setFlat] = useState(false)
  const [onPlot, setOnPlot] = useState(0)

  const [roadState, roadRunner] = useLatest<Keyed<Ring>, Keyed<RoadsReply>>(
    async ({ key, value }, signal) => ({ key, value: await getRoads(polygonOf(value), signal) }),
  )
  const [analysis, analysisRunner] = useLatest<Keyed<AnalyzeRequest>, Keyed<{ result: Result; floorHeight: number }>>(
    async ({ key, value }, signal) => ({ key, value: { result: await analyze(value, signal), floorHeight: value.floor_height_m } }),
  )

  const key = ring ? JSON.stringify(ring) : ''
  const roads = roadState.data?.key === key ? roadState.data.value.roads : []
  const roadsReady = key !== '' && chosen.key === key
  const frontages = useMemo(() => (roadsReady ? chosen.value : []), [roadsReady, chosen])

  const showPlot = useCallback((next: Ring | null, move: boolean) => {
    setRing(next)
    if (move) setFocus((n) => n + 1)
  }, [])

  const loadSample = useCallback((s: Sample) => {
    setMode('view')
    setBuildingType(s.building_type)
    showPlot(cleanRing(s.plot.coordinates[0]), true)
  }, [showPlot])

  useEffect(() => {
    fetch('/data/demo_plots.json')
      .then((r) => (r.ok ? r.json() : []))
      .then((list: Sample[]) => {
        setSamples(list)
        const first = list.find((s) => s.id === 'medium') ?? list[0]
        if (first) loadSample(first)
      })
      .catch(() => setSamples([]))
  }, [loadSample])

  // A new plot shape: its edge numbers mean something new, so frontages start again.
  useEffect(() => {
    setRegimeId(null)
    if (!ring) {
      roadRunner.reset()
      analysisRunner.reset()
      return
    }
    roadRunner.submit({ key, value: ring })
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const reply = roadState.data
    if (!reply || reply.key !== key || chosen.key === key) return
    setChosen({ key, value: preselected(reply.value.roads) })
  }, [roadState.data, key, chosen.key])

  useEffect(() => {
    if (!ring || !roadsReady) return
    analysisRunner.submit({ key, value: questionFor(ring, buildingType, chosen.value, floorHeight) })
  }, [chosen, buildingType, floorHeight, roadsReady]) // eslint-disable-line react-hooks/exhaustive-deps

  // Once the first answer is on screen, ask for the other samples too.
  const askedAhead = useRef(false)
  useEffect(() => {
    if (askedAhead.current || !analysis.data || !samples.length) return
    askedAhead.current = true
    void fetchAhead(samples.map((s) => ({ ring: cleanRing(s.plot.coordinates[0]), building_type: s.building_type })), floorHeight)
  }, [analysis.data, samples, floorHeight])

  const update = (change: (list: Frontage[]) => Frontage[]) => {
    if (ring) setChosen((now) => ({ key, value: change(now.key === key ? now.value : []) }))
  }

  const chooseRoad = (road: RoadCandidate) => update((list) => [
    ...list.map((f) => ({ ...f, edge_indexes: f.edge_indexes.filter((e) => !road.suggested_edges.includes(e)) })).filter((f) => f.edge_indexes.length),
    { road_id: road.road_id, edge_indexes: road.suggested_edges, width_m: road.width_m },
  ])

  const toggleEdge = (index: number) => update((list) => {
    if (list.some((f) => f.edge_indexes.includes(index))) {
      return list.map((f) => ({ ...f, edge_indexes: f.edge_indexes.filter((e) => e !== index) })).filter((f) => f.edge_indexes.length)
    }
    const road = roads.filter((r) => r.suggested_edges.includes(index)).sort((a, b) => Number(b.preselected) - Number(a.preselected))[0]
    const same = road && list.find((f) => f.road_id === road.road_id)
    if (same) return list.map((f) => (f === same ? { ...f, edge_indexes: [...f.edge_indexes, index].sort((a, b) => a - b) } : f))
    return [...list, { road_id: road?.road_id ?? null, edge_indexes: [index], width_m: road?.width_m ?? null }]
  })

  const result = ring ? analysis.data?.value.result : undefined
  const stale = !!ring && (analysis.stale || !roadsReady || mode !== 'view')
  const ok = result?.status === 'ok' ? result : undefined
  const design = ok?.designs.find((d) => d.id === designId) ?? ok?.designs[0]
  const regime = ok?.regimes.find((r) => r.id === (regimeId ?? design?.regime))
  // Volumes belong to one plot outline: never draw them over a different one.
  const current = analysis.data?.key === key
  const front = useMemo(() => new Set(frontages.flatMap((f) => f.edge_indexes)), [frontages])
  const error = analysis.error
  const loading = !!ring && !error && !roadState.error && (analysis.stale || !roadsReady || !result)

  const waitingFor = loading ? JSON.stringify([key, chosen.value, buildingType, floorHeight]) : ''
  const [slowFor, setSlowFor] = useState('')
  useEffect(() => {
    if (!waitingFor) return
    const timer = setTimeout(() => setSlowFor(waitingFor), SLOW_AFTER_MS)
    return () => clearTimeout(timer)
  }, [waitingFor])
  const slow = waitingFor !== '' && slowFor === waitingFor

  return (
    <main className="layout">
      <InputsPanel
        hasPlot={!!ring} rejected={!!ring && !!roadState.error}
        areaM2={ring && !roadState.error ? (result && !stale ? result.plot_area_m2 : ringAreaM2(ring)) : null}
        mode={mode} onMode={setMode} onClear={() => { setMode('view'); showPlot(null, false) }}
        samples={samples} onSample={loadSample}
        onPaste={(text) => {
          try {
            setMode('view')
            showPlot(cleanRing(parsePlotText(text).coordinates[0]), true)
            return null
          } catch (e) {
            return (e as Error).message
          }
        }}
        buildingType={buildingType} onBuildingType={setBuildingType}
        floorHeight={floorHeight} onFloorHeight={setFloorHeight}
        roads={roads} roadsLoading={!!ring && !roadsReady && !roadState.error} frontages={frontages}
        onWidth={(i, w) => update((list) => list.map((f, n) => (n === i ? { ...f, width_m: w } : f)))}
        onRemoveRoad={(i) => update((list) => list.filter((_, n) => n !== i))}
        onUseRoad={chooseRoad}
        assumptions={result?.assumptions ?? []}
      />

      <section className="stage">
        <MapView
          ring={ring} mode={mode}
          onRing={(next, finished) => { showPlot(next, false); if (finished) setMode('view') }}
          front={front} onToggleEdge={toggleEdge}
          regime={current ? regime : undefined} design={current ? design : undefined} floorHeight={analysis.data?.value.floorHeight ?? floorHeight}
          showSpace={showSpace} showExisting={showExisting} flat={flat} stale={stale} focus={focus} onHidden={setOnPlot}
        />
        <div className="toolbar">
          <div className="segmented" role="group" aria-label="View">
            <button aria-pressed={!flat} onClick={() => setFlat(false)}>3D</button>
            <button aria-pressed={flat} onClick={() => setFlat(true)}>Plan</button>
          </div>
          <label><input type="checkbox" checked={showSpace} onChange={(e) => setShowSpace(e.target.checked)} /> Allowed space</label>
          {onPlot > 0 && (
            <label><input type="checkbox" checked={showExisting} onChange={(e) => setShowExisting(e.target.checked)} /> {onPlot} existing {onPlot === 1 ? 'building' : 'buildings'} on the plot</label>
          )}
          {ok && (
            <label>Space for
              <select value={regime?.id} onChange={(e) => setRegimeId(e.target.value as RegimeId)}>
                {ok.regimes.map((r) => <option key={r.id} value={r.id} disabled={!r.allowed}>{REGIME_NAMES[r.id]}{r.allowed ? '' : ' (closed)'}</option>)}
              </select>
            </label>
          )}
        </div>
      </section>

      <aside className="panel results" aria-label="Results" aria-busy={loading} data-drawn={current && design ? design.id : 'none'}>
        {loading && (
          <p className="badge" role="status">
            {slow ? 'Still waiting for the server: a slow connection, or a plot with many corners.' : result ? 'Recalculating.' : 'Working it out…'}
            {result ? ' The figures below are the previous ones.' : ''}
          </p>
        )}
        {error && <p className="error" role="alert">{error}{result ? ' The figures below are the last good ones.' : ''}</p>}
        {ring && roadState.error && (
          <p className="error" role="alert">This plot cannot be analysed: {roadState.error}{result ? ' The figures below belong to the previous plot.' : ''}</p>
        )}
        <div className={stale || error || roadState.error ? 'stale' : ''}>
          {!ring && <p className="empty">Draw your plot on the map, or load a sample, to see what can be built</p>}
          {result && result.status !== 'ok' && <p className="empty" data-testid="status">{MESSAGES[result.status]}</p>}
          {result?.warnings.map((w) => <p key={w} className="warning">{w}</p>)}
          {ok && (
            <>
              <StopsPanel result={ok} />
              <DesignsPanel result={ok} selected={design} onSelect={(id) => { setDesignId(id); setRegimeId(null) }} />
              <RulesPanel result={ok} />
            </>
          )}
        </div>
        <footer>
          An early study, not permit advice. Parking and several other rules are not checked. Confirm with a licensed architect and the district office.
          {result && <span> Rules {result.rules_version}, city data {result.data_version}.</span>}
        </footer>
      </aside>
    </main>
  )
}
