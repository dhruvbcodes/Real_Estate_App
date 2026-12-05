/** Only the newest input counts: calls are delayed, older ones aborted, late answers dropped. */
export type LatestState<O> = { data?: O; stale: boolean; error?: string }

export function createLatest<I, O>(
  run: (input: I, signal: AbortSignal) => Promise<O>,
  onState: (state: LatestState<O>) => void,
  delayMs = 200,
) {
  let sequence = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  let controller: AbortController | undefined
  let data: O | undefined

  const cancel = () => {
    sequence += 1
    clearTimeout(timer)
    controller?.abort()
  }

  return {
    submit(input: I) {
      cancel()
      const mine = sequence
      onState({ data, stale: data !== undefined })
      timer = setTimeout(async () => {
        controller = new AbortController()
        try {
          const answer = await run(input, controller.signal)
          if (mine !== sequence) return
          data = answer
          onState({ data, stale: false })
        } catch (error) {
          if (mine !== sequence) return
          const message = error instanceof Error ? error.message : 'Something went wrong.'
          onState({ data, stale: data !== undefined, error: message })
        }
      }, delayMs)
    },
    reset() {
      cancel()
      data = undefined
      onState({ data: undefined, stale: false })
    },
    dispose: cancel,
  }
}
