import { useEffect, useRef, useState } from 'react'
import type { FeatureCollection } from 'geojson'
import { Map as MapLibre, NavigationControl, ScaleControl, setWorkerUrl, type StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { buildingsOnPlot, viewBearing, type Ring } from '../plot'
import type { Design, Regime } from '../types'
import { createDrawing, type Drawing, type DrawMode } from './draw'
import { addLayers, addVolumes, collection, designFeatures, edgeFeatures, plotFeatures, setData, spaceFeatures } from './layers'

setWorkerUrl(workerUrl)

const BASE_STYLE = 'https://tiles.openfreemap.org/styles/positron'
const START: [number, number] = [100.5737, 13.7835]
const CREDIT = 'Buildings, roads and zoning: BMA Department of City Planning and Urban Development'
const BLANK: StyleSpecification = { version: 8, sources: {}, layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#eef0f1' } }] }

/** The base map is a convenience: without it the tool still works on a plain background. */
async function baseStyle(): Promise<{ style: StyleSpecification; labels: boolean }> {
  try {
    const response = await fetch(BASE_STYLE, { signal: AbortSignal.timeout(6000) })
    if (!response.ok) throw new Error(String(response.status))
    const style = (await response.json()) as StyleSpecification
    style.layers = style.layers.filter((l) => !('source-layer' in l && l['source-layer'] === 'building') && !l.id.includes('shield'))
    return { style, labels: true }
  } catch {
    return { style: BLANK, labels: false }
  }
}

export interface MapProps {
  ring: Ring | null
  mode: DrawMode
  onRing: (ring: Ring, finished: boolean) => void
  front: Set<number>
  onToggleEdge: (index: number) => void
  regime: Regime | undefined
  design: Design | undefined
  floorHeight: number
  showSpace: boolean
  showExisting: boolean
  flat: boolean
  stale: boolean
  focus: number
  onHidden: (count: number) => void
}

export function MapView(props: MapProps) {
  const holder = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibre | null>(null)
  const drawing = useRef<Drawing | null>(null)
  const buildings = useRef<FeatureCollection>(collection([]))
  const latest = useRef(props)
  latest.current = props
  const [ready, setReady] = useState(false)
  const [city, setCity] = useState<'loading' | 'loaded' | 'failed'>('loading')

  useEffect(() => {
    let gone = false
    // The building file is by far the largest download: the map and drawing do not wait for it.
    fetch('/data/buildings.geojson')
      .then((r) => (r.ok ? (r.json() as Promise<FeatureCollection>) : Promise.reject(new Error(String(r.status)))))
      .then((loaded) => {
        if (gone) return
        loaded.features.forEach((f, i) => (f.properties = { ...f.properties, i }))
        buildings.current = loaded
        setCity('loaded')
      })
      .catch(() => { if (!gone) setCity('failed') })
    void (async () => {
      const { style, labels } = await baseStyle()
      if (gone || !holder.current) return
      const map = new MapLibre({
        container: holder.current, style, center: START, zoom: 15.6, pitch: 50, bearing: -20, maxPitch: 70,
        attributionControl: { compact: false, customAttribution: CREDIT },
      })
      mapRef.current = map
      map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right')
      map.addControl(new ScaleControl(), 'bottom-right')
      map.on('load', () => {
        addLayers(map)
        addVolumes(map, collection([]), labels)
        drawing.current = createDrawing(map, (ring, finished) => latest.current.onRing(ring, finished))
        map.on('click', 'edge-hit', (e) => {
          const index = e.features?.[0]?.properties?.index
          if (latest.current.mode === 'view' && typeof index === 'number') latest.current.onToggleEdge(index)
        })
        map.on('mouseenter', 'edge-hit', () => (map.getCanvas().style.cursor = latest.current.mode === 'view' ? 'pointer' : ''))
        map.on('mouseleave', 'edge-hit', () => (map.getCanvas().style.cursor = ''))
        // Where the camera came to rest, readable from outside the canvas.
        map.on('moveend', () => {
          const { lng, lat } = map.getCenter()
          holder.current?.setAttribute('data-centre', `${lng.toFixed(5)},${lat.toFixed(5)}`)
        })
        setReady(true)
      })
    })()
    return () => {
      gone = true
      drawing.current?.stop()
      mapRef.current?.remove()
      drawing.current = null
      mapRef.current = null
      setReady(false)
    }
  }, [])

  const { ring, mode, front, regime, design, floorHeight, showSpace, showExisting, flat, stale, focus, onHidden } = props
  const frontKey = [...front].join(',')

  useEffect(() => {
    if (ready) drawing.current?.setMode(mode, latest.current.ring)
  }, [ready, mode])

  useEffect(() => {
    const map = mapRef.current
    if (ready && map && city === 'loaded') setData(map, 'buildings', buildings.current.features)
  }, [ready, city])

  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    const editing = mode !== 'view'
    setData(map, 'plot', editing ? [] : plotFeatures(ring))
    setData(map, 'edges', editing ? [] : edgeFeatures(ring, latest.current.front))
    const hidden = ring && !showExisting ? buildingsOnPlot(buildings.current.features, ring) : []
    map.setFilter('buildings', hidden.length ? ['!', ['in', ['get', 'i'], ['literal', hidden]]] : null)
    onHidden(ring ? buildingsOnPlot(buildings.current.features, ring).length : 0)
  }, [ready, city, ring, mode, frontKey, showExisting, onHidden])

  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    const editing = mode !== 'view'
    const { ground, space } = spaceFeatures(editing ? undefined : regime)
    setData(map, 'ground', ground)
    setData(map, 'space', showSpace ? space : [])
    setData(map, 'design', editing ? [] : designFeatures(design, floorHeight))
    map.setPaintProperty('design', 'fill-extrusion-opacity', stale ? 0.45 : 0.96)
  }, [ready, mode, regime, design, floorHeight, showSpace, stale])

  // One camera effect: fly to a newly loaded plot at once, turn to face its road when that is known,
  // and switch between plan and 3D.
  const flight = useRef<{ focus: number; ring: Ring | null; mayTurn: boolean }>({ focus: 0, ring: null, mayTurn: false })
  const lookingDown = useRef<boolean | null>(null)
  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    const down = flat || mode !== 'view'
    const points = latest.current.ring
    const faces = latest.current.front.size > 0
    const arriving = !!points && focus !== flight.current.focus
    const turning = flight.current.mayTurn && points === flight.current.ring && faces
    if (!points || !(arriving || turning)) {
      if (!latest.current.stale) flight.current.mayTurn = false // settled: later road clicks leave the view alone
      // Only a real tilt change moves the camera: any other easeTo would cut a flight short.
      if (down !== lookingDown.current) map.easeTo({ pitch: down ? 0 : 55, duration: 500 })
      lookingDown.current = down
      return
    }
    lookingDown.current = down
    flight.current = { focus, ring: points, mayTurn: !faces }
    const xs = points.map((p) => p[0])
    const ys = points.map((p) => p[1])
    const camera = map.cameraForBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 150 })
    if (!camera?.center) return
    map.easeTo({
      center: camera.center, zoom: Math.min(camera.zoom ?? 17.6, 17.8), pitch: down ? 0 : 55,
      bearing: down ? 0 : viewBearing(points, latest.current.front) - 25, duration: 700,
    })
  }, [ready, flat, mode, focus, frontKey, stale])

  return (
    <div className="map-wrap">
      <div ref={holder} className="map" />
      {!ready && <p className="map-note">Loading the map…</p>}
      {ready && city === 'loading' && <p className="map-note low" role="status">Loading surrounding buildings…</p>}
      {city === 'failed' && <p className="map-note low" role="alert">Surrounding buildings could not be loaded.</p>}
    </div>
  )
}
