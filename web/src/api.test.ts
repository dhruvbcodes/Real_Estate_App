import { afterEach, describe, expect, it, vi } from 'vitest'
import { forget, getRoads } from './api'

const plot = (x: number) => ({ type: 'Polygon' as const, coordinates: [[[x, 1], [x + 1, 1], [x, 2], [x, 1]]] })
const signal = new AbortController().signal

function server(...replies: Array<[number, unknown]>) {
  let n = 0
  const fetcher = vi.fn(async () => {
    const [status, body] = replies[Math.min(n++, replies.length - 1)]
    return new Response(JSON.stringify(body), { status })
  })
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}

describe('server replies', () => {
  afterEach(() => {
    forget()
    vi.unstubAllGlobals()
  })

  it('asks once for the same question', async () => {
    const fetcher = server([200, { roads: [1] }])
    await getRoads(plot(1), signal)
    expect(await getRoads(plot(1), signal)).toEqual({ roads: [1] })
    expect(fetcher).toHaveBeenCalledTimes(1)
  })

  it('asks again for a different question', async () => {
    const fetcher = server([200, { roads: [] }])
    await getRoads(plot(1), signal)
    await getRoads(plot(2), signal)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })

  it('never keeps a failure', async () => {
    const fetcher = server([503, { message: 'busy' }], [200, { roads: [] }])
    await expect(getRoads(plot(1), signal)).rejects.toThrow('busy')
    await expect(getRoads(plot(1), signal)).resolves.toEqual({ roads: [] })
    expect(fetcher).toHaveBeenCalledTimes(2)
  })

  it('keeps only the most recent replies', async () => {
    const fetcher = server([200, { roads: [] }])
    for (let x = 0; x < 41; x++) await getRoads(plot(x), signal)
    await getRoads(plot(40), signal)
    expect(fetcher).toHaveBeenCalledTimes(41)
    await getRoads(plot(0), signal)
    expect(fetcher).toHaveBeenCalledTimes(42)
  })
})
