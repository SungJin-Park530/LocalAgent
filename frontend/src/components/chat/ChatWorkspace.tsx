import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown, LoaderCircle, Menu, MessageSquare, MoreVertical, Pencil, Plus, Send, Settings2, Square, Trash2, X } from 'lucide-react'
import { chatApi } from '../../api/chat'
import { messagesApi } from '../../api/messages'
import { useChatStream } from '../../hooks/useChatStream'
import { useSidebarDrawer } from '../../hooks/useSidebarDrawer'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'
import type { ChatBlock, ChatMessage, ChatRoom, JsonValue, MessageFeedback } from '../../types'
import { StickyHeader } from '../layout/StickyHeader'
import { ArcReactor } from '../layout/NavigationRail'
import { MarkdownRenderer } from '../common/MarkdownRenderer'
import { ScrollToBottomButton } from '../common/ScrollToBottomButton'
import { ChatRoomSettingsModal } from './ChatRoomSettingsModal'
import { MessageActionBar } from './MessageActionBar'
import type { RoomSettingsDraft } from './ChatRoomSettingsModal'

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

function Message({ message, showApproval = false, approvalBusy = false, onApproval, onFeedback }: { message: ChatMessage; showApproval?: boolean; approvalBusy?: boolean; onApproval?: (action: 'approve' | 'decline') => void; onFeedback?: (next: MessageFeedback) => void }) {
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
        {message.tool_approval?.status === 'pending' && showApproval && <div data-ui="tool-approval-actions" className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3">
          <span className="group relative"><button data-ui="tool-approve-btn" type="button" disabled={approvalBusy} onClick={() => onApproval?.('approve')} title="이 채팅방 설정에 해당 도구가 영구적으로 추가되며, 채팅방 설정에서 언제든 다시 변경할 수 있습니다." className="flex items-center gap-1.5 rounded-md bg-amber-500 px-3 py-1.5 text-xs font-semibold text-slate-900 hover:bg-amber-400 disabled:opacity-50">{approvalBusy && <LoaderCircle size={14} className="animate-spin" />}예, 활성화하고 진행</button><span role="tooltip" className="pointer-events-none absolute bottom-full left-0 z-20 mb-2 hidden w-64 max-w-[70vw] rounded bg-slate-800 px-2 py-1.5 text-xs font-normal text-white shadow-lg group-hover:block group-focus-within:block">이 채팅방 설정에 해당 도구가 영구적으로 추가되며, 채팅방 설정에서 언제든 다시 변경할 수 있습니다.</span></span>
          <button data-ui="tool-decline-btn" type="button" disabled={approvalBusy} onClick={() => onApproval?.('decline')} title="도구를 켜지 않고 작업을 취소합니다." className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">아니오</button>
        </div>}
        {(message.tool_approval?.status === 'approved' || message.tool_approval?.status === 'declined') && <div data-ui="tool-approval-badge" className={`mt-3 flex items-start gap-1.5 border-t border-slate-200 pt-3 text-xs ${message.tool_approval.status === 'approved' ? 'text-emerald-700' : 'text-slate-500'}`}>{message.tool_approval.status === 'approved' ? <><Check size={14} className="shrink-0" /><span>{message.tool_approval.required_tool_labels.join(', ')} 도구가 채팅방에 영구 활성화되었습니다</span></> : <><X size={14} className="shrink-0" /><span>도구 활성화를 취소했습니다</span></>}</div>}
      </div>
      {!isUser && <MessageActionBar messageId={message.id ?? ''} role="assistant" content={[message.content, ...(message.blocks ?? []).filter(block => block.type === 'text').map(block => 'content' in block ? block.content : '')].filter(Boolean).join('\n\n')} feedback={message.feedback ?? null} onFeedbackChange={onFeedback} disabled={approvalBusy || !message.id} />}
    </div>
  </div>
}

