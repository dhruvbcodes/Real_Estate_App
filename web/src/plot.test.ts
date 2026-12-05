import { describe, expect, it } from 'vitest'
import { buildingsOnPlot, cleanRing, edgeLengthM, parsePlotText, ringAreaM2, viewBearing } from './plot'

const square: [number, number][] = [
  [100.574, 13.7785], [100.57437, 13.7785], [100.57437, 13.77886], [100.574, 13.77886],
]

describe('plot helpers', () => {
  it('drops the closing point and repeated corners, as the server does', () => {
    expect(cleanRing([square[0], square[1], square[1], square[2], square[3], square[0]])).toEqual(square)
  })

  it('measures edges and area in metres', () => {
    expect(edgeLengthM(square[0], square[1])).toBeCloseTo(40, 0)
    expect(ringAreaM2(square)).toBeGreaterThan(1570)
    expect(ringAreaM2(square)).toBeLessThan(1620)
  })

  it('reads a pasted polygon, feature or bare corner list', () => {
    const ring = [...square, square[0]]
    for (const text of [
      JSON.stringify({ type: 'Polygon', coordinates: [ring] }),
      JSON.stringify({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [ring] }, properties: {} }),
      JSON.stringify(square),
    ]) {
      expect(cleanRing(parsePlotText(text).coordinates[0])).toEqual(square)
    }
    expect(() => parsePlotText('hello')).toThrow()
    expect(() => parsePlotText('{"type":"Point"}')).toThrow()
  })

  it('explains corners the map cannot show, instead of passing them on', () => {
    const swapped = JSON.stringify(square.map(([lng, lat]) => [lat, lng]))
    expect(() => parsePlotText(swapped)).toThrow(/look swapped/)
    for (const text of [
      '[[1e999,13.778],[100.5744,13.778],[100.5744,13.7784]]',
      '[[500,13.778],[500.0004,13.778],[500.0004,13.7784]]',
      '[[100.574,89],[100.5744,89],[100.5744,89.5]]',
    ]) expect(() => parsePlotText(text)).toThrow(/longitude.*latitude/i)
  })

  it('refuses more corners than the server accepts, before drawing them', () => {
    const circle = (n: number) => JSON.stringify(Array.from({ length: n }, (_, i) =>
      [100.574 + 0.0004 * Math.cos((i / n) * 2 * Math.PI), 13.778 + 0.0004 * Math.sin((i / n) * 2 * Math.PI)]))
    expect(parsePlotText(circle(200)).coordinates[0]).toHaveLength(201)
    expect(() => parsePlotText(circle(201))).toThrow(/at most 200 corners/)
  })

  it('finds existing buildings standing on the plot', () => {
    const box = (x: number, y: number): [number, number][] => [
      [x, y], [x + 0.00005, y], [x + 0.00005, y + 0.00005], [x, y + 0.00005], [x, y],
    ]
    const features = [box(100.5741, 13.7786), box(100.576, 13.7786)].map((ring, i) => ({
      type: 'Feature' as const, properties: { i }, geometry: { type: 'Polygon' as const, coordinates: [ring] },
    }))
    expect(buildingsOnPlot(features, square)).toEqual([0])
  })
})

describe('camera bearing', () => {
  it('looks from the road towards the plot', () => {
    // side 0 is the south side, so the camera stands south and looks north
    expect(Math.abs(viewBearing(square, new Set([0])))).toBeLessThan(2)
    expect(viewBearing(square, new Set([1]))).toBeCloseTo(-90, -1) // east side: look west
    expect(viewBearing(square, new Set())).toBe(-20)
  })
})
