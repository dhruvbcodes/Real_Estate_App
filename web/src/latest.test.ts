import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createLatest, type LatestState } from './latest'

type Pending = { input: number; signal: AbortSignal; ok: (v: string) => void; fail: (e: Error) => void }

function harness() {
  const calls: Pending[] = []
  const states: LatestState<string>[] = []
  const latest = createLatest<number, string>(
    (input, signal) => new Promise((ok, fail) => calls.push({ input, signal, ok, fail })),
    (s) => states.push(s),
  )
  return { calls, states, latest, last: () => states[states.length - 1] }
}

const tick = () => vi.advanceTimersByTimeAsync(250)

describe('createLatest', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('runs once for five quick changes, with the last input', async () => {
    const h = harness()
    for (const n of [1, 2, 3, 4, 5]) h.latest.submit(n)
    await tick()
    expect(h.calls.map((c) => c.input)).toEqual([5])
  })

  it('drops an older answer that arrives late, and aborts it', async () => {
    const h = harness()
    h.latest.submit(1)
    await tick()
    h.latest.submit(2)
    await tick()
    expect(h.calls[0].signal.aborted).toBe(true)
    h.calls[1].ok('new')
    h.calls[0].ok('old')
    await tick()
    expect(h.last()).toEqual({ data: 'new', stale: false })
  })

  it('marks the previous answer stale while recalculating', async () => {
    const h = harness()
    h.latest.submit(1)
    await tick()
    h.calls[0].ok('a')
    await tick()
    h.latest.submit(2)
    expect(h.last()).toEqual({ data: 'a', stale: true })
  })

  it('keeps the last good answer, stale, when the server fails', async () => {
    const h = harness()
    h.latest.submit(1)
    await tick()
    h.calls[0].ok('a')
    await tick()
    h.latest.submit(2)
    await tick()
    h.calls[1].fail(new Error('server is busy'))
    await tick()
    expect(h.last()).toEqual({ data: 'a', stale: true, error: 'server is busy' })
  })

  it('reset forgets the answer and ignores anything in flight', async () => {
    const h = harness()
    h.latest.submit(1)
    await tick()
    h.latest.reset()
    h.calls[0].ok('late')
    await tick()
    expect(h.last()).toEqual({ data: undefined, stale: false })
  })

  it('dispose cancels a waiting call', async () => {
    const h = harness()
    h.latest.submit(1)
    h.latest.dispose()
    await tick()
    expect(h.calls).toEqual([])
  })
})
