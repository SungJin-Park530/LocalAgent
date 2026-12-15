import { useEffect, useState } from 'react'
import type { SystemMetrics } from '../api/system'

export function useSystemMetricsStream() {
  const [history, setHistory] = useState<SystemMetrics[]>([])
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let source: EventSource | null = null
    let timer: ReturnType<typeof setTimeout> | undefined
    let stopped = false
    let attempts = 0
    const connect = () => {
      if (stopped) return
      const current = new EventSource('/api/system/metrics/stream')
      source = current
      current.onopen = () => { if (!stopped && source === current) setConnected(true) }
      current.onmessage = event => {
        if (stopped || source !== current) return
        try {
          const sample = JSON.parse(event.data) as SystemMetrics
          if (!sample.cpu || !sample.ram || !Array.isArray(sample.disks) || !sample.network) return
          attempts = 0
          setHistory(previous => [...previous.slice(-59), sample])
        } catch {}
      }
      current.onerror = () => {
        if (stopped || source !== current) return
        current.close()
        source = null
        setConnected(false)
        const delay = Math.min(30000, 1000 * 2 ** Math.min(attempts++, 5))
        timer = setTimeout(connect, delay)
      }
    }
    connect()
    return () => { stopped = true; source?.close(); clearTimeout(timer) }
  }, [])

  return { metrics: history.at(-1) ?? null, history, connected }
}