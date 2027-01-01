import { useState } from 'react'
import { chatApi } from '../api/chat'
import type { ChatBlock, JsonValue } from '../types'
import { usePostStream } from './usePostStream'

export interface ChatRunRequest {
  message: string
  profile_key?: string
}

export function useChatStream() {
  const stream = usePostStream()
  const [blocks, setBlocks] = useState<ChatBlock[]>([])
  const [workspaceUpdate, setWorkspaceUpdate] = useState<{ roomId: string; sequence: number } | null>(null)

  async function run(roomId: string, request: ChatRunRequest): Promise<void> {
    return runStream(roomId, `/api/chat/rooms/${encodeURIComponent(roomId)}/stream`, request)
  }

  async function approve(roomId: string, messageIndex: number): Promise<void> {
    return runStream(roomId, `/api/chat/rooms/${encodeURIComponent(roomId)}/messages/${messageIndex}/tool-approval`, { action: 'approve' })
  }

  async function runStream(roomId: string, url: string, request: unknown): Promise<void> {
    if (stream.isActive()) throw new Error('A stream is already running')
    setBlocks([])
    await stream.run(url, request, () => chatApi.cancel(roomId), event => {
      const payload = event.payload
      if (['text', 'text_chunk', 'think', 'thinking_chunk', 'thinking_limit_reached'].includes(event.type)) {
        const kind = event.type === 'text' || event.type === 'text_chunk' ? 'text' : 'think'
        const content = event.type === 'thinking_limit_reached'
          ? `\n\n[${String(payload.content ?? '').trim()}]` : String(payload.content ?? '')
        setBlocks(previous => {
          const last = previous[previous.length - 1]
          if (last && last.type === kind) return [...previous.slice(0, -1), { ...last, content: last.content + content }]
          return [...previous, { type: kind, content }]
        })
      } else if (event.type === 'tool_start') {
        setBlocks(previous => [...previous, { type: 'tool', name: String(payload.name), args: (payload.args ?? {}) as Record<string, JsonValue>, result: '' }])
      } else if (event.type === 'workspace_updated') {
        setWorkspaceUpdate(previous => ({ roomId, sequence: (previous?.sequence ?? 0) + 1 }))
      } else if (event.type === 'tool_end') {
        setBlocks(previous => {
          let index = previous.length - 1
          while (index >= 0) {
            const block = previous[index]
            if (block.type === 'tool' && block.name === payload.name && block.result === '') break
            index -= 1
          }
          const result = (payload.result ?? '') as JsonValue
          if (index < 0) return [...previous, { type: 'tool', name: String(payload.name), args: {}, result }]
          return previous.map((block, position) => position === index && block.type === 'tool' ? { ...block, result } : block)
        })
      }
    }, ['done'])
  }

  return { run, approve, cancel: stream.cancel, isRunning: stream.isRunning, status: stream.status, error: stream.error, blocks, workspaceUpdate }
}