// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useSystemMetricsStream } from './useSystemMetricsStream'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

it('retains 60 samples, reconnects with backoff and closes on unmount', () => {
  vi.useFakeTimers()
  const instances: FakeEventSource[] = []
  class FakeEventSource {
    onopen: (() => void) | null = null
    onmessage: ((event: { data: string }) => void) | null = null
    onerror: (() => void) | null = null
    close = vi.fn()
    constructor(public url: string) { instances.push(this) }
  }
  vi.stubGlobal('EventSource', FakeEventSource)
  const { result, unmount } = renderHook(() => useSystemMetricsStream())
  expect(instances[0].url).toBe('/api/system/metrics/stream')
  act(() => {
    instances[0].onopen?.()
    for (let index = 0; index < 65; index++) instances[0].onmessage?.({ data: JSON.stringify({ cpu: { percent: index }, ram: {}, disks: [], network: {} }) })
  })
  expect(result.current.connected).toBe(true)
  expect(result.current.history).toHaveLength(60)
  expect(result.current.history[0].cpu.percent).toBe(5)
  act(() => { instances[0].onerror?.(); vi.advanceTimersByTime(1000) })
  expect(instances[0].close).toHaveBeenCalled()
  expect(instances).toHaveLength(2)
  act(() => { instances[0].onerror?.() })
  expect(result.current.connected).toBe(false)
  act(() => { instances[1].onerror?.(); vi.advanceTimersByTime(1999) })
  expect(instances).toHaveLength(2)
  act(() => { vi.advanceTimersByTime(1) })
  expect(instances).toHaveLength(3)
  unmount()
  expect(instances[2].close).toHaveBeenCalled()
})