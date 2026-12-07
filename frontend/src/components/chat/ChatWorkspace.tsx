import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { Check, ChevronDown, Menu, MessageSquare, Pencil, Plus, Send, Square, Trash2, X } from 'lucide-react'
import { chatApi } from '../../api/chat'
import { useChatStream } from '../../hooks/useChatStream'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'
import type { ChatBlock, ChatMessage, ChatRoom, JsonValue, ToolGroup } from '../../types'
import { StickyHeader } from '../layout/StickyHeader'
import { ArcReactor } from '../layout/NavigationRail'
import { MarkdownRenderer } from '../common/MarkdownRenderer'
import { ScrollToBottomButton } from '../common/ScrollToBottomButton'

const profiles = [
  { value: 'gemma4:12b', label: 'gemma4:12b' },
  { value: 'qwen3.5_9b_think_u', label: 'fredrezones55/Qwen3.5-Uncensored-HauhauCS-Aggressive:9b' },
  { value: 'qwen2.5_14b_instruct', label: 'qwen2.5:14b-instruct' },
]

const toolGroups: { value: ToolGroup; label: string }[] = [
  { value: 'browser', label: 'Browser' },
  { value: 'files', label: 'Files' },
  { value: 'web', label: 'Web' },
]

function errorText(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason)
}

