import type { Polygon } from 'geojson'
import type { AnalyzeRequest, Result, RoadsReply } from './types'

async function post<T>(path: string, body: unknown, signal: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (signal.aborted) throw error
    throw new Error('The server could not be reached. Check the connection and change anything to retry.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || data === null) {
    throw new Error(data?.message ?? `The server could not do that (status ${response.status}).`)
  }
  return data as T
}

export const getRoads = (plot: Polygon, signal: AbortSignal) => post<RoadsReply>('/api/roads', { plot }, signal)
export const analyze = (request: AnalyzeRequest, signal: AbortSignal) => post<Result>('/api/analyze', request, signal)
