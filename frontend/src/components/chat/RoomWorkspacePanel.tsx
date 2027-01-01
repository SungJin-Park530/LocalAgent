import { useEffect, useState } from 'react'
import { PanelRightClose, RotateCcw, Save } from 'lucide-react'
import { chatApi } from '../../api/chat'
import type { RoomWorkspace, WorkspaceKind } from '../../api/chat'
import { buildDiff } from '../common/lineDiff'

type Draft = { content: string; version: number }
type RoomState = { workspace?: RoomWorkspace; drafts: Partial<Record<WorkspaceKind, Draft>>; error?: string; saving?: boolean }

export function RoomWorkspacePanel({ roomId, open, onClose, update }: { roomId: string | null; open: boolean; onClose: () => void; update: { roomId: string; sequence: number } | null }) {
  const [tab, setTab] = useState<WorkspaceKind>('memory')
  const [documentMode, setDocumentMode] = useState<'edit' | 'diff'>('edit')
  const [rooms, setRooms] = useState<Record<string, RoomState>>({})
  const room = roomId ? rooms[roomId] : undefined
  const item = room?.workspace?.[tab]
  const draft = room?.drafts[tab]
  const stale = !!draft && !!item && draft.version !== item.version

  useEffect(() => {
    if (!roomId || !open) return
    let active = true
    chatApi.getWorkspace(roomId).then(workspace => {
      if (!active) return
      setRooms(previous => {
        const old = previous[roomId] ?? { drafts: {} }
        const merge = <Kind extends WorkspaceKind,>(kind: Kind): RoomWorkspace[Kind] => old.workspace && old.workspace[kind].version > workspace[kind].version ? old.workspace[kind] : workspace[kind]
        return { ...previous, [roomId]: { ...old, workspace: { memory: merge('memory'), document: merge('document') }, error: undefined } }
      })
    }).catch(reason => {
      if (active) setRooms(previous => ({ ...previous, [roomId]: { ...(previous[roomId] ?? { drafts: {} }), error: reason instanceof Error ? reason.message : String(reason) } }))
    })
    return () => { active = false }
  }, [roomId, open, update?.roomId === roomId ? update?.sequence : undefined])

  function edit(content: string) {
    if (!roomId || !item) return
    setRooms(previous => {
      const current = previous[roomId]
      const prior = current.drafts[tab]
      return { ...previous, [roomId]: { ...current, drafts: { ...current.drafts, [tab]: { content, version: prior?.version ?? item.version } } } }
    })
  }

  function discard() {
    if (!roomId) return
    setRooms(previous => {
      const current = previous[roomId]
      const drafts = { ...current.drafts }
      delete drafts[tab]
      return { ...previous, [roomId]: { ...current, drafts, error: undefined } }
    })
  }

  async function save() {
    if (!roomId || !draft || stale || room?.saving) return
    const savedRoom = roomId
    const savedTab = tab
    const savedDraft = draft
    setRooms(previous => ({ ...previous, [savedRoom]: { ...previous[savedRoom], saving: true, error: undefined } }))
    try {
      const workspace = await chatApi.saveWorkspace(savedRoom, savedTab, savedDraft.content, savedDraft.version)
      setRooms(previous => {
        const current = previous[savedRoom]
        const drafts = { ...current.drafts }
        if (drafts[savedTab]?.version === savedDraft.version) {
          if (drafts[savedTab]?.content === savedDraft.content) delete drafts[savedTab]
          else drafts[savedTab] = { ...drafts[savedTab]!, version: workspace[savedTab].version }
        }
        const merge = <Kind extends WorkspaceKind,>(kind: Kind): RoomWorkspace[Kind] => current.workspace && current.workspace[kind].version > workspace[kind].version ? current.workspace[kind] : workspace[kind]
        return { ...previous, [savedRoom]: { ...current, saving: false, drafts, workspace: { memory: merge('memory'), document: merge('document') } } }
      })
    } catch (reason) {
      setRooms(previous => ({ ...previous, [savedRoom]: { ...previous[savedRoom], saving: false, error: reason instanceof Error ? reason.message : String(reason) } }))
      try {
        const workspace = await chatApi.getWorkspace(savedRoom)
        setRooms(previous => {
          const current = previous[savedRoom]
          const merge = <Kind extends WorkspaceKind,>(kind: Kind): RoomWorkspace[Kind] => current.workspace && current.workspace[kind].version > workspace[kind].version ? current.workspace[kind] : workspace[kind]
          return { ...previous, [savedRoom]: { ...current, workspace: { memory: merge('memory'), document: merge('document') } } }
        })
      } catch {}
    }
  }

  if (!open) return null
  return <aside data-ui="room-workspace-panel" aria-label="방 작업공간" className="absolute inset-y-0 right-0 z-20 flex w-[min(90vw,360px)] flex-col border-l border-slate-200 bg-white shadow-lg lg:static lg:w-80 lg:shrink-0 lg:shadow-none">
    <header data-ui="room-workspace-header" className="flex h-16 shrink-0 items-center justify-between border-b border-slate-200 px-4"><h2 className="text-sm font-semibold">방 작업공간</h2><button type="button" title="패널 닫기" aria-label="패널 닫기" onClick={onClose} className="rounded p-2 text-slate-500 hover:bg-slate-100"><PanelRightClose size={18} /></button></header>
    <div data-ui="room-workspace-tabs" role="tablist" className="flex border-b border-slate-200 px-3">{(['memory', 'document'] as const).map(kind => <button key={kind} role="tab" type="button" aria-selected={tab === kind} onClick={() => setTab(kind)} className={`flex-1 border-b-2 px-3 py-3 text-sm font-medium ${tab === kind ? 'border-cyan-700 text-cyan-800' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{kind === 'memory' ? '장기기억' : '문서'}{room?.drafts[kind] ? ' *' : ''}</button>)}</div>
    <div className="flex min-h-0 flex-1 flex-col gap-3 p-4">
      {!roomId ? <p className="text-sm text-slate-500">채팅을 선택하세요.</p> : !item ? <p className="text-sm text-slate-500">불러오는 중...</p> : <>
        {tab === 'document' && <div data-ui="document-view-toggle" role="group" aria-label="문서 보기" className="flex gap-1 border-b border-slate-200 pb-2"><button type="button" aria-pressed={documentMode === 'diff'} onClick={() => setDocumentMode('diff')} className={`rounded px-2 py-1 text-xs ${documentMode === 'diff' ? 'bg-slate-200 font-semibold' : 'text-slate-600'}`}>Diff 보기</button><button type="button" aria-pressed={documentMode === 'edit'} onClick={() => setDocumentMode('edit')} className={`rounded px-2 py-1 text-xs ${documentMode === 'edit' ? 'bg-slate-200 font-semibold' : 'text-slate-600'}`}>편집</button></div>}
        <div className="flex items-center justify-between text-xs text-slate-500"><span>마지막 수정: {item.updated_by === 'agent' ? '에이전트' : '나'}</span><span>{draft ? '편집 중' : '저장됨'}</span></div>
        {stale && <p role="alert" className="text-xs text-amber-700">서버 내용이 변경되었습니다. 편집 내용은 유지됩니다. 다시 불러오려면 변경 취소를 누르세요.</p>}
        {room?.error && <p role="alert" className="break-words text-xs text-red-700">{room.error}</p>}
        {tab === 'document' && documentMode === 'diff' && room?.workspace ? <div data-ui="document-diff-viewer" aria-label="문서 변경 내역" className="min-h-32 flex-1 overflow-auto text-sm leading-6">{!room.workspace.document.previous_content || room.workspace.document.previous_content === room.workspace.document.content ? <p className="text-slate-500">변경 내역이 없습니다.</p> : buildDiff(room.workspace.document.previous_content, room.workspace.document.content).lines.map((line, index) => <div key={index} className={`flex gap-2 ${line.kind === 'added' ? 'bg-emerald-50 text-emerald-900' : line.kind === 'removed' ? 'bg-rose-50 text-rose-900' : ''}`}><span className="w-4 shrink-0 text-center">{line.kind === 'added' ? '+' : line.kind === 'removed' ? '-' : ' '}</span><span className="min-w-0 whitespace-pre-wrap break-words">{line.text}</span></div>)}</div> : <textarea data-ui="room-workspace-editor" aria-label={tab === 'memory' ? '장기기억' : '문서'} value={draft?.content ?? item.content} onChange={event => edit(event.target.value)} className="min-h-32 w-full flex-1 resize-none rounded border border-slate-300 p-3 text-sm leading-6 text-slate-800 outline-none focus:border-cyan-600" />}
        <div className="flex justify-end gap-2"><button type="button" onClick={discard} disabled={!draft || room?.saving} className="flex items-center gap-1 rounded border border-slate-300 px-3 py-2 text-xs font-medium disabled:opacity-40"><RotateCcw size={14} />변경 취소</button><button data-ui="room-workspace-save-btn" type="button" onClick={() => void save()} disabled={!draft || stale || room?.saving} className="flex items-center gap-1 rounded bg-stark px-3 py-2 text-xs font-semibold text-slate-900 disabled:opacity-40"><Save size={14} />저장</button></div>
      </>}
      {roomId && !item && room?.error && <p role="alert" className="text-xs text-red-700">{room.error}</p>}
    </div>
  </aside>
}