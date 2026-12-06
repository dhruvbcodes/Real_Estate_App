import type { Polygon } from 'geojson'
import { polygonOf, type Ring } from './plot'
import type { AnalyzeRequest, BuildingType, Frontage, Result, RoadCandidate, RoadsReply } from './types'

const KEPT = 40
// Answers already received, by exact question. The server is deterministic, so asking again cannot
// give anything new, and going back to a plot then needs no connection at all.
const kept = new Map<string, unknown>()

export const forget = () => kept.clear()

const BUSY_WAIT_MS = 2000

const pause = (ms: number, signal: AbortSignal) => new Promise<void>((resolve, reject) => {
  const timer = setTimeout(resolve, ms)
  signal.addEventListener('abort', () => { clearTimeout(timer); reject(signal.reason) }, { once: true })
})

async function send(path: string, text: string, signal: AbortSignal) {
  try {
    const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: text, signal })
    return { response, data: await response.json().catch(() => null) }
  } catch (error) {
    if (signal.aborted) throw error
    throw new Error('The server could not be reached. Check the connection and change anything to retry.')
  }
}

async function post<T>(path: string, body: unknown, signal: AbortSignal): Promise<T> {
  const text = JSON.stringify(body)
  const question = `${path} ${text}`
  if (kept.has(question)) {
    const answer = kept.get(question) as T
    kept.delete(question)
    kept.set(question, answer) // most recently used goes last
    return answer
  }
  let { response, data } = await send(path, text, signal)
  if (response.status === 503 && data?.code === 'busy') {
    // A busy server usually has room again moments later: try once more before saying so.
    await pause(BUSY_WAIT_MS, signal)
    ;({ response, data } = await send(path, text, signal))
  }
  if (response.status === 429) {
    throw new Error('Too many requests from this network. Wait a minute, then change anything to retry.')
  }
  if (!response.ok || data === null) {
    throw new Error(data?.message ?? `The server could not do that (status ${response.status}).`)
  }
  kept.set(question, data)
  if (kept.size > KEPT) kept.delete(kept.keys().next().value!)
  return data as T
}

export const getRoads = (plot: Polygon, signal: AbortSignal) => post<RoadsReply>('/api/roads', { plot }, signal)
export const analyze = (request: AnalyzeRequest, signal: AbortSignal) => post<Result>('/api/analyze', request, signal)

/** The road sides the city data suggests for a plot: what the page starts with. */
export const preselected = (roads: RoadCandidate[]): Frontage[] =>
  roads.filter((r) => r.preselected).map((r) => ({ road_id: r.road_id, edge_indexes: r.suggested_edges, width_m: r.width_m }))

export const questionFor = (ring: Ring, building_type: BuildingType, frontages: Frontage[], floor_height_m: number): AnalyzeRequest =>
  ({ plot: polygonOf(ring), building_type, frontages, floor_height_m })

/** Ask for plots ahead of need, one at a time, so that opening them later needs no connection. */
export async function fetchAhead(plots: { ring: Ring; building_type: BuildingType }[], floorHeight: number) {
  for (const plot of plots) {
    try {
      const signal = AbortSignal.timeout(30_000)
      const { roads } = await getRoads(polygonOf(plot.ring), signal)
      await analyze(questionFor(plot.ring, plot.building_type, preselected(roads), floorHeight), signal)
    } catch {
      // Nothing is lost: the plot is asked for again when it is opened.
    }
  }
}
