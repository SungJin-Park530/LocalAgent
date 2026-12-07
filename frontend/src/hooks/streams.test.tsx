// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useChatStream } from './useChatStream'
import { useCodingAgentStream } from './useCodingAgentStream'
import { useOllamaHealth } from './useOllamaHealth'

const encoder = new TextEncoder()

function event(type: string, payload: object): Uint8Array {
  return encoder.encode(`event: ${type}\ndata: ${JSON.stringify({ type, payload })}\n\n`)
}

function streamResponse() {
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({ start(value) { controller = value } })
  return { response: new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }), controller }
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('streaming hooks', () => {
  it('streams an approved tool request using the approval endpoint', async () => {
    const stream = streamResponse()
    const fetchMock = vi.fn().mockResolvedValue(stream.response)
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useChatStream())
    let running!: Promise<void>
    act(() => { running = result.current.approve('room /', 2) })
    await waitFor(() => expect(result.current.isRunning).toBe(true))
    expect(fetchMock.mock.calls[0][0]).toBe('/api/chat/rooms/room%20%2F/messages/2/tool-approval')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ action: 'approve' })
    act(() => {
      stream.controller.enqueue(event('text', { content: '완료' }))
      stream.controller.enqueue(event('done', {}))
      stream.controller.close()
    })
    await act(async () => { await running })
    expect(result.current.blocks).toEqual([{ type: 'text', content: '완료' }])
  })

  it('updates coding steps incrementally and returns the final response', async () => {
    const stream = streamResponse()
    const fetchMock = vi.fn().mockResolvedValue(stream.response)
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useCodingAgentStream())
    let running!: Promise<void>
    act(() => { running = result.current.run('workspace /', 'task', { prompt: 'plan', phase: 'plan' }) })
    await waitFor(() => expect(result.current.isRunning).toBe(true))
    act(() => { stream.controller.enqueue(event('tool_start', { step: 1, tool: 'read_file', detail: 'a.py' })) })
    await waitFor(() => expect(result.current.stepsLog[0]?.ok).toBeNull())
    act(() => { stream.controller.enqueue(event('tool_end', { step: 1, tool: 'read_file', ok: true, summary: 'ok' })) })
    await waitFor(() => expect(result.current.stepsLog[0]?.ok).toBe(true))
    act(() => {
      stream.controller.enqueue(event('final', { content: 'plan', steps_log: [{ step: 1, tool: 'read_file', ok: true }], stopped: false, phase: 'plan' }))
      stream.controller.close()
    })
    await act(async () => { await running })
    expect(result.current.status).toBe('completed')
    expect(result.current.finalResponse?.content).toBe('plan')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/coding/workspaces/workspace%20%2F/tasks/task/run')
  })

  it('requests server cancellation and aborts the active chat fetch', async () => {
    const stream = streamResponse()
    let signal!: AbortSignal
    const fetchMock = vi.fn((url: string, options: RequestInit) => {
      if (url.endsWith('/cancel')) return Promise.resolve(new Response(JSON.stringify({ cancelled: true }), { status: 200 }))
      signal = options.signal as AbortSignal
      signal.addEventListener('abort', () => stream.controller.error(new DOMException('Aborted', 'AbortError')))
      return Promise.resolve(stream.response)
    })
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useChatStream())
    let running!: Promise<void>
    act(() => { running = result.current.run('room', { message: 'hi' }) })
    await waitFor(() => expect(result.current.isRunning).toBe(true))
    act(() => { stream.controller.enqueue(event('text', { content: 'hello' })) })
    await waitFor(() => expect(result.current.blocks).toEqual([{ type: 'text', content: 'hello' }]))
    await act(async () => { await result.current.cancel(); await running })
    expect(signal.aborted).toBe(true)
    expect(fetchMock.mock.calls[1][0]).toBe('/api/chat/rooms/room/cancel')
    expect(result.current.status).toBe('cancelled')
  })

  it('reports server errors and incomplete streams', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('data: {"type":"error","payload":{"detail":"server failure"}}\n\n', { headers: { 'Content-Type': 'text/event-stream' } })))
    const { result } = renderHook(() => useChatStream())
    await act(async () => { await expect(result.current.run('room', { message: 'hi' })).rejects.toThrow('server failure') })
    expect(result.current.status).toBe('error')
    expect(result.current.error).toBe('server failure')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { headers: { 'Content-Type': 'text/event-stream' } })))
    await act(async () => { await expect(result.current.run('room', { message: 'hi' })).rejects.toThrow('before completion') })
  })

  it('exposes cancellation failures instead of treating them as success', async () => {
    const stream = streamResponse()
    vi.stubGlobal('fetch', vi.fn((url: string, options: RequestInit) => {
      if (url.endsWith('/cancel')) return Promise.resolve(new Response(JSON.stringify({ detail: 'Not running' }), { status: 404 }))
      options.signal?.addEventListener('abort', () => stream.controller.error(new DOMException('Aborted', 'AbortError')))
      return Promise.resolve(stream.response)
    }))
    const { result } = renderHook(() => useCodingAgentStream())
    let running!: Promise<void>
    act(() => { running = result.current.run('ws', 'task', { prompt: 'go', phase: 'act' }) })
    await waitFor(() => expect(result.current.isRunning).toBe(true))
    await act(async () => { await expect(result.current.cancel()).rejects.toThrow('Not running'); await running })
    expect(result.current.status).toBe('error')
    expect(result.current.error).toBe('Not running')
  })

  it('cancels coding and rejects simultaneous runs', async () => {
    const stream = streamResponse()
    const fetchMock = vi.fn((url: string, options: RequestInit) => {
      if (url.endsWith('/cancel')) return Promise.resolve(new Response('{"cancel_requested":true}', { status: 200 }))
      options.signal?.addEventListener('abort', () => stream.controller.error(new DOMException('Aborted', 'AbortError')))
      return Promise.resolve(stream.response)
    })
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useCodingAgentStream())
    let running!: Promise<void>
    let duplicate!: Promise<void>
    act(() => {
      running = result.current.run('ws', 'task', { prompt: 'go', phase: 'act' })
      duplicate = result.current.run('ws', 'task', { prompt: 'again', phase: 'act' })
    })
    await expect(duplicate).rejects.toThrow('already running')
    await waitFor(() => expect(result.current.isRunning).toBe(true))
    await act(async () => { await result.current.cancel(); await running })
    expect(fetchMock.mock.calls[1][0]).toBe('/api/coding/tasks/task/cancel')
    expect(result.current.status).toBe('cancelled')
  })
})

describe('Ollama health', () => {
  it('polls status and triggers a manual start', async () => {
    const fetchMock = vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(
      url.endsWith('/ollama-start')
        ? { status: 'starting', message: 'starting', models: [] }
        : { connected: false, message: 'offline', models: [] },
    ), { status: 200 })))
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useOllamaHealth(1000))
    await waitFor(() => expect(result.current.status?.message).toBe('offline'))
    await act(async () => { await result.current.start() })
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/ollama-start'))).toBe(true)
    expect(result.current.isStarting).toBe(false)
  })

  it('polls repeatedly using the requested interval', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(new Response('{"connected":false,"message":"offline","models":[]}', { status: 200 })))
    vi.stubGlobal('fetch', fetchMock)
    const { unmount } = renderHook(() => useOllamaHealth(20))
    await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2))
    unmount()
  })
})