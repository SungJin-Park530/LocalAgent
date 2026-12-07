import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown, ChevronRight, File, Folder, FolderOpen, MoreVertical, Pencil, Pin, Plus, RefreshCw, Settings, Trash2, X } from 'lucide-react'
import type { CodingTask, CodingWorkspace } from '../../types'
import { parseTree } from './tree'
import { NewCodingTaskModal } from './NewCodingTaskModal'

export interface CodingSidebarProps {
  workspaces: Record<string, CodingWorkspace>
  workspace: CodingWorkspace | undefined
  task: CodingTask | undefined
  busy: boolean
  tree: string
  onSelectWorkspace: (id: string) => void
  onPickFolder: () => void
  onRemoveWorkspace: () => void
  onCreateTask: (title: string) => void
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
  const [creatingTask, setCreatingTask] = useState(false)
  const [taskMenu, setTaskMenu] = useState<{ id: string; top: number; left: number } | null>(null)
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set())
  const menuRef = useRef<HTMLDivElement>(null)
  const menuTrigger = useRef<HTMLButtonElement | null>(null)
  const entries = parseTree(tree)
  const truncated = tree.split('\n').find((line) => line.trim() === '... (항목 수 제한)')
  const iconButton = 'inline-flex h-8 w-8 shrink-0 items-center justify-center rounded text-slate-500 hover:bg-slate-100 hover:text-slate-800 disabled:opacity-40'

  useEffect(() => { setExpandedDirs(new Set()) }, [workspace?.id])

  useEffect(() => {
    if (!taskMenu) return
    menuRef.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus()
    function handlePointerDown(event: PointerEvent) {
      const target = event.target
      if (target instanceof Node && (menuRef.current?.contains(target) || menuTrigger.current?.contains(target))) return
      setTaskMenu(null)
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') { event.preventDefault(); setTaskMenu(null); menuTrigger.current?.focus() }
      else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
        const items = Array.from(menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [])
        if (!items.length) return
        event.preventDefault()
        const current = items.indexOf(document.activeElement as HTMLButtonElement)
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (current + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
        items[next].focus()
      } else if (event.key === 'Tab') setTaskMenu(null)
    }
    function closeMenu() { setTaskMenu(null) }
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
  }, [taskMenu])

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
      <header data-ui="side-coding-header" className="flex h-16 shrink-0 items-center gap-2 border-b border-slate-200 px-4">
        <span className="flex-1 text-[11px] font-bold text-slate-500">CODE</span>
        {onClose && <button data-ui="coding-sidebar-close-btn" type="button" className="rounded p-2 text-slate-500 hover:bg-slate-100 lg:hidden" title="사이드바 닫기" aria-label="사이드바 닫기" onClick={onClose}><X size={17} /></button>}
      </header>
      <div className="border-b border-line p-3">
        <div data-ui="side-coding-workspace-card" className="relative rounded-md border border-line bg-slate-50 p-3">
          <div className="flex items-start gap-2">
            <FolderOpen aria-hidden="true" size={17} className="mt-0.5 shrink-0 text-amber-600" />
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold text-slate-800" title={workspace?.name}>{workspace?.name || '워크스페이스 없음'}</div>
              <div className="mt-1 truncate text-xs text-slate-500" title={workspace?.root_path}>{workspace?.root_path || '폴더를 선택해 주세요'}</div>
            </div>
            <button type="button" className={iconButton} title="워크스페이스 설정" aria-label="워크스페이스 설정" aria-expanded={settingsOpen} disabled={busy} onClick={() => setSettingsOpen(!settingsOpen)}><Settings size={16} /></button>
          </div>
          {settingsOpen && (
            <div data-ui="workspace-settings-popover" className="absolute right-0 top-full z-20 mt-1 w-full rounded-md border border-line bg-white p-2 shadow-lg" aria-label="워크스페이스 설정">
              <div className="px-2 py-1 text-xs font-semibold text-slate-500">워크스페이스 전환</div>
              <div className="max-h-40 overflow-y-auto">
                {Object.values(workspaces).filter(item => item.connected).map((item) => (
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
        <button data-ui="coding-new-task-btn" type="button" disabled={busy || !workspace} onClick={() => setCreatingTask(true)} className="flex w-full items-center justify-center gap-2 rounded-md border border-amber-500 px-3 py-2 text-sm font-semibold text-amber-700 hover:bg-amber-50 disabled:opacity-40"><Plus size={16} /> 새 작업</button>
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
              {editing?.id !== item.id && <button data-ui="coding-task-more-btn" type="button" title={`${item.title} 메뉴`} aria-label={`${item.title} 메뉴`} aria-haspopup="menu" aria-expanded={taskMenu?.id === item.id} disabled={busy} onClick={event => {
                if (taskMenu?.id === item.id) { setTaskMenu(null); return }
                menuTrigger.current = event.currentTarget
                const bounds = event.currentTarget.getBoundingClientRect()
                setTaskMenu({ id: item.id, top: Math.max(8, Math.min(bounds.bottom + 4, window.innerHeight - 96)), left: Math.max(8, Math.min(bounds.right - 176, window.innerWidth - 184)) })
              }} className={`${iconButton} transition-opacity focus:opacity-100 group-hover:opacity-100 group-focus-within:opacity-100 [@media(hover:none)]:opacity-100 ${taskMenu?.id === item.id ? 'opacity-100' : 'opacity-0'}`}><MoreVertical size={17} /></button>}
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
            {entries.filter(entry => {
              const parts = entry.path.split('/')
              return parts.slice(0, -1).every((_, index) => expandedDirs.has(parts.slice(0, index + 1).join('/')))
            }).map((entry) => entry.isDirectory ? (
              <button data-ui="coding-tree-directory" key={entry.path} type="button" title={entry.path} aria-expanded={expandedDirs.has(entry.path)} onClick={() => setExpandedDirs(previous => { const next = new Set(previous); if (next.has(entry.path)) next.delete(entry.path); else next.add(entry.path); return next })} className="flex w-full items-center gap-1 py-1 pr-3 text-left font-medium text-slate-600 hover:bg-slate-100" style={{ paddingLeft: `${12 + (entry.depth - 1) * 14}px` }}>{expandedDirs.has(entry.path) ? <ChevronDown size={14} className="shrink-0" /> : <ChevronRight size={14} className="shrink-0" />}{expandedDirs.has(entry.path) ? <FolderOpen size={14} className="shrink-0" /> : <Folder size={14} className="shrink-0" />}<span className="truncate">{entry.name}</span></button>
            ) : (
              <button key={entry.path} type="button" title={entry.isAsset ? `${entry.path} (에셋)` : entry.path} disabled={busy || entry.isAsset} onClick={() => onOpenFile(entry.path)} className="flex w-full items-center gap-1.5 py-1 pr-3 text-left text-slate-600 hover:bg-slate-100 disabled:opacity-40" style={{ paddingLeft: `${30 + (entry.depth - 1) * 14}px` }}><File size={14} className="shrink-0" /><span className="truncate">{entry.name}</span></button>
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
      {taskMenu && workspace?.tasks[taskMenu.id] && createPortal(<div ref={menuRef} data-ui="coding-task-action-popover" role="menu" aria-label={`${workspace.tasks[taskMenu.id].title} 메뉴`} style={{ top: taskMenu.top, left: taskMenu.left }} className="fixed z-50 w-44 rounded-md border border-slate-200 bg-white p-1 text-sm text-slate-700 shadow-lg">
        <button role="menuitem" type="button" onClick={() => { setEditing({ id: taskMenu.id, workspaceId: workspace.id, title: workspace.tasks[taskMenu.id].title }); setTaskMenu(null) }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left hover:bg-slate-100"><Pencil size={15} />이름 변경</button>
        <button role="menuitem" type="button" onClick={() => { const id = taskMenu.id; setTaskMenu(null); onDeleteTask(id) }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-red-700 hover:bg-red-50"><Trash2 size={15} />삭제</button>
      </div>, document.body)}
      {creatingTask && <NewCodingTaskModal onClose={() => setCreatingTask(false)} onConfirm={title => { setCreatingTask(false); onCreateTask(title) }} />}
    </aside>
  )
}