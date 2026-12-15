import { useState } from 'react'
import { codingApi } from '../api/coding'
import type { CodingStep } from '../types'
import { usePostStream } from './usePostStream'

export interface CodingRunRequest {
  prompt: string
  phase: 'plan' | 'act'
  approve_plan?: boolean
}

export interface CodingFinal {
  content: string
  steps_log: CodingStep[]
  stopped: boolean
  phase: 'plan' | 'act'
  verification?: string
}

export function useCodingAgentStream() {
  const stream = usePostStream()
  const [stepsLog, setStepsLog] = useState<CodingStep[]>([])
  const [finalResponse, setFinalResponse] = useState<CodingFinal | null>(null)

  async function run(workspaceId: string, taskId: string, request: CodingRunRequest): Promise<void> {
    if (stream.isActive()) throw new Error('A stream is already running')
    setStepsLog([])
    setFinalResponse(null)
    const url = `/api/coding/workspaces/${encodeURIComponent(workspaceId)}/tasks/${encodeURIComponent(taskId)}/run`
    await stream.run(url, request, () => codingApi.cancel(taskId), event => {
      const payload = event.payload
      if (event.type === 'tool_start') {
        const step: CodingStep = {
          step: Number(payload.step), tool: String(payload.tool),
          detail: String(payload.detail ?? ''), context: String(payload.context ?? ''), ok: null, summary: '',
        }
        setStepsLog(previous => [...previous, step])
      } else if (event.type === 'tool_end') {
        setStepsLog(previous => previous.map(step => step.step === payload.step
          ? { ...step, ok: payload.ok === true, summary: String(payload.summary ?? '') }
          : step))
      } else if (event.type === 'final') {
        const final = payload as unknown as CodingFinal
        setStepsLog(final.steps_log)
        setFinalResponse(final)
      }
    }, ['final'])
  }

  return { run, cancel: stream.cancel, isRunning: stream.isRunning, status: stream.status, error: stream.error, stepsLog, finalResponse }
}