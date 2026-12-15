import { useEffect, useRef, useState } from 'react'
import { imageApi } from '../api/image'
import { systemApi } from '../api/system'
import type { AiRuntime } from '../api/system'

type Action = 'ollama-start' | 'ollama-stop' | 'comfyui-start' | 'comfyui-stop' | 'model-load' | 'model-unload' | 'comfyui-unload'

export function useAiRuntime() {
  const [runtime, setRuntime] = useState<AiRuntime | null>(null)
  const [pollError, setPollError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [pending, setPending] = useState<Action | null>(null)
  const mounted = useRef(false)
  const sequence = useRef(0)
  const actionLock = useRef(false)

  async function refresh() {
    const requestId = ++sequence.current
    try {
      const result = await systemApi.runtime()
      if (mounted.current && requestId === sequence.current) { setRuntime(result); setPollError(null) }
    } catch (reason) {
      if (mounted.current && requestId === sequence.current) setPollError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  useEffect(() => {
    mounted.current = true
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      await refresh()
      if (!stopped) timer = setTimeout(poll, 2000)
    }
    void poll()
    return () => { stopped = true; mounted.current = false; clearTimeout(timer); sequence.current++ }
  }, [])

  async function runAction(action: Action, model?: string) {
    if (actionLock.current) return
    actionLock.current = true
    sequence.current++
    setPending(action)
    setActionError(null)
    try {
      switch (action) {
        case 'ollama-start': await systemApi.startOllama(); break
        case 'ollama-stop': await systemApi.stopOllama(); break
        case 'comfyui-start': await imageApi.startServer(); break
        case 'comfyui-stop': {
          const result = await imageApi.stopServer()
          if (result.vram && !result.vram.success && mounted.current) setActionError(`서버는 종료했지만 VRAM 해제에 실패했습니다: ${result.vram.detail || '연결 오류'}`)
          break
        }
        case 'model-load': if (model) await systemApi.loadModel(model); break
        case 'model-unload': if (model) await systemApi.unloadModel(model); break
        case 'comfyui-unload': await systemApi.unloadComfyVram(); break
      }
      await refresh()
    } catch (reason) {
      if (mounted.current) setActionError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      actionLock.current = false
      if (mounted.current) setPending(null)
    }
  }

  return { runtime, error: actionError ?? pollError, pending, refresh, runAction, clearError: () => { setActionError(null); setPollError(null) } }
}