export function ChatWorkspace({ health }: { health: ReturnType<typeof useOllamaHealth> }) {
  const stream = useChatStream()
  const [rooms, setRooms] = useState<Record<string, ChatRoom>>({})
  const [activeRoomId, setActiveRoomId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [pendingMessage, setPendingMessage] = useState<{ roomId: string; content: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useSidebarDrawer()
  const [editingRoomId, setEditingRoomId] = useState<string | null>(null)
  const [roomName, setRoomName] = useState('')
  const [roomMenu, setRoomMenu] = useState<{ roomId: string; top: number; left: number } | null>(null)
  const [settings, setSettings] = useState<{ mode: 'create' } | { mode: 'edit'; roomId: string } | null>(null)
  const menuTrigger = useRef<HTMLButtonElement | null>(null)
  const menuRef = useRef<HTMLDivElement>(null)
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
    if (!roomMenu) return
    menuRef.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus()
    function handlePointerDown(event: PointerEvent) {
      const target = event.target
      if (target instanceof Node && (menuRef.current?.contains(target) || menuTrigger.current?.contains(target))) return
      setRoomMenu(null)
    }
    function handleKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        setRoomMenu(null)
        menuTrigger.current?.focus()
      } else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
        const items = Array.from(menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [])
        if (!items.length) return
        event.preventDefault()
        const current = items.indexOf(document.activeElement as HTMLButtonElement)
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (current + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
        items[next].focus()
      } else if (event.key === 'Tab') {
        setRoomMenu(null)
      }
    }
    function closeMenu() { setRoomMenu(null) }
    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    window.addEventListener('scroll', closeMenu, true)
    window.addEventListener('resize', closeMenu)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
      window.removeEventListener('scroll', closeMenu, true)
      window.removeEventListener('resize', closeMenu)
    }
  }, [roomMenu])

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

  async function saveSettings(values: RoomSettingsDraft) {
    if (!settings || operation.current) throw new Error('다른 작업이 진행 중입니다.')
    operation.current = true
    setBusy(true)
    setError(null)
    try {
      if (settings.mode === 'create') {
        const result = await chatApi.createRoom(values)
        if (!mounted.current) return
        setRooms(previous => ({ ...previous, [result.room_id]: result.room }))
        setActiveRoomId(result.room_id)
        setEditingRoomId(null)
        setSidebarOpen(false)
      } else {
        const roomId = settings.roomId
        await chatApi.updateRoom(roomId, values)
        const room = await chatApi.getRoom(roomId)
        if (!mounted.current) return
        setRooms(previous => ({ ...previous, [roomId]: room }))
      }
      setSettings(null)
    } finally {
      operation.current = false
      if (mounted.current) setBusy(false)
    }
  }

  function renameRoom(roomId: string) {
    const name = roomName.trim()
    if (!name) { setError('채팅 이름을 입력하세요.'); return }
    void mutate(async () => {
      await chatApi.updateRoom(roomId, { name })
      const room = await chatApi.getRoom(roomId)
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
      try { await stream.run(roomId, { message: content }) }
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

  function decideApproval(messageIndex: number, action: 'approve' | 'decline') {
    if (!activeRoomId || operation.current || pendingMessage) return
    const roomId = activeRoomId
    if (action === 'decline') {
      void mutate(async () => {
        await chatApi.declineToolApproval(roomId, messageIndex)
        const room = await chatApi.getRoom(roomId)
        if (mounted.current) setRooms(previous => ({ ...previous, [roomId]: room }))
      })
      return
    }
    operation.current = true
    cancelPromise.current = null
    cancelledRun.current = false
    setBusy(true)
    setError(null)
    setPendingMessage({ roomId, content: null })
    void (async () => {
      try { await stream.approve(roomId, messageIndex) }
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

  function updateFeedback(messageId: string, feedback: MessageFeedback) {
    const roomId = activeRoomId
    if (!roomId) return
    void mutate(async () => {
      const result = await messagesApi.updateFeedback(messageId, feedback)
      setRooms(previous => {
        const room = previous[roomId]
        if (!room) return previous
        return { ...previous, [roomId]: { ...room, messages: room.messages.map(item => 'role' in item && item.id === messageId ? { ...item, feedback: result.feedback } : item) } }
      })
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
    {sidebarOpen && <button type="button" className="fixed inset-0 z-30 bg-black/30 lg:hidden" onClick={() => setSidebarOpen(false)} aria-label="사이드바 닫기" title="사이드바 닫기" />}
    <aside data-ui="side-chats-panel" className={`fixed inset-y-0 left-0 z-40 flex w-[260px] shrink-0 flex-col border-r border-slate-200 bg-white transition-transform lg:static lg:translate-x-0 ${sidebarOpen ? 'translate-x-0' : '-translate-x-full'}`} aria-label="채팅 사이드바">
      <div data-ui="side-chats-header" className="flex h-16 items-center gap-2 border-b border-slate-200 px-4">
        <span className="flex-1 text-[11px] font-bold text-slate-500">CHATS</span>
        <button data-ui="chat-room-create-btn" type="button" onClick={() => setSettings({ mode: 'create' })} disabled={busy || loading || !!pendingMessage} className="flex h-9 items-center gap-1.5 rounded-md border border-stark bg-white px-2.5 text-sm font-semibold text-amber-700 hover:bg-amber-50 disabled:opacity-40" title="새 채팅" aria-label="새 채팅"><Plus size={16} /> 새 채팅</button>
        <button data-ui="chat-sidebar-close-btn" type="button" onClick={() => setSidebarOpen(false)} className="rounded p-2 text-slate-500 hover:bg-slate-100 lg:hidden" title="사이드바 닫기" aria-label="사이드바 닫기"><X size={17} /></button>
      </div>
      <div data-ui="side-chats-list" className="min-h-0 flex-1 overflow-y-auto px-2 py-3">
        {loading && <p className="px-2 text-sm text-slate-500">채팅을 불러오는 중...</p>}
        {!loading && Object.entries(rooms).map(([roomId, room]) => <div key={roomId} className={`group mb-1 flex min-w-0 items-center gap-1 rounded-md ${roomId === activeRoomId ? 'border-l-2 border-stark bg-amber-50 text-amber-800' : 'border-l-2 border-transparent hover:bg-slate-50'}`}>
          {editingRoomId === roomId ? <form className="flex min-w-0 flex-1 items-center gap-1 p-1" onSubmit={event => { event.preventDefault(); renameRoom(roomId) }}>
            <input autoFocus aria-label="채팅 이름" value={roomName} onChange={event => setRoomName(event.target.value)} onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setEditingRoomId(null) } }} className="min-w-0 flex-1 rounded border border-sky-300 bg-white px-2 py-1 text-sm outline-none focus:ring-2 focus:ring-sky-200" />
            <button type="submit" disabled={busy} className="rounded p-1.5 hover:bg-white disabled:opacity-40" title="이름 저장" aria-label="이름 저장"><Check size={15} /></button>
            <button type="button" onClick={() => setEditingRoomId(null)} className="rounded p-1.5 hover:bg-white" title="이름 변경 취소" aria-label="이름 변경 취소"><X size={15} /></button>
          </form> : <>
            <button type="button" disabled={busy || !!pendingMessage} onClick={() => { setActiveRoomId(roomId); setSidebarOpen(false); setError(null) }} aria-current={roomId === activeRoomId ? 'page' : undefined} title={room.name} className="flex min-w-0 flex-1 items-center gap-2 px-2 py-2.5 text-left text-sm disabled:opacity-50"><MessageSquare size={15} className="shrink-0 text-slate-400" /><span className="truncate">{room.name}</span></button>
            <button data-ui="chat-room-more-btn" type="button" disabled={busy || !!pendingMessage} onClick={event => {
              if (roomMenu?.roomId === roomId) { setRoomMenu(null); return }
              menuTrigger.current = event.currentTarget
              const bounds = event.currentTarget.getBoundingClientRect()
              setRoomMenu({ roomId, top: Math.max(8, Math.min(bounds.bottom + 4, window.innerHeight - 132)), left: Math.max(8, Math.min(bounds.right - 176, window.innerWidth - 184)) })
            }} title={`${room.name} 메뉴`} aria-label={`${room.name} 메뉴`} aria-haspopup="menu" aria-expanded={roomMenu?.roomId === roomId} className={`mr-1 rounded p-1.5 text-slate-500 transition-opacity hover:bg-white focus:opacity-100 group-hover:opacity-100 group-focus-within:opacity-100 [@media(hover:none)]:opacity-100 disabled:opacity-40 ${roomMenu?.roomId === roomId ? 'opacity-100' : 'opacity-0'}`}><MoreVertical size={17} /></button>
          </>}
        </div>)}
      </div>
      <div className="border-t border-slate-200 px-4 py-3 text-[10px] font-semibold text-slate-400">J.A.R.V.I.S. <span className="float-right">LOCAL FIRST</span></div>
    </aside>
    {roomMenu && rooms[roomMenu.roomId] && createPortal(<div ref={menuRef} data-ui="chat-room-action-popover" role="menu" aria-label={`${rooms[roomMenu.roomId].name} 메뉴`} style={{ top: roomMenu.top, left: roomMenu.left }} className="fixed z-50 w-44 rounded-md border border-slate-200 bg-white p-1 text-sm text-slate-700 shadow-lg">
      <button role="menuitem" type="button" onClick={() => { setRoomName(rooms[roomMenu.roomId].name); setEditingRoomId(roomMenu.roomId); setRoomMenu(null) }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left hover:bg-slate-100"><Pencil size={15} />이름 변경</button>
      <button role="menuitem" type="button" onClick={() => { setSettings({ mode: 'edit', roomId: roomMenu.roomId }); setRoomMenu(null) }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left hover:bg-slate-100"><Settings2 size={15} />방 설정</button>
      <button role="menuitem" type="button" onClick={() => { const roomId = roomMenu.roomId; setRoomMenu(null); deleteRoom(roomId) }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-red-700 hover:bg-red-50"><Trash2 size={15} />삭제</button>
    </div>, document.body)}
    {settings && (settings.mode === 'create' || rooms[settings.roomId]) && <ChatRoomSettingsModal mode={settings.mode} room={settings.mode === 'edit' ? rooms[settings.roomId] : undefined} availableModels={health.status?.models ?? []} onSave={saveSettings} onClose={() => setSettings(null)} />}
    <main data-ui="chat-main-pane" className="flex min-w-0 flex-1 flex-col">
      <StickyHeader breadcrumb={activeRoom?.name ?? '채팅'} actions={<><button data-ui="chat-room-settings-btn" type="button" disabled={!activeRoomId || busy || !!pendingMessage} onClick={() => { if (activeRoomId) setSettings({ mode: 'edit', roomId: activeRoomId }) }} className="flex h-8 items-center gap-1.5 rounded-md border border-line px-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"><Settings2 size={15} />채팅방 설정</button><button data-ui="chat-sidebar-toggle-btn" type="button" onClick={() => setSidebarOpen(previous => !previous)} className="rounded p-2 text-slate-600 hover:bg-slate-100 lg:hidden" title="채팅 목록 열기" aria-label="채팅 목록 열기" aria-expanded={sidebarOpen}><Menu size={19} /></button></>} />
      {error && <div role="alert" className="flex items-start gap-3 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"><span className="min-w-0 flex-1 break-words">{error}</span><button type="button" onClick={() => setError(null)} title="오류 닫기" aria-label="오류 닫기" className="rounded p-1 hover:bg-red-100"><X size={15} /></button></div>}
      <div ref={messagesContainer} data-ui="chat-message-stream" onScroll={event => { const container = event.currentTarget; followMessages.current = container.scrollHeight - container.scrollTop - container.clientHeight <= 24 }} className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        <div ref={messagesContent} className="mx-auto flex min-h-full max-w-4xl flex-col gap-5">
          {activeRoom && activeRoom.messages.length === 0 && !liveMessage && <div data-ui="chat-empty-placeholder" className="flex flex-1 flex-col items-center justify-center gap-3 px-6 text-center text-slate-500"><ArcReactor className="h-10 w-10 text-slate-300" /><h2 className="text-sm font-semibold text-slate-700">대화를 시작해보세요</h2><p className="max-w-md text-sm">질문하거나 방 메뉴에서 필요한 도구를 켜서 파일, 웹, 브라우저 작업을 요청할 수 있습니다.</p></div>}
          {activeRoom?.messages.map((message, index) => <Message key={'role' in message ? message.id ?? index : index} message={message} showApproval={index === activeRoom.messages.length - 1 && !stream.isRunning && !liveMessage} approvalBusy={busy || stream.isRunning} onApproval={action => decideApproval(index, action)} onFeedback={'role' in message && message.id ? next => updateFeedback(message.id!, next) : undefined} />)}
          {liveMessage && <>{liveMessage.content !== null && <Message message={{ role: 'user', content: liveMessage.content }} />}{liveMessage.content === null && stream.blocks.length === 0 && <div data-ui="tool-approval-loading" role="status" className="ml-9 flex items-center gap-2 text-sm text-slate-500"><LoaderCircle size={16} className="animate-spin" />도구를 활성화하고 요청을 처리하는 중</div>}<Message message={{ role: 'assistant', blocks: stream.blocks }} approvalBusy /></>}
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