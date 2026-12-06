import type { Feature, FeatureCollection, Geometry } from 'geojson'
import type { Map as MapLibre, GeoJSONSource } from 'maplibre-gl'
import { edgeLengthM, type Ring } from '../plot'
import type { Design, Regime } from '../types'

const COLOURS = {
  ink: '#16324a', build: '#8a4b2d', space: '#2e7fa8',
  road: '#e0a100', building: '#c3c9cf', setback: '#d98c6a', ground: '#bfe0ee',
}

export const collection = (features: Feature[]): FeatureCollection => ({ type: 'FeatureCollection', features })
const feature = (geometry: Geometry, properties: Record<string, unknown> = {}): Feature => ({ type: 'Feature', geometry, properties })

export function setData(map: MapLibre, id: string, features: Feature[]) {
  ;(map.getSource(id) as GeoJSONSource | undefined)?.setData(collection(features))
}

export function addLayers(map: MapLibre) {
  for (const id of ['zone', 'roads', 'plot', 'ground', 'edges', 'design', 'space']) {
    map.addSource(id, { type: 'geojson', data: id === 'zone' ? '/data/zone.geojson' : id === 'roads' ? '/data/roads.geojson' : collection([]) })
  }
  map.addLayer({ id: 'zone', type: 'line', source: 'zone', paint: { 'line-color': COLOURS.ink, 'line-width': 2, 'line-dasharray': [4, 3] } })
  map.addLayer({ id: 'roads', type: 'line', source: 'roads', minzoom: 14, paint: { 'line-color': COLOURS.road, 'line-opacity': 0.45, 'line-width': 1.5 } })
  map.addLayer({ id: 'plot', type: 'fill', source: 'plot', paint: { 'fill-color': COLOURS.setback, 'fill-opacity': 0.35 } })
  map.addLayer({ id: 'ground', type: 'fill', source: 'ground', paint: { 'fill-color': COLOURS.ground, 'fill-opacity': 0.95 } })
  map.addLayer({
    id: 'edges', type: 'line', source: 'edges', layout: { 'line-cap': 'round' },
    paint: { 'line-color': ['case', ['get', 'front'], COLOURS.road, COLOURS.ink], 'line-width': ['case', ['get', 'front'], 7, 2.5] },
  })
  map.addLayer({ id: 'edge-hit', type: 'line', source: 'edges', paint: { 'line-color': '#000', 'line-opacity': 0, 'line-width': 18 } })
}

/** Buildings sit between the flat layers and the new design. */
export function addVolumes(map: MapLibre, buildings: FeatureCollection, withLabels: boolean) {
  map.addSource('buildings', { type: 'geojson', data: buildings })
  map.addLayer({
    id: 'buildings', type: 'fill-extrusion', source: 'buildings', minzoom: 13.5,
    paint: { 'fill-extrusion-color': COLOURS.building, 'fill-extrusion-height': ['coalesce', ['get', 'h'], 3], 'fill-extrusion-opacity': 0.9 },
  })
  map.addLayer({
    id: 'design', type: 'fill-extrusion', source: 'design',
    paint: { 'fill-extrusion-color': COLOURS.build, 'fill-extrusion-base': ['get', 'base'], 'fill-extrusion-height': ['get', 'top'], 'fill-extrusion-opacity': 0.96 },
  })
  map.addLayer({
    id: 'space', type: 'fill-extrusion', source: 'space',
    paint: { 'fill-extrusion-color': COLOURS.space, 'fill-extrusion-base': ['get', 'base'], 'fill-extrusion-height': ['get', 'top'], 'fill-extrusion-opacity': 0.3 },
  })
  if (withLabels) {
    map.addLayer({
      id: 'road-names', type: 'symbol', source: 'roads', minzoom: 15.5,
      layout: {
        'symbol-placement': 'line', 'text-font': ['Noto Sans Regular'], 'text-size': 11,
        'text-field': ['case', ['has', 'name'], ['concat', ['coalesce', ['get', 'name'], ''], ['case', ['==', ['get', 'width_m'], null], '', ['concat', '  ', ['to-string', ['get', 'width_m']], ' m']]], ''],
      },
      paint: { 'text-color': '#5c4300', 'text-halo-color': '#fff', 'text-halo-width': 1.5 },
    })
    map.addLayer({
      id: 'edge-names', type: 'symbol', source: 'edges',
      layout: { 'symbol-placement': 'line-center', 'text-font': ['Noto Sans Regular'], 'text-size': 12, 'text-field': ['get', 'label'], 'text-offset': [0, -1.1], 'symbol-sort-key': ['case', ['get', 'front'], 0, 1] },
      paint: { 'text-color': COLOURS.ink, 'text-halo-color': '#fff', 'text-halo-width': 2 },
    })
  }
}

export function plotFeatures(ring: Ring | null): Feature[] {
  return ring ? [feature({ type: 'Polygon', coordinates: [[...ring, ring[0]]] })] : []
}

export function edgeFeatures(ring: Ring | null, front: Set<number>): Feature[] {
  if (!ring) return []
  return ring.map((a, i) => {
    const b = ring[(i + 1) % ring.length]
    return feature({ type: 'LineString', coordinates: [a, b] }, {
      index: i, front: front.has(i), label: `${i + 1}: ${edgeLengthM(a, b).toFixed(1)} m`, // yellow already says road; longer labels get dropped
    })
  })
}

export function spaceFeatures(regime: Regime | undefined): { ground: Feature[]; space: Feature[] } {
  const slices = regime?.slices ?? []
  return {
    ground: slices.length ? [feature(slices[0].geometry)] : [],
    space: slices.map((s) => feature(s.geometry, { base: s.base_m, top: s.top_m })),
  }
}

/** One solid per floor with a thin gap, so floors can be counted. */
export function designFeatures(design: Design | undefined, floorHeight: number): Feature[] {
  const found: Feature[] = []
  for (const block of design?.blocks ?? []) {
    const floors = Math.max(1, Math.round((block.top_m - block.base_m) / floorHeight))
    const step = (block.top_m - block.base_m) / floors
    for (let i = 0; i < floors; i++) {
      const base = block.base_m + i * step
      found.push(feature(block.geometry, { base, top: base + step - 0.35 }))
    }
  }
  return found
}
