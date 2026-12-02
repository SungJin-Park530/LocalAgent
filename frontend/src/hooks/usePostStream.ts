import { useEffect, useRef, useState } from 'react'
import { assertOk } from '../api/client'
import { readSseStream, type StreamEvent } from '../api/sse'

export type StreamStatus = 'idle' | 'running' | 'completed' | 'cancelled' | 'error'

interface ActiveRun {
  controller: AbortController
  cancelRequest: () => Promise<unknown>
  cancelling: boolean
}

export function usePostStream() {
  const active = useRef<ActiveRun | null>(null)
  const mounted = useRef(true)
  const [status, setStatus] = useState<StreamStatus>('idle')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      const current = active.current
      if (current && !current.cancelling) {
        current.cancelling = true
        void current.cancelRequest().catch(() => {})
        current.controller.abort()
      }
    }
  }, [])

  async function run(
    url: string,
    body: unknown,
    cancelRequest: () => Promise<unknown>,
    onEvent: (event: StreamEvent) => void,
    terminalTypes: string[],
  ): Promise<void> {
    if (active.current) throw new Error('A stream is already running')
    const current: ActiveRun = { controller: new AbortController(), cancelRequest, cancelling: false }
    active.current = current
    setStatus('running')
    setError(null)
    let terminal: StreamStatus | null = null
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify(body),
        signal: current.controller.signal,
      })
      await assertOk(response)
      if (!response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream')) {
        throw new Error('Expected an SSE response')
      }
      await readSseStream(response, event => {
        if (event.type === 'error') {
          throw new Error(String(event.payload.message ?? event.payload.detail ?? 'Stream failed'))
        }
        onEvent(event)
        if (event.type === 'cancelled') terminal = 'cancelled'
        else if (terminalTypes.includes(event.type)) terminal = 'completed'
      })
      if (!terminal && !current.cancelling) throw new Error('Stream ended before completion')
      if (mounted.current && !current.cancelling) setStatus(terminal ?? 'cancelled')
    } catch (reason) {
      if (!current.cancelling) {
        const message = reason instanceof Error ? reason.message : String(reason)
        if (mounted.current) {
          setError(message)
          setStatus('error')
        }
        throw reason
      }
    } finally {
      if (active.current === current && !current.cancelling) active.current = null
    }
  }

  async function cancel(): Promise<void> {
    const current = active.current
    if (!current || current.cancelling) return
    current.cancelling = true
    const cancellation = current.cancelRequest()
    current.controller.abort()
    try {
      await cancellation
      if (mounted.current) setStatus('cancelled')
    } catch (reason) {
      if (mounted.current) {
        setStatus('error')
        setError(reason instanceof Error ? reason.message : String(reason))
      }
      throw reason
    } finally {
      if (active.current === current) active.current = null
    }
  }

  return { run, cancel, status, error, isRunning: status === 'running', isActive: () => active.current !== null }
}