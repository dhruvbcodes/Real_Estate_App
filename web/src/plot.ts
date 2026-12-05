import type { Feature, Polygon, Position } from 'geojson'

export type Ring = [number, number][]

const round = (v: number) => Math.round(v * 1e8) / 1e8

/** Same cleaning as the server, so that edge numbers mean the same thing on both sides. */
export function cleanRing(points: Position[]): Ring {
  const ring: Ring = []
  for (const p of points) {
    const q: [number, number] = [round(p[0]), round(p[1])]
    const last = ring[ring.length - 1]
    if (!last || last[0] !== q[0] || last[1] !== q[1]) ring.push(q)
  }
  if (ring.length > 1 && ring[0][0] === ring[ring.length - 1][0] && ring[0][1] === ring[ring.length - 1][1]) ring.pop()
  return ring
}

export const polygonOf = (ring: Ring): Polygon => ({ type: 'Polygon', coordinates: [[...ring, ring[0]]] })

const METRES_PER_DEGREE = 111_320

function toMetres(origin: Position, p: Position): [number, number] {
  const cos = Math.cos((origin[1] * Math.PI) / 180)
  return [(p[0] - origin[0]) * METRES_PER_DEGREE * cos, (p[1] - origin[1]) * METRES_PER_DEGREE * 0.9934]
}

/** For labels on the map only; the server does the real measuring. */
export function edgeLengthM(a: Position, b: Position): number {
  const [x, y] = toMetres(a, b)
  return Math.hypot(x, y)
}

export function ringAreaM2(ring: Ring): number {
  let twice = 0
  for (let i = 0; i < ring.length; i++) {
    const [x1, y1] = toMetres(ring[0], ring[i])
    const [x2, y2] = toMetres(ring[0], ring[(i + 1) % ring.length])
    twice += x1 * y2 - x2 * y1
  }
  return Math.abs(twice) / 2
}

const MAX_CORNERS = 200 // the server's limit
const MAX_MAP_LATITUDE = 85 // the map's projection ends here: beyond it the map throws
const onMap = (lng: number, lat: number) => Math.abs(lng) <= 180 && Math.abs(lat) <= MAX_MAP_LATITUDE

export function parsePlotText(text: string): Polygon {
  let value: unknown
  try {
    value = JSON.parse(text)
  } catch {
    throw new Error('That is not valid JSON.')
  }
  const v = value as { type?: string; geometry?: unknown; coordinates?: unknown }
  const geometry = (v?.type === 'Feature' ? v.geometry : v) as { type?: string; coordinates?: Position[][] }
  const points = Array.isArray(value) ? (value as Position[]) : geometry?.type === 'Polygon' ? geometry.coordinates?.[0] : undefined
  if (!points || !points.every((p) => Array.isArray(p) && typeof p[0] === 'number' && typeof p[1] === 'number')) {
    throw new Error('Paste a GeoJSON polygon, or a list of [longitude, latitude] corners.')
  }
  if (!points.every((p) => onMap(p[0], p[1]))) {
    throw new Error(points.every((p) => onMap(p[1], p[0]))
      ? 'Each corner is [longitude, latitude], and these look swapped. Bangkok is near [100.57, 13.78].'
      : 'A corner is off the map. Longitude runs from -180 to 180 and latitude from -85 to 85.')
  }
  const ring = cleanRing(points)
  if (ring.length < 3) throw new Error('A plot needs at least three different corners.')
  if (ring.length > MAX_CORNERS) throw new Error(`A plot may have at most ${MAX_CORNERS} corners.`)
  return polygonOf(ring)
}

function inside(point: Position, ring: Position[]): boolean {
  let hit = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if (yi > point[1] !== yj > point[1] && point[0] < ((xj - xi) * (point[1] - yi)) / (yj - yi) + xi) hit = !hit
  }
  return hit
}

/** Ids of existing buildings whose middle is on the plot (they would hide the new design). */
export function buildingsOnPlot(features: Feature[], plot: Ring): number[] {
  const found: number[] = []
  for (const f of features) {
    const g = f.geometry
    const outer = g.type === 'Polygon' ? g.coordinates[0] : g.type === 'MultiPolygon' ? g.coordinates[0][0] : null
    if (!outer) continue
    const corners = outer.slice(0, -1)
    const middle: Position = [
      corners.reduce((s, p) => s + p[0], 0) / corners.length,
      corners.reduce((s, p) => s + p[1], 0) / corners.length,
    ]
    if (inside(middle, plot)) found.push(f.properties!.i as number)
  }
  return found
}

const DEFAULT_BEARING = -20

/** Compass direction that puts the first road side in the foreground, turned slightly to show depth. */
export function viewBearing(ring: Ring, front: Set<number>): number {
  const index = [...front].sort((a, b) => a - b)[0]
  if (index === undefined || !ring[index]) return DEFAULT_BEARING
  const a = ring[index]
  const b = ring[(index + 1) % ring.length]
  const centre: Position = [ring.reduce((s, p) => s + p[0], 0) / ring.length, ring.reduce((s, p) => s + p[1], 0) / ring.length]
  const [x, y] = toMetres([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], centre)
  return (Math.atan2(x, y) * 180) / Math.PI
}
