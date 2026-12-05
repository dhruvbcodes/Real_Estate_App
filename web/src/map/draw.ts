import type { Map as MapLibre } from 'maplibre-gl'
import { TerraDraw, TerraDrawPolygonMode, TerraDrawRenderMode, TerraDrawSelectMode } from 'terra-draw'
import { TerraDrawMapLibreGLAdapter } from 'terra-draw-maplibre-gl-adapter'
import { cleanRing, polygonOf, type Ring } from '../plot'

export type DrawMode = 'view' | 'draw' | 'edit'

export interface Drawing {
  setMode(mode: DrawMode, ring: Ring | null): void
  stop(): void
}

const OUTLINE = { fillColor: '#16324a', fillOpacity: 0.12, outlineColor: '#16324a', outlineWidth: 2 } as const

/** Terra Draw only holds a shape while the plot is being drawn or edited. */
export function createDrawing(map: MapLibre, onRing: (ring: Ring, finished: boolean) => void): Drawing {
  const draw = new TerraDraw({
    adapter: new TerraDrawMapLibreGLAdapter({ map }),
    modes: [
      new TerraDrawPolygonMode({ styles: OUTLINE }),
      new TerraDrawSelectMode({
        styles: { selectedPolygonColor: '#16324a', selectedPolygonFillOpacity: 0.12, selectedPolygonOutlineColor: '#16324a' },
        flags: { polygon: { feature: { draggable: true, coordinates: { draggable: true, deletable: true, midpoints: true } } } },
      }),
      new TerraDrawRenderMode({ modeName: 'idle', styles: {} }),
    ],
  })
  draw.start()
  draw.setMode('idle')
  let mode: DrawMode = 'view'

  const current = (): Ring | null => {
    const shape = draw.getSnapshot().find((f) => f.geometry.type === 'Polygon' && f.properties.mode === 'polygon')
    if (!shape || shape.geometry.type !== 'Polygon') return null
    const ring = cleanRing(shape.geometry.coordinates[0])
    return ring.length >= 3 ? ring : null
  }

  draw.on('finish', () => {
    const ring = current()
    if (ring) onRing(ring, mode === 'draw')
  })
  let pending: ReturnType<typeof setTimeout> | undefined
  draw.on('change', (_ids, type) => {
    if (mode !== 'edit' || type === 'styling') return
    clearTimeout(pending)
    pending = setTimeout(() => {
      const ring = mode === 'edit' ? current() : null
      if (ring) onRing(ring, false)
    }, 120)
  })

  return {
    setMode(next, ring) {
      if (next === mode) return
      mode = next
      clearTimeout(pending)
      draw.setMode('idle')
      draw.clear()
      if (next === 'draw') draw.setMode('polygon')
      if (next === 'edit' && ring) {
        const [added] = draw.addFeatures([{ type: 'Feature', geometry: polygonOf(ring), properties: { mode: 'polygon' } }])
        draw.setMode('select')
        if (added?.id !== undefined) draw.selectFeature(added.id)
      }
    },
    stop() {
      clearTimeout(pending)
      draw.stop()
    },
  }
}
