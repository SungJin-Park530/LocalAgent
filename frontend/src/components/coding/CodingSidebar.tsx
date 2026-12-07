import { useState } from 'react'
import { Check, ChevronDown, ChevronRight, File, Folder, FolderOpen, Pencil, Pin, Plus, RefreshCw, Settings, Trash2, X } from 'lucide-react'
import type { CodingTask, CodingWorkspace } from '../../types'
import { parseTree } from './tree'

export interface CodingSidebarProps {
  workspaces: Record<string, CodingWorkspace>
  workspace: CodingWorkspace | undefined
  task: CodingTask | undefined
  busy: boolean
  tree: string
  onSelectWorkspace: (id: string) => void
  onPickFolder: () => void
  onRemoveWorkspace: () => void
  onCreateTask: () => void
  onSelectTask: (id: string) => void
  onRenameTask: (id: string, title: string) => void
  onDeleteTask: (id: string) => void
  onRefreshTree: () => void
  onOpenFile: (path: string) => void
  onPinFile: (path: string) => void
  onUnpinFile: (path: string) => void
  onClose?: () => void
}

export function CodingSidebar({
  workspaces, workspace, task, busy, tree, onSelectWorkspace, onPickFolder,
  onRemoveWorkspace, onCreateTask, onSelectTask, onRenameTask, onDeleteTask,
  onRefreshTree, onOpenFile, onPinFile, onUnpinFile, onClose,
}: CodingSidebarProps) {
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [treeOpen, setTreeOpen] = useState(false)
  const [pinsOpen, setPinsOpen] = useState(false)
  const [editing, setEditing] = useState<{ id: string; workspaceId: string; title: string } | null>(null)
  const [pinPath, setPinPath] = useState('')
  const entries = parseTree(tree)
  const truncated = tree.split('\n').find((line) => line.trim() === '... (항목 수 제한)')
  const iconButton = 'inline-flex h-8 w-8 shrink-0 items-center justify-center rounded text-slate-500 hover:bg-slate-100 hover:text-slate-800 disabled:opacity-40'

  function finishEditing() {
    if (!editing) return
    const title = editing.title.trim()
    const original = workspace?.id === editing.workspaceId ? workspace.tasks[editing.id] : undefined
    if (!busy && original && title && title !== original.title) onRenameTask(editing.id, title)
    setEditing(null)
  }

  function toggleTree() {
    const next = !treeOpen
    setTreeOpen(next)
    if (next && workspace) onRefreshTree()
  }

  return (
    <aside data-ui="side-coding-panel" aria-label="코딩 사이드바" className="flex h-full w-[260px] shrink-0 flex-col overflow-hidden border-r border-line bg-white">
      <div className="border-b border-line p-3">
        <div data-ui="side-coding-workspace-card" className="relative rounded-md border border-line bg-slate-50 p-3">
          <div className="flex items-start gap-2">
            <FolderOpen aria-hidden="true" size={17} className="mt-0.5 shrink-0 text-amber-600" />
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold text-slate-800" title={workspace?.name}>{workspace?.name || '워크스페이스 없음'}</div>
              <div className="mt-1 truncate text-xs text-slate-500" title={workspace?.root_path}>{workspace?.root_path || '폴더를 선택해 주세요'}</div>
            </div>
            <button type="button" className={iconButton} title="워크스페이스 설정" aria-label="워크스페이스 설정" aria-expanded={settingsOpen} disabled={busy} onClick={() => setSettingsOpen(!settingsOpen)}><Settings size={16} /></button>
            {onClose && <button type="button" className={iconButton} title="사이드바 닫기" aria-label="사이드바 닫기" disabled={busy} onClick={onClose}><X size={16} /></button>}
          </div>
          {settingsOpen && (
            <div data-ui="workspace-settings-popover" className="absolute right-0 top-full z-20 mt-1 w-full rounded-md border border-line bg-white p-2 shadow-lg" aria-label="워크스페이스 설정">
              <div className="px-2 py-1 text-xs font-semibold text-slate-500">워크스페이스 전환</div>
              <div className="max-h-40 overflow-y-auto">
                {Object.values(workspaces).map((item) => (
                  <button key={item.id} type="button" title={item.root_path} aria-current={item.id === workspace?.id ? 'true' : undefined} disabled={busy} onClick={() => { onSelectWorkspace(item.id); setSettingsOpen(false) }} className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-slate-100 disabled:opacity-40">
                    <Folder size={14} className="shrink-0 text-slate-400" /><span className="min-w-0 flex-1 truncate">{item.name}</span>{item.id === workspace?.id && <Check size={14} className="shrink-0 text-amber-600" />}
                  </button>
                ))}
              </div>
              <div className="mt-1 border-t border-line pt-1">
                <button type="button" disabled={busy} onClick={() => { onPickFolder(); setSettingsOpen(false) }} className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-slate-100 disabled:opacity-40"><FolderOpen size={14} /> 폴더 선택</button>
                <button type="button" disabled={busy || !workspace} onClick={() => { onRemoveWorkspace(); setSettingsOpen(false) }} className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm text-red-600 hover:bg-red-50 disabled:opacity-40"><Trash2 size={14} /> 워크스페이스 제거</button>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col p-3">
        <button type="button" disabled={busy || !workspace} onClick={onCreateTask} className="flex w-full items-center justify-center gap-2 rounded-md border border-amber-500 px-3 py-2 text-sm font-semibold text-amber-700 hover:bg-amber-50 disabled:opacity-40"><Plus size={16} /> 새 작업</button>
        <div className="mt-4 px-1 text-xs font-semibold text-slate-500">작업</div>
        <div data-ui="side-coding-tasks-list" className="mt-2 min-h-0 flex-1 overflow-y-auto" aria-label="작업 목록">
          {Object.values(workspace?.tasks ?? {}).map((item) => (
            <div key={item.id} className={`group flex items-center gap-1 rounded-md border ${task?.id === item.id ? 'border-amber-300 bg-amber-50 text-amber-900' : 'border-transparent text-slate-700 hover:bg-slate-50'}`}>
              {editing?.id === item.id && editing.workspaceId === workspace?.id ? (
                <form className="min-w-0 flex-1" onSubmit={(event) => { event.preventDefault(); finishEditing() }}>
                  <input autoFocus aria-label="작업 이름" className="w-full rounded border border-amber-400 bg-white px-2 py-1.5 text-sm" value={editing.title} disabled={busy} onChange={(event) => setEditing({ ...editing, title: event.target.value })} onBlur={finishEditing} onKeyDown={(event) => { if (event.key === 'Escape') { event.preventDefault(); setEditing(null) } }} />
                </form>
              ) : (
                <button type="button" title={item.title} aria-current={task?.id === item.id ? 'true' : undefined} disabled={busy} onClick={() => onSelectTask(item.id)} className="min-w-0 flex-1 truncate px-2 py-2 text-left text-sm disabled:opacity-40">{item.title}</button>
              )}
              <button type="button" title="작업 이름 변경" aria-label={`${item.title} 이름 변경`} disabled={busy} onClick={() => { if (workspace) setEditing({ id: item.id, workspaceId: workspace.id, title: item.title }) }} className={iconButton}><Pencil size={14} /></button>
              <button type="button" title="작업 삭제" aria-label={`${item.title} 삭제`} disabled={busy} onClick={() => onDeleteTask(item.id)} className={iconButton}><Trash2 size={14} /></button>
            </div>
          ))}
          {workspace && Object.keys(workspace.tasks).length === 0 && <p className="px-2 py-3 text-xs text-slate-400">작업이 없습니다.</p>}
        </div>
      </div>

      <div className="shrink-0 border-t border-line">
        <section data-ui="side-coding-file-tree" className="border-b border-line">
          <div className="flex items-center px-3 py-1">
            <button type="button" disabled={busy || !workspace} onClick={toggleTree} aria-expanded={treeOpen} className="flex min-w-0 flex-1 items-center gap-2 py-2 text-left text-xs font-semibold text-slate-600 disabled:opacity-40">{treeOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />} 프로젝트 파일</button>
            <button type="button" title="파일 목록 새로고침" aria-label="파일 목록 새로고침" disabled={busy || !workspace} onClick={onRefreshTree} className={iconButton}><RefreshCw size={14} /></button>
          </div>
          {treeOpen && workspace && <div className="max-h-48 overflow-auto pb-2 text-xs">
            {entries.map((entry) => entry.isDirectory ? (
              <div key={entry.path} title={entry.path} className="flex items-center gap-1.5 py-1 pr-3 font-medium text-slate-500" style={{ paddingLeft: `${12 + (entry.depth - 1) * 14}px` }}><Folder size={14} className="shrink-0" /><span className="truncate">{entry.name}</span></div>
            ) : (
              <button key={entry.path} type="button" title={entry.isAsset ? `${entry.path} (에셋)` : entry.path} disabled={busy || entry.isAsset} onClick={() => onOpenFile(entry.path)} className="flex w-full items-center gap-1.5 py-1 pr-3 text-left text-slate-600 hover:bg-slate-100 disabled:opacity-40" style={{ paddingLeft: `${12 + (entry.depth - 1) * 14}px` }}><File size={14} className="shrink-0" /><span className="truncate">{entry.name}</span></button>
            ))}
            {truncated && <div className="px-3 py-1 text-slate-400">{truncated}</div>}
            {!tree && <div className="px-3 py-2 text-slate-400">파일 목록이 없습니다.</div>}
          </div>}
        </section>
        <section data-ui="side-coding-pinned-files">
          <button type="button" disabled={busy || !task} onClick={() => setPinsOpen(!pinsOpen)} aria-expanded={pinsOpen} className="flex w-full items-center gap-2 px-3 py-3 text-left text-xs font-semibold text-slate-600 disabled:opacity-40">{pinsOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />} 고정 파일 <span className="font-normal text-slate-400">{task?.pinned_files.length ?? 0}</span></button>
          {pinsOpen && task && <div className="max-h-48 overflow-auto px-3 pb-3">
            {task.pinned_files.map((path) => <div key={path} className="flex items-center gap-1 text-xs text-slate-600"><Pin size={13} className="shrink-0 text-amber-600" /><button type="button" title={path} disabled={busy} onClick={() => onOpenFile(path)} className="min-w-0 flex-1 truncate py-1.5 text-left hover:text-amber-700 disabled:opacity-40">{path}</button><button type="button" title="고정 해제" aria-label={`${path} 고정 해제`} disabled={busy} onClick={() => onUnpinFile(path)} className={iconButton}><X size={14} /></button></div>)}
            <form className="mt-2 flex gap-1" onSubmit={(event) => { event.preventDefault(); const path = pinPath.trim(); if (!busy && path) { onPinFile(path); setPinPath('') } }}>
              <input aria-label="고정할 파일 경로" placeholder="파일 경로" value={pinPath} disabled={busy} onChange={(event) => setPinPath(event.target.value)} className="min-w-0 flex-1 rounded border border-line px-2 py-1.5 text-xs disabled:opacity-40" />
              <button type="submit" title="파일 고정" aria-label="파일 고정" disabled={busy || !pinPath.trim()} className={iconButton}><Plus size={16} /></button>
            </form>
          </div>}
        </section>
      </div>
    </aside>
  )
}