import { useEffect, useRef, useState } from 'react'
import { systemApi } from '../api/system'
import type { OllamaStartResult, OllamaStatus } from '../types'

export function useOllamaHealth(pollIntervalMs: number) {
  const [status, setStatus] = useState<OllamaStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isStarting, setIsStarting] = useState(false)
  const mounted = useRef(false)
  const sequence = useRef(0)

  async function refresh(): Promise<OllamaStatus> {
    const requestId = ++sequence.current
    try {
      const result = await systemApi.getOllamaStatus()
      if (mounted.current && requestId === sequence.current) {
        setStatus(result)
        setError(null)
      }
      return result
    } catch (reason) {
      if (mounted.current && requestId === sequence.current) setError(reason instanceof Error ? reason.message : String(reason))
      throw reason
    }
  }

  useEffect(() => {
    mounted.current = true
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try { await refresh() } catch { /* status is exposed through error */ }
      if (!stopped) timer = setTimeout(poll, Math.max(1, pollIntervalMs))
    }
    void poll()
    return () => { stopped = true; mounted.current = false; clearTimeout(timer) }
  }, [pollIntervalMs])

  async function start(): Promise<OllamaStartResult> {
    setIsStarting(true)
    try {
      const result = await systemApi.startOllama()
      await refresh()
      return result
    } catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : String(reason))
      throw reason
    } finally {
      if (mounted.current) setIsStarting(false)
    }
  }

  return { status, error, isStarting: isStarting || status?.status === 'starting', refresh, start }
}