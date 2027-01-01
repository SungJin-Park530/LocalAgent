// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ChatWorkspace } from './ChatWorkspace'
import { NavigationRail } from '../layout/NavigationRail'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'

const health: ReturnType<typeof useOllamaHealth> = {
  status: { connected: false, message: 'offline', models: [] },
  error: null,
  isStarting: false,
  refresh: vi.fn(),
  start: vi.fn().mockResolvedValue({ status: 'starting', message: '', models: [] }),
}

beforeEach(() => { vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} }) })
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks() })

it('opens the dashboard from the first navigation item', () => {
  const changeMode = vi.fn()
  render(<NavigationRail mode="chat" onModeChange={changeMode} />)
  const items = screen.getByRole('navigation').querySelectorAll('button')
  expect(items[0].getAttribute('aria-label')).toBe('대시보드')
  fireEvent.click(items[0])
  expect(changeMode).toHaveBeenCalledWith('dashboard')
})

it('manages rooms and streams an Enter submission without duplicating saved messages', async () => {
  const room = { name: '첫 대화', thread_id: 'room_1', persona: null, custom_prompt: null, selected_tools: [] as string[], tools: [], messages: [] as unknown[], context: {} }
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const responseStream = new ReadableStream<Uint8Array>({ start(value) { controller = value } })
  const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
    const method = options?.method ?? 'GET'
    if (url === '/api/chat/options') return Response.json({ default_model: 'gemma4:12b', model_profiles: [{ key: 'gemma4:12b', name: 'gemma4:12b' }], personas: [], custom_prompts: [] })
    if (url === '/api/chat/rooms' && method === 'GET') return Response.json({ rooms: { room_1: room }, active_room_id: 'room_1' })
    if (url === '/api/chat/rooms' && method === 'POST') return Response.json({ room_id: 'room_2', room: { ...room, name: '새 채팅', thread_id: 'room_2' } })
    if (url === '/api/chat/rooms/room_1' && method === 'PATCH') {
      Object.assign(room, JSON.parse(String(options?.body)))
      return Response.json(room)
    }
    if (url === '/api/chat/rooms/room_1/stream') return new Response(responseStream, { headers: { 'Content-Type': 'text/event-stream' } })
    if (url === '/api/chat/rooms/room_1') return Response.json(room)
    throw new Error(`Unexpected request: ${method} ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  render(<ChatWorkspace health={health} />)
  fireEvent.click(await screen.findByRole('button', { name: '첫 대화 메뉴' }))
  fireEvent.click(screen.getByRole('menuitem', { name: '이름 변경' }))
  fireEvent.change(screen.getByLabelText('채팅 이름'), { target: { value: '변경된 대화' } })
  fireEvent.click(screen.getByRole('button', { name: '이름 저장' }))
  fireEvent.click(await screen.findByRole('button', { name: '변경된 대화 메뉴' }))
  fireEvent.click(screen.getByRole('menuitem', { name: '방 설정' }))
  await screen.findByRole('button', { name: '저장하기' })
  expect(screen.queryByRole('checkbox', { name: /Web/ })).toBeNull()
  expect(room.selected_tools).toEqual([])
  await waitFor(() => expect(screen.getByRole('button', { name: '저장하기' })).not.toHaveProperty('disabled', true))
  fireEvent.click(screen.getByRole('button', { name: '저장하기' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: '저장하기' })).toBeNull())
  expect(room.selected_tools).toEqual([])
  const input = screen.getByLabelText('메시지 입력')
  fireEvent.change(input, { target: { value: '안녕하세요' } })
  fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })
  expect(fetchMock.mock.calls.filter(([url]) => url.endsWith('/stream'))).toHaveLength(0)
  fireEvent.keyDown(input, { key: 'Enter' })
  await screen.findByRole('button', { name: '생성 중단' })
  act(() => controller.enqueue(new TextEncoder().encode('data: {"type":"text","payload":{"content":"반갑습니다"}}\n\n')))
  await screen.findByText('반갑습니다')
  room.messages = [{ role: 'user', content: '안녕하세요' }, { role: 'assistant', blocks: [{ type: 'text', content: '반갑습니다' }] }]
  act(() => { controller.enqueue(new TextEncoder().encode('data: {"type":"done","payload":{}}\n\n')); controller.close() })
  await waitFor(() => expect(screen.getAllByText('반갑습니다')).toHaveLength(1))
  await waitFor(() => expect(screen.getByRole('button', { name: '새 채팅' })).not.toHaveProperty('disabled', true))
  fireEvent.click(screen.getByRole('button', { name: '새 채팅' }))
  await waitFor(() => expect(screen.getByRole('button', { name: '생성하기' })).not.toHaveProperty('disabled', true))
  fireEvent.click(screen.getByRole('button', { name: '생성하기' }))
  await screen.findByRole('button', { name: '새 채팅 메뉴' })
})

it('sends a cancellation request and restores persisted partial chat', async () => {
  const room = { name: '채팅', thread_id: 'room_1', persona: null, custom_prompt: null, selected_tools: [], tools: [], messages: [] as unknown[], context: {} }
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({ start(value) { controller = value } })
  const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
    if (url === '/api/chat/rooms') return Response.json({ rooms: { room_1: room }, active_room_id: 'room_1' })
    if (url.endsWith('/stream')) {
      options?.signal?.addEventListener('abort', () => controller.error(new DOMException('Aborted', 'AbortError')))
      return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } })
    }
    if (url.endsWith('/cancel')) {
      room.messages = [{ role: 'user', content: '질문' }, { role: 'assistant', blocks: [{ type: 'text', content: '진행 중' }] }]
      return Response.json({ cancelled: true })
    }
    if (url === '/api/chat/rooms/room_1') return Response.json(room)
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  render(<ChatWorkspace health={health} />)
  const input = await screen.findByLabelText('메시지 입력')
  fireEvent.change(input, { target: { value: '질문' } })
  fireEvent.keyDown(input, { key: 'Enter' })
  await screen.findByRole('button', { name: '생성 중단' })
  act(() => controller.enqueue(new TextEncoder().encode('data: {"type":"text","payload":{"content":"진행 중"}}\n\n')))
  await screen.findByText('진행 중')
  fireEvent.click(screen.getByRole('button', { name: '생성 중단' }))
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/cancel'))).toBe(true))
  await waitFor(() => expect(screen.getAllByText('진행 중')).toHaveLength(1))
  await waitFor(() => expect(screen.getByRole('button', { name: '새 채팅' })).not.toHaveProperty('disabled', true))
})

it('shows the backend error when a default room cannot be deleted', async () => {
  const room = { name: '기본 방', thread_id: 'room_chat', persona: null, custom_prompt: null, selected_tools: [], tools: [], messages: [], context: {} }
  vi.stubGlobal('confirm', vi.fn(() => true))
  vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => {
    if (url === '/api/chat/rooms') return Response.json({ rooms: { room_chat: room }, active_room_id: 'room_chat' })
    if (options?.method === 'DELETE') return Response.json({ detail: 'Default rooms cannot be deleted' }, { status: 409 })
    throw new Error(`Unexpected request: ${url}`)
  }))
  render(<ChatWorkspace health={health} />)
  fireEvent.click(await screen.findByRole('button', { name: '기본 방 메뉴' }))
  fireEvent.click(screen.getByRole('menuitem', { name: '삭제' }))
  expect((await screen.findByRole('alert')).textContent).toContain('Default rooms cannot be deleted')
})

it('renders assistant Markdown while preserving user text', async () => {
  const room = {
    name: '채팅', thread_id: 'room_chat', persona: null, custom_prompt: null, selected_tools: [], tools: [], context: {},
    messages: [
      { role: 'user', content: '**사용자 원문**' },
      { role: 'assistant', content: '# 기존 응답' },
      { role: 'assistant', blocks: [{ type: 'text', content: '**블록 응답**' }] },
    ],
  }
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ rooms: { room_chat: room }, active_room_id: 'room_chat' })))
  render(<ChatWorkspace health={health} />)
  expect((await screen.findByRole('heading', { name: '기존 응답' })).tagName).toBe('H1')
  expect(screen.getByText('블록 응답').tagName).toBe('STRONG')
  expect(screen.getByText('**사용자 원문**').tagName).not.toBe('STRONG')
})

it('preserves old chat text without showing legacy approval controls', async () => {
  const room = { name: '채팅', thread_id: 'room', model: 'gemma4:12b', persona: null, custom_prompt: null, selected_tools: [], tools: [], context: {}, messages: [{ role: 'assistant', content: '기존 기록', tool_approval: { status: 'pending', required_tools: ['web'], required_tool_labels: ['웹'], original_prompt: '검색' } }] }
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ rooms: { room }, active_room_id: 'room' })))
  render(<ChatWorkspace health={health} />)
  await screen.findByText('기존 기록')
  expect(screen.queryByRole('button', { name: '요청 취소' })).toBeNull()
  expect(screen.queryByRole('button', { name: '예, 활성화하고 진행' })).toBeNull()
})