function formatValue(value: JsonValue): string {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

function Blocks({ blocks, isUser }: { blocks: ChatBlock[]; isUser: boolean }) {
  return <div className="space-y-3">{blocks.map((block, index) => {
    if (block.type === 'text') return isUser ? <div key={index} className="whitespace-pre-wrap break-words">{block.content}</div> : <MarkdownRenderer key={index} content={block.content} />
    if (block.type === 'think') return <details key={index} className="group rounded border border-slate-200 bg-slate-50 text-sm">
      <summary className="flex cursor-pointer items-center justify-between gap-3 px-3 py-2 font-medium text-slate-600">생각<ChevronDown size={15} className="transition-transform group-open:rotate-180" /></summary>
      <div className="whitespace-pre-wrap break-words border-t border-slate-200 px-3 py-2 text-slate-600">{block.content}</div>
    </details>
    if (block.type !== 'tool') return null
    return <details key={index} className="group rounded border border-slate-200 bg-slate-50 text-sm">
      <summary className="flex cursor-pointer items-center justify-between gap-3 px-3 py-2 font-medium text-slate-600"><span className="break-all">도구: {block.name}</span><ChevronDown size={15} className="shrink-0 transition-transform group-open:rotate-180" /></summary>
      <div className="space-y-2 border-t border-slate-200 px-3 py-2 text-slate-600">
        <div><span className="font-medium">입력</span><pre className="mt-1 whitespace-pre-wrap break-all">{formatValue(block.args)}</pre></div>
        <div><span className="font-medium">결과</span><pre className="mt-1 whitespace-pre-wrap break-all">{formatValue(block.result)}</pre></div>
      </div>
    </details>
  })}</div>
}

function Message({ message }: { message: ChatMessage }) {
  if ('type' in message) return <div className="ml-9 max-w-3xl"><details className="rounded border border-slate-200 bg-white text-sm">
    <summary className="cursor-pointer px-3 py-2 font-medium text-slate-600">도구: {message.name}</summary>
    <pre className="whitespace-pre-wrap break-all border-t border-slate-200 px-3 py-2 text-slate-600">{formatValue(message.content)}</pre>
  </details></div>

  const isUser = message.role === 'user'
  return <div className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
    {!isUser && <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-sky-200 bg-sky-50 text-arc" title="J.A.R.V.I.S."><ArcReactor className="h-5 w-5" /></div>}
    <div className="min-w-0 max-w-[85%] sm:max-w-3xl">
      <div className={`mb-2 text-[11px] font-semibold ${isUser ? 'text-right text-slate-400' : 'text-slate-700'}`}>{isUser ? '나' : 'J.A.R.V.I.S.'}</div>
      <div className={`rounded-md border px-4 py-3 text-sm leading-6 shadow-xs ${isUser ? 'border-[#BAE6FD] bg-[#F0F9FF] text-slate-900' : 'border-line bg-white text-slate-800'}`}>
        {message.content && (isUser ? <div className="whitespace-pre-wrap break-words">{message.content}</div> : <MarkdownRenderer content={message.content} />)}
        {message.blocks && <Blocks blocks={message.blocks} isUser={isUser} />}
      </div>
    </div>
  </div>
}

export function ChatWorkspace({ health }: { health: ReturnType<typeof useOllamaHealth> }) {
  const stream = useChatStream()
  const [rooms, setRooms] = useState<Record<string, ChatRoom>>({})
  const [activeRoomId, setActiveRoomId] = useState<string | null>(null)
  const [profile, setProfile] = useState('gemma4:12b')
  const [draft, setDraft] = useState('')
  const [pendingMessage, setPendingMessage] = useState<{ roomId: string; content: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [editingRoomId, setEditingRoomId] = useState<string | null>(null)
  const [roomName, setRoomName] = useState('')
  const mounted = useRef(false)
  const operation = useRef(false)
  const cancelPromise = useRef<Promise<void> | null>(null)
  const liveBlocks = useRef<ChatBlock[]>([])
  const cancelledRun = useRef(false)
  const messagesEnd = useRef<HTMLDivElement>(null)
  const messagesContainer = useRef<HTMLDivElement>(null)
  const messagesContent = useRef<HTMLDivElement>(null)
  const followMessages = useRef(true)
  const activeRoom = activeRoomId ? rooms[activeRoomId] : undefined
  liveBlocks.current = stream.blocks

  useEffect(() => {
    mounted.current = true
    let current = true
    chatApi.getRooms().then(state => {
      if (!current) return
      setRooms(state.rooms)
      setActiveRoomId(state.active_room_id && state.rooms[state.active_room_id] ? state.active_room_id : Object.keys(state.rooms)[0] ?? null)
    }).catch(reason => { if (current) setError(errorText(reason)) })
      .finally(() => { if (current) setLoading(false) })
    return () => { current = false; mounted.current = false }
  }, [])

  useEffect(() => {
    followMessages.current = true
    messagesEnd.current?.scrollIntoView?.({ block: 'end' })
  }, [activeRoomId])

  useEffect(() => {
    if (followMessages.current) messagesEnd.current?.scrollIntoView?.({ block: 'end' })
  }, [activeRoom?.messages, pendingMessage, stream.blocks])

  async function mutate(action: () => Promise<void>) {
    if (operation.current) return
    operation.current = true
    setBusy(true)
    setError(null)
    try { await action() } catch (reason) { if (mounted.current) setError(errorText(reason)) }
    finally { operation.current = false; if (mounted.current) setBusy(false) }
  }

  async function reloadRoom(roomId: string) {
    const room = await chatApi.getRoom(roomId)
    if (cancelledRun.current && liveBlocks.current.length > 0) {
      const lastMessage = room.messages[room.messages.length - 1]
      const savedBlocks = lastMessage && 'role' in lastMessage && lastMessage.role === 'assistant' ? lastMessage.blocks : undefined
      const saved = liveBlocks.current.every((block, index) => {
        const savedBlock = savedBlocks?.[index]
        if (!savedBlock || block.type !== savedBlock.type) return false
        if (block.type === 'tool' && savedBlock.type === 'tool') {
          return block.name === savedBlock.name && (block.result === '' || JSON.stringify(block.result) === JSON.stringify(savedBlock.result))
        }
        return 'content' in block && 'content' in savedBlock && savedBlock.content.startsWith(block.content)
      })
      if (!saved) throw new Error('서버에서 대화 기록을 저장 중입니다. 잠시 후 다시 불러오세요.')
    }
    if (mounted.current) {
      setRooms(previous => ({ ...previous, [roomId]: room }))
      setPendingMessage(null)
    }
  }

  function createRoom() {
    void mutate(async () => {
      const result = await chatApi.createRoom({ name: '새 채팅' })
      if (!mounted.current) return
      setRooms(previous => ({ ...previous, [result.room_id]: result.room }))
      setActiveRoomId(result.room_id)
      setEditingRoomId(null)
      setSidebarOpen(false)
    })
  }

  function renameRoom(roomId: string) {
    const name = roomName.trim()
    if (!name) { setError('채팅 이름을 입력하세요.'); return }
    void mutate(async () => {
      const room = await chatApi.updateRoom(roomId, { name })
      if (!mounted.current) return
      setRooms(previous => ({ ...previous, [roomId]: room }))
      setEditingRoomId(null)
    })
  }

  function deleteRoom(roomId: string) {
    if (!window.confirm(`"${rooms[roomId].name}" 채팅을 삭제하시겠습니까?`)) return
    void mutate(async () => {
      await chatApi.deleteRoom(roomId)
      if (!mounted.current) return
      setRooms(previous => {
        const remaining = { ...previous }
        delete remaining[roomId]
        return remaining
      })
      if (activeRoomId === roomId) setActiveRoomId(Object.keys(rooms).find(id => id !== roomId) ?? null)
      setEditingRoomId(null)
    })
  }

  function toggleTool(tool: ToolGroup) {
    if (!activeRoomId || !activeRoom) return
    const selected_tools = activeRoom.selected_tools.includes(tool)
      ? activeRoom.selected_tools.filter(item => item !== tool)
      : [...activeRoom.selected_tools, tool]
    void mutate(async () => {
      const room = await chatApi.updateRoom(activeRoomId, { selected_tools })
      if (mounted.current) setRooms(previous => ({ ...previous, [activeRoomId]: room }))
    })
  }

  function sendMessage(event?: FormEvent) {
    event?.preventDefault()
    const content = draft.trim()
    if (!activeRoomId || !content || operation.current || pendingMessage) return
    const roomId = activeRoomId
    operation.current = true
    cancelPromise.current = null
    cancelledRun.current = false
    setBusy(true)
    setError(null)
    setDraft('')
    setPendingMessage({ roomId, content })
    void (async () => {
      try { await stream.run(roomId, { message: content, profile_key: profile }) }
      catch (reason) { if (mounted.current) setError(errorText(reason)) }
      finally {
        if (cancelPromise.current) await cancelPromise.current
        try { await reloadRoom(roomId) }
        catch (reason) { if (mounted.current) setError(previous => [previous, `대화 기록을 불러오지 못했습니다: ${errorText(reason)}`].filter(Boolean).join('\n')) }
        operation.current = false
        if (mounted.current) { setBusy(false); setCancelling(false) }
      }
    })()
  }

  function cancelStream() {
    if (cancelPromise.current || !stream.isRunning) return
    cancelledRun.current = true
    setCancelling(true)
    cancelPromise.current = stream.cancel().catch(reason => {
      if (mounted.current) setError(`중단 요청 실패: ${errorText(reason)}`)
    })
  }

  function handleDraftKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      sendMessage()
    }
  }

  const liveMessage = pendingMessage?.roomId === activeRoomId ? pendingMessage : null

  return <div className="flex h-full min-h-0 overflow-hidden bg-slate-50 text-slate-900">
    {sidebarOpen && <button type="button" className="fixed inset-0 z-30 bg-black/30 md:hidden" onClick={() => setSidebarOpen(false)} aria-label="사이드바 닫기" title="사이드바 닫기" />}
    <aside data-ui="side-chats-panel" className={`fixed inset-y-0 left-0 z-40 flex w-[260px] shrink-0 flex-col border-r border-slate-200 bg-white transition-transform md:static md:translate-x-0 ${sidebarOpen ? 'translate-x-0' : '-translate-x-full'}`} aria-label="채팅 사이드바">
      <div data-ui="side-chats-header" className="flex h-16 items-center gap-2 border-b border-slate-200 px-4">
        <span className="flex-1 text-[11px] font-bold text-slate-500">CHATS</span>
        <button type="button" onClick={createRoom} disabled={busy || loading || !!pendingMessage} className="flex h-9 items-center gap-1.5 rounded-md border border-stark bg-white px-2.5 text-sm font-semibold text-amber-700 hover:bg-amber-50 disabled:opacity-40" title="새 채팅" aria-label="새 채팅"><Plus size={16} /> 새 채팅</button>
        <button type="button" onClick={() => setSidebarOpen(false)} className="rounded p-2 text-slate-500 hover:bg-slate-100 md:hidden" title="사이드바 닫기" aria-label="사이드바 닫기"><X size={17} /></button>
      </div>
      <div data-ui="side-chats-list" className="min-h-0 flex-1 overflow-y-auto px-2 py-3">
        {loading && <p className="px-2 text-sm text-slate-500">채팅을 불러오는 중...</p>}
        {!loading && Object.entries(rooms).map(([roomId, room]) => <div key={roomId} className={`group mb-1 flex min-w-0 items-center gap-1 rounded-md ${roomId === activeRoomId ? 'border-l-2 border-stark bg-amber-50 text-amber-800' : 'border-l-2 border-transparent hover:bg-slate-50'}`}>
          {editingRoomId === roomId ? <form className="flex min-w-0 flex-1 items-center gap-1 p-1" onSubmit={event => { event.preventDefault(); renameRoom(roomId) }}>
            <input autoFocus aria-label="채팅 이름" value={roomName} onChange={event => setRoomName(event.target.value)} onKeyDown={event => { if (event.key === 'Escape') setEditingRoomId(null) }} className="min-w-0 flex-1 rounded border border-sky-300 bg-white px-2 py-1 text-sm outline-none focus:ring-2 focus:ring-sky-200" />
            <button type="submit" disabled={busy} className="rounded p-1.5 hover:bg-white disabled:opacity-40" title="이름 저장" aria-label="이름 저장"><Check size={15} /></button>
            <button type="button" onClick={() => setEditingRoomId(null)} className="rounded p-1.5 hover:bg-white" title="이름 변경 취소" aria-label="이름 변경 취소"><X size={15} /></button>
          </form> : <>
            <button type="button" disabled={busy || !!pendingMessage} onClick={() => { setActiveRoomId(roomId); setSidebarOpen(false); setError(null) }} aria-current={roomId === activeRoomId ? 'page' : undefined} title={room.name} className="flex min-w-0 flex-1 items-center gap-2 px-2 py-2.5 text-left text-sm disabled:opacity-50"><MessageSquare size={15} className="shrink-0 text-slate-400" /><span className="truncate">{room.name}</span></button>
            <button type="button" disabled={busy || !!pendingMessage} onClick={() => { setRoomName(room.name); setEditingRoomId(roomId) }} title={`${room.name} 이름 변경`} aria-label={`${room.name} 이름 변경`} className="rounded p-1.5 text-slate-500 hover:bg-white disabled:opacity-40"><Pencil size={14} /></button>
            <button type="button" disabled={busy || !!pendingMessage} onClick={() => deleteRoom(roomId)} title={`${room.name} 삭제`} aria-label={`${room.name} 삭제`} className="mr-1 rounded p-1.5 text-slate-500 hover:bg-white hover:text-red-700 disabled:opacity-40"><Trash2 size={14} /></button>
          </>}
        </div>)}
      </div>
      <div className="border-t border-slate-200 px-4 py-4">
        <div className="mb-3 text-xs font-semibold uppercase text-slate-500">도구</div>
        <div className="space-y-2">{toolGroups.map(tool => <label key={tool.value} className="flex items-center justify-between gap-3 text-sm text-slate-700">
          <span>{tool.label}</span><input type="checkbox" checked={activeRoom?.selected_tools.includes(tool.value) ?? false} disabled={!activeRoom || busy || !!pendingMessage} onChange={() => toggleTool(tool.value)} title={`${tool.label} 도구 사용`} aria-label={`${tool.label} 도구 사용`} className="h-4 w-4 accent-cyan-700 disabled:opacity-40" />
        </label>)}</div>
      </div>
      <div className="border-t border-slate-200 px-4 py-3 text-[10px] font-semibold text-slate-400">J.A.R.V.I.S. <span className="float-right">LOCAL FIRST</span></div>
    </aside>
    <main data-ui="chat-main-pane" className="flex min-w-0 flex-1 flex-col">
      <StickyHeader breadcrumb={activeRoom?.name ?? '채팅'} model={profile} models={profiles} onModelChange={value => { if (!operation.current && !pendingMessage) setProfile(value) }} actions={<button type="button" onClick={() => setSidebarOpen(true)} className="rounded p-2 text-slate-600 hover:bg-slate-100 md:hidden" title="채팅 목록 열기" aria-label="채팅 목록 열기"><Menu size={19} /></button>} />
      {error && <div role="alert" className="flex items-start gap-3 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"><span className="min-w-0 flex-1 break-words">{error}</span><button type="button" onClick={() => setError(null)} title="오류 닫기" aria-label="오류 닫기" className="rounded p-1 hover:bg-red-100"><X size={15} /></button></div>}
      <div ref={messagesContainer} data-ui="chat-message-stream" onScroll={event => { const container = event.currentTarget; followMessages.current = container.scrollHeight - container.scrollTop - container.clientHeight <= 24 }} className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        <div ref={messagesContent} className="mx-auto flex max-w-4xl flex-col gap-5">
          {activeRoom?.messages.map((message, index) => <Message key={index} message={message} />)}
          {liveMessage && <><Message message={{ role: 'user', content: liveMessage.content }} /><Message message={{ role: 'assistant', blocks: stream.blocks }} /></>}
          {!loading && !activeRoom && <p className="text-center text-sm text-slate-500">채팅을 선택하거나 새 채팅을 만드세요.</p>}
          <div ref={messagesEnd} />
        </div>
      </div>
      <div data-ui="chat-input-bar" className="relative border-t border-slate-200 bg-white px-4 py-4 sm:px-6">
        <ScrollToBottomButton containerRef={messagesContainer} contentRef={messagesContent} />
        <div className="mx-auto max-w-4xl">
          {pendingMessage && !busy && <button type="button" onClick={() => void mutate(() => reloadRoom(pendingMessage.roomId))} className="mb-2 text-sm font-medium text-cyan-700 underline" title="대화 기록 다시 불러오기">대화 기록 다시 불러오기</button>}
          <form onSubmit={sendMessage} className="flex items-end gap-2 rounded-lg border border-slate-300 bg-white p-2 focus-within:border-cyan-600 focus-within:ring-2 focus-within:ring-cyan-100">
            <textarea value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={handleDraftKeyDown} disabled={!activeRoom || !!pendingMessage} rows={2} placeholder="메시지 입력" aria-label="메시지 입력" className="max-h-48 min-h-12 min-w-0 flex-1 resize-y bg-transparent px-2 py-1.5 text-sm outline-none disabled:opacity-50" />
            {stream.isRunning ? <button type="button" onClick={cancelStream} disabled={cancelling} title="생성 중단" aria-label="생성 중단" className="flex h-10 w-10 shrink-0 items-center justify-center rounded bg-stop text-white hover:bg-red-700 disabled:opacity-40"><Square size={16} fill="currentColor" /></button> : <button type="submit" disabled={!activeRoom || !draft.trim() || busy || !!pendingMessage} title="메시지 전송" aria-label="메시지 전송" className="flex h-10 w-10 shrink-0 items-center justify-center rounded bg-stark text-slate-900 hover:bg-amber-500 disabled:opacity-40"><Send size={17} /></button>}
          </form>
        </div>
      </div>
      <footer role="status" className="flex min-h-8 items-center gap-2 border-t border-line bg-white px-5 text-xs text-slate-500"><span className={`h-1.5 w-1.5 rounded-full ${health.status?.connected && !health.error ? 'bg-arc' : 'bg-slate-400'}`} />Ollama {health.status?.connected && !health.error ? '연결됨' : '연결 안 됨'}</footer>
    </main>
  </div>
}

export default ChatWorkspace