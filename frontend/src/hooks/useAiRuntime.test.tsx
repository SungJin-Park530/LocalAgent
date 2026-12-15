// @vitest-environment jsdom
import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { systemApi } from '../api/system'
import type { AiRuntime } from '../api/system'
import { useAiRuntime } from './useAiRuntime'

const runtime: AiRuntime = {
  ollama: { status: 'stopped', port: 11434, pid: null, loaded_models: null, available_models: null },
  comfyui: { status: 'running', port: 8188, pid: 1, system_stats: null },
}

afterEach(() => vi.restoreAllMocks())

it('marks a start pending immediately and refreshes after the request', async () => {
  vi.spyOn(systemApi, 'runtime').mockResolvedValue(runtime)
  let finish!: (value: Awaited<ReturnType<typeof systemApi.startOllama>>) => void
  vi.spyOn(systemApi, 'startOllama').mockReturnValue(new Promise(resolve => { finish = resolve }))
  const { result } = renderHook(() => useAiRuntime())
  await waitFor(() => expect(result.current.runtime).toEqual(runtime))
  let request!: Promise<void>
  act(() => { request = result.current.runAction('ollama-start') })
  expect(result.current.pending).toBe('ollama-start')
  await act(async () => { finish({ status: 'starting', message: '', models: [] }); await request })
  expect(result.current.pending).toBeNull()
  expect(systemApi.runtime).toHaveBeenCalledTimes(2)
})

it('keeps action errors visible after a successful refresh', async () => {
  vi.spyOn(systemApi, 'runtime').mockResolvedValue(runtime)
  vi.spyOn(systemApi, 'loadModel').mockRejectedValue(new Error('load failed'))
  const { result } = renderHook(() => useAiRuntime())
  await waitFor(() => expect(result.current.runtime).toEqual(runtime))
  await act(async () => { await result.current.runAction('model-load', 'coder') })
  expect(systemApi.loadModel).toHaveBeenCalledWith('coder')
  expect(result.current.error).toBe('load failed')
  await act(async () => { await result.current.refresh() })
  expect(result.current.error).toBe('load failed')
})