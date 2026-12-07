// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'
import { ChatWorkspace } from './ChatWorkspace'

const health: ReturnType<typeof useOllamaHealth> = {
  status: { connected: false, message: 'offline', models: [] }, error: null, isStarting: false,
  refresh: vi.fn(), start: vi.fn(),
}

function setup(hasLaterMessage = false) {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  const approval = { status: 'pending', required_tools: ['web'], required_tool_labels: ['웹·쇼핑 검색'], original_prompt: '검색 요청' }
  const room = { name: '채팅', thread_id: 'room', model: 'gemma4:12b', persona: null, custom_prompt: null, selected_tools: [] as string[], tools: [], context: {}, messages: [
    { role: 'user', content: '검색 요청' },
    { role: 'assistant', content: '도구를 활성화할까요?', tool_approval: approval },
  ] }
  if (hasLaterMessage) room.messages.push({ role: 'user', content: '나중 요청', tool_approval: undefined as never })
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({ start(value) { controller = value } })
  const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
    if (url === '/api/chat/rooms') return Response.json({ rooms: { room }, active_room_id: 'room' })
    if (url === '/api/chat/rooms/room') return Response.json(room)
    if (url === '/api/chat/rooms/room/messages/1/tool-approval') {
      const request = JSON.parse(String(options?.body))
      if (request.action === 'decline') { approval.status = 'declined'; return Response.json(room) }
      approval.status = 'approved'
      room.selected_tools.push('web')
      return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } })
    }
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  render(<ChatWorkspace health={health} />)
  return { room, approval, controller, fetchMock }
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks() })

it('approves and streams the response without duplicating the user message', async () => {
  const { room, controller, fetchMock } = setup()
  fireEvent.click(await screen.findByRole('button', { name: '예, 활성화하고 진행' }))
  await screen.findByText('도구를 활성화하고 요청을 처리하는 중')
  expect(screen.getAllByText('검색 요청')).toHaveLength(1)
  expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/stream'))).toBe(false)
  room.messages.push({ role: 'assistant', content: '검색 결과', tool_approval: undefined as never })
  act(() => {
    controller.enqueue(new TextEncoder().encode('data: {"type":"text","payload":{"content":"검색 결과"}}\n\ndata: {"type":"done","payload":{}}\n\n'))
    controller.close()
  })
  await screen.findByText('웹·쇼핑 검색 도구가 채팅방에 영구 활성화되었습니다')
  await waitFor(() => expect(screen.getAllByText('검색 결과')).toHaveLength(1))
  expect(screen.getAllByText('검색 요청')).toHaveLength(1)
})

it('declines without enabling tools or running the agent', async () => {
  const { room, fetchMock } = setup()
  fireEvent.click(await screen.findByRole('button', { name: '아니오' }))
  await screen.findByText('도구 활성화를 취소했습니다')
  expect(room.selected_tools).toEqual([])
  expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/stream'))).toBe(false)
  expect(screen.queryByRole('button', { name: '예, 활성화하고 진행' })).toBeNull()
})

it('does not show actions on a pending message followed by another message', async () => {
  setup(true)
  await screen.findByText('나중 요청')
  expect(screen.queryByRole('button', { name: '예, 활성화하고 진행' })).toBeNull()
  expect(screen.queryByRole('button', { name: '아니오' })).toBeNull()
})