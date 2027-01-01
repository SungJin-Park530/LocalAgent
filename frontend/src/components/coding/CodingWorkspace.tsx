import { useEffect, useRef, useState } from 'react'
import { FileCode2, Folder, Menu, Pin, Undo2, X } from 'lucide-react'
import { ApiError } from '../../api/client'
import { codingApi } from '../../api/coding'
import { messagesApi } from '../../api/messages'
import { systemApi } from '../../api/system'
import { useCodingAgentStream } from '../../hooks/useCodingAgentStream'
import { useSidebarDrawer } from '../../hooks/useSidebarDrawer'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'
import type { CodingModelConfig, CodingState, DiffResult, UpdateTaskRequest } from '../../types'
import { StickyHeader } from '../layout/StickyHeader'
import { CodingSidebar } from './CodingSidebar'
import { CodingChatPane } from './CodingChatPane'
import { CodingModelModal } from './CodingModelModal'
import { CodeDiffViewerPane } from './CodeDiffViewerPane'

const emptyDiff: DiffResult = { unified_diff: '', files: [] }
const presets = [
  { value: 'gemma4:12b', label: 'gemma4:12b' },
  { value: 'coder:qwen2.5-coder:14b', label: 'qwen2.5-coder:14b' },
  { value: 'coder:deepseek-coder-v2:16b', label: 'deepseek-coder-v2:16b' },
  { value: 'qwen2.5_14b_instruct', label: 'qwen2.5:14b-instruct' },
  { value: 'qwen3.5_9b_think_u', label: 'Qwen3.5 9B' },
]

function message(error: unknown) { return error instanceof Error ? error.message : String(error) }

function connectedWorkspaceId(state: CodingState, preferred: string) {
  if (state.workspaces[preferred]?.connected) return preferred
  if (state.active_workspace_id && state.workspaces[state.active_workspace_id]?.connected) return state.active_workspace_id
  return Object.values(state.workspaces).find(item => item.connected)?.id ?? ''
}

export function CodingWorkspace({ health }: { health: ReturnType<typeof useOllamaHealth> }) {
  const stream = useCodingAgentStream()
  const [state, setState] = useState<CodingState | null>(null)
  const [workspaceId, setWorkspaceId] = useState('')
  const [taskId, setTaskId] = useState('')
  const [tree, setTree] = useState('')
  const [treeRevision, setTreeRevision] = useState(0)
  const [diff, setDiff] = useState<DiffResult>(emptyDiff)
  const [filePath, setFilePath] = useState<string | null>(null)
  const [content, setContent] = useState('')
  const [savedContent, setSavedContent] = useState('')
  const [viewerOpen, setViewerOpen] = useState(true)
  const [sidebarOpen, setSidebarOpen] = useSidebarDrawer()
  const [modelModalOpen, setModelModalOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [livePrompt, setLivePrompt] = useState<string | null>(null)
  const [showLive, setShowLive] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const operation = useRef(false)
  const cancelPromise = useRef<Promise<void> | null>(null)
  const workspace = state?.workspaces[workspaceId]
  const task = workspace?.tasks[taskId]
  const dirty = filePath !== null && content !== savedContent
  const models = [...presets]
  for (const installed of health.status?.models ?? []) {
    if (!models.some(model => model.label === installed)) models.push({ value: `ollama:${installed}`, label: installed })
  }

  function confirmDiscard() { return !dirty || window.confirm('저장하지 않은 파일 변경사항을 버리시겠습니까?') }

  async function reloadState(preferredWorkspace = workspaceId, preferredTask = taskId) {
    const next = await codingApi.getState()
    const selected = connectedWorkspaceId(next, preferredWorkspace)
    const selectedWorkspace = next.workspaces[selected]
    const selectedTask = selectedWorkspace?.tasks[preferredTask] ? preferredTask : selectedWorkspace?.active_task_id ?? Object.keys(selectedWorkspace?.tasks ?? {})[0] ?? ''
    setState(next)
    setWorkspaceId(selected)
    setTaskId(selectedTask)
    return next
  }

  async function refreshDiff(id: string) {
    const result = await codingApi.getDiff(id)
    setDiff(result)
    return result
  }

  async function loadFile(id: string, path: string) {
    const file = await codingApi.getFile(id, path)
    setFilePath(file.path)
    setContent(file.content)
    setSavedContent(file.content)
    setViewerOpen(true)
  }

  async function perform(action: () => Promise<void>) {
    if (operation.current) return
    operation.current = true
    setBusy(true)
    setError(null)
    setNotice(null)
    try { await action() } catch (reason) { setError(message(reason)) }
    finally { operation.current = false; setBusy(false) }
  }

  useEffect(() => {
    let active = true
    codingApi.getState().then(next => {
      if (!active) return
      const selected = connectedWorkspaceId(next, '')
      setState(next)
      setWorkspaceId(selected)
      setTaskId(next.workspaces[selected]?.active_task_id ?? '')
    }).catch(reason => { if (active) setError(message(reason)) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    setTree('')
    setDiff(emptyDiff)
    setFilePath(null)
    setContent('')
    setSavedContent('')
    setLivePrompt(null)
    setShowLive(false)
    if (workspaceId) {
      codingApi.getDiff(workspaceId).then(result => { if (active) setDiff(result) }).catch(reason => { if (active) setError(message(reason)) })
    }
    return () => { active = false }
  }, [workspaceId])

  useEffect(() => {
    if (!workspaceId) return
    let active = true
    codingApi.getTree(workspaceId).then(result => { if (active) setTree(result.tree) }).catch(reason => { if (active) setError(message(reason)) })
    return () => { active = false }
  }, [workspaceId, treeRevision])

  function selectWorkspace(id: string) {
    if (!confirmDiscard()) return
    setWorkspaceId(id)
    setTaskId(state?.workspaces[id]?.active_task_id ?? '')
    setSidebarOpen(false)
  }

  function selectTask(id: string) {
    setTaskId(id)
    setLivePrompt(null)
    setShowLive(false)
    setSidebarOpen(false)
  }

  function updateTask(updates: UpdateTaskRequest, id = taskId) {
    if (!workspaceId || !id) return
    void perform(async () => { await codingApi.updateTask(workspaceId, id, updates); await reloadState(workspaceId, taskId) })
  }

  async function saveModelConfig(config: CodingModelConfig) {
    if (!workspaceId || operation.current) throw new Error('다른 작업이 진행 중입니다.')
    const id = workspaceId
    operation.current = true
    setBusy(true)
    try {
      await codingApi.updateModelConfig(id, config)
      await reloadState(id, taskId)
    } finally { operation.current = false; setBusy(false) }
  }

  function openFile(path: string) {
    if (path !== filePath && !confirmDiscard()) return
    setSidebarOpen(false)
    void perform(() => loadFile(workspaceId, path))
  }

  async function waitForWorkspace(id: string) {
    for (let attempt = 0; ; attempt += 1) {
      try { return await codingApi.getDiff(id) }
      catch (reason) {
        if (!(reason instanceof ApiError) || reason.status !== 409 || attempt >= 59) throw reason
        await new Promise(resolve => setTimeout(resolve, 500))
      }
    }
  }

  function run(prompt: string, phase: 'plan' | 'act', approvePlan: boolean) {
    if (!task || !workspace || !confirmDiscard() || operation.current) return
    const runWorkspace = workspaceId
    const runTask = taskId
    void perform(async () => {
      cancelPromise.current = null
      setLivePrompt(prompt)
      setShowLive(true)
      let failed: unknown
      try { await stream.run(runWorkspace, runTask, { prompt, phase, approve_plan: approvePlan }) }
      catch (reason) { failed = reason }
      if (cancelPromise.current) await cancelPromise.current
      try {
        const updatedDiff = await waitForWorkspace(runWorkspace)
        setDiff(updatedDiff)
        await reloadState(runWorkspace, runTask)
        setLivePrompt(null)
        setShowLive(false)
        if (phase === 'act' && updatedDiff.files.length) {
          const target = updatedDiff.files[0].file_path
          await loadFile(runWorkspace, target)
        } else if (filePath) {
          await loadFile(runWorkspace, filePath)
        }
      } catch (reason) {
        setError(`작업 상태 갱신 실패: ${message(reason)}`)
      }
      if (failed) throw failed
    })
  }

  function cancel() {
    if (cancelPromise.current) return
    cancelPromise.current = stream.cancel().catch(reason => { setError(`중단 요청 실패: ${message(reason)}`) })
  }

  function updateFeedback(messageId: string, feedback: 1 | -1 | null) {
    const selectedWorkspace = workspaceId
    const selectedTask = taskId
    void perform(async () => {
      const result = await messagesApi.updateFeedback(messageId, feedback)
      setState(previous => {
        const currentWorkspace = previous?.workspaces[selectedWorkspace]
        const currentTask = currentWorkspace?.tasks[selectedTask]
        if (!previous || !currentWorkspace || !currentTask) return previous
        return { ...previous, workspaces: { ...previous.workspaces, [selectedWorkspace]: { ...currentWorkspace, tasks: { ...currentWorkspace.tasks, [selectedTask]: { ...currentTask, messages: currentTask.messages.map(item => item.id === messageId ? { ...item, feedback: result.feedback } : item) } } } } }
      })
    })
  }

  return <div className="relative flex h-full min-h-0 flex-col overflow-hidden bg-canvas">
    <StickyHeader breadcrumb={<span className="inline-flex min-w-0 items-center gap-2"><span className="shrink-0 font-semibold">코딩</span><span className="text-slate-300">/</span><Folder size={15} className="shrink-0 text-slate-400" /><span className="truncate">{workspace?.name ?? '워크스페이스'}</span><span className="text-slate-300">/</span><Pin size={14} className="shrink-0 text-amber-500" /><span className="truncate">{task?.title ?? '작업 없음'}</span></span>} actions={<>
      <button type="button" title="변경사항 되돌리기" aria-label="Undo" disabled={!workspace || busy} onClick={() => { if (!confirmDiscard()) return; void perform(async () => { const result = await codingApi.undo(workspaceId); setDiff(await codingApi.getDiff(workspaceId)); if (filePath && result.restored.includes(filePath)) { try { await loadFile(workspaceId, filePath) } catch (reason) { if (reason instanceof ApiError && reason.status === 404) { setFilePath(null); setContent(''); setSavedContent('') } else throw reason } } setNotice(result.restored.length ? `복원됨: ${result.restored.join(', ')}` : '복원할 변경사항이 없습니다.') }) }} className="flex h-8 items-center gap-1 rounded-md border border-line px-2 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-40"><Undo2 size={15} /><span className="hidden sm:inline">Undo</span></button>
      <button type="button" title="코드 뷰어" aria-label="코드 뷰어" aria-pressed={viewerOpen} onClick={() => setViewerOpen(!viewerOpen)} className="flex h-8 items-center gap-1.5 rounded-md border border-line px-2 text-xs text-slate-600 hover:bg-slate-50"><FileCode2 size={15} /><span className="hidden lg:inline">코드 뷰어</span><span className={`relative h-4 w-7 rounded-full ${viewerOpen ? 'bg-amber-400' : 'bg-slate-300'}`}><span className={`absolute top-0.5 h-3 w-3 rounded-full bg-white ${viewerOpen ? 'right-0.5' : 'left-0.5'}`} /></span></button>
    </>} />
    {(error || notice) && <div role={error ? 'alert' : 'status'} className={`flex items-center gap-2 border-b px-4 py-2 text-xs ${error ? 'border-red-200 bg-red-50 text-red-700' : 'border-emerald-200 bg-emerald-50 text-emerald-700'}`}><span className="min-w-0 flex-1 break-words">{error || notice}</span><button type="button" aria-label="알림 닫기" title="알림 닫기" onClick={() => { setError(null); setNotice(null) }}><X size={15} /></button></div>}
    <div className="relative flex min-h-0 flex-1">
      {sidebarOpen && <button type="button" aria-label="사이드바 닫기" onClick={() => setSidebarOpen(false)} className="fixed inset-0 z-30 bg-black/30 lg:hidden" />}
      <div className={`absolute inset-y-0 left-0 z-40 lg:static lg:z-auto ${sidebarOpen ? 'block' : 'hidden lg:block'}`}><CodingSidebar workspaces={state?.workspaces ?? {}} workspace={workspace} task={task} busy={busy} tree={tree} onClose={() => setSidebarOpen(false)} onSelectWorkspace={selectWorkspace} onPickFolder={() => { if (!confirmDiscard()) return; void perform(async () => { const result = await systemApi.pickFolder(); if (result.path) { const selected = await codingApi.createWorkspace({ root_path: result.path }); await reloadState(selected.id, selected.active_task_id); if (selected.id === workspaceId) setTreeRevision(revision => revision + 1) } }) }} onRemoveWorkspace={() => { if (!workspace || !confirmDiscard() || !window.confirm('워크스페이스 연결을 해제하시겠습니까?')) return; void perform(async () => { await codingApi.deleteWorkspace(workspaceId); await reloadState('', '') }) }} onCreateTask={title => { if (!workspace) return; void perform(async () => { const created = await codingApi.createTask(workspaceId, title ? { title } : {}); await reloadState(workspaceId, created.id); setShowLive(false); setLivePrompt(null) }) }} onSelectTask={selectTask} onRenameTask={(id, title) => updateTask({ title }, id)} onDeleteTask={id => { if (!window.confirm('작업을 삭제하시겠습니까?')) return; void perform(async () => { await codingApi.deleteTask(workspaceId, id); await reloadState(workspaceId, id === taskId ? '' : taskId); setShowLive(false); setLivePrompt(null) }) }} onRefreshTree={() => { if (workspace) void perform(async () => setTree((await codingApi.getTree(workspaceId)).tree)) }} onOpenFile={openFile} onPinFile={path => { if (task && !task.pinned_files.includes(path)) updateTask({ pinned_files: [...task.pinned_files, path] }) }} onUnpinFile={path => { if (task) updateTask({ pinned_files: task.pinned_files.filter(item => item !== path) }) }} /></div>
      <div className="flex min-w-0 flex-1"><div className={`${viewerOpen ? 'hidden md:block' : 'block'} min-w-0 flex-1`}><CodingChatPane task={task} workspaceId={workspaceId} isRunning={stream.isRunning} stepsLog={showLive ? stream.stepsLog : []} livePrompt={showLive ? livePrompt : null} finalResponse={showLive ? stream.finalResponse : null} openFile={filePath} busy={busy} onRun={run} onCancel={cancel} onFeedbackChange={updateFeedback} onWorkflowChange={mode => updateTask({ workflow_mode: mode })} onOpenModelModal={() => setModelModalOpen(true)} onOpenSidebar={() => setSidebarOpen(previous => !previous)} onOpenViewer={() => setViewerOpen(!viewerOpen)} viewerOpen={viewerOpen} sidebarOpen={sidebarOpen} /></div>
        {viewerOpen && <div className="w-full min-w-0 md:w-[42%] md:min-w-[280px] md:max-w-[620px]"><CodeDiffViewerPane filePath={filePath} content={content} originalContent={savedContent} fileDiff={diff.files.find(item => item.file_path === filePath)} diffFiles={diff.files} busy={busy} onChange={setContent} onSave={() => { if (!filePath) return; void perform(async () => { await codingApi.saveFile(workspaceId, { path: filePath, content }); setSavedContent(content); await refreshDiff(workspaceId); setNotice('파일이 저장되었습니다.') }) }} onClose={() => setViewerOpen(false)} onOpenFile={openFile} /></div>}</div>
      <button data-ui="coding-viewer-sidebar-toggle-btn" type="button" onClick={() => setSidebarOpen(previous => !previous)} title="작업 목록 열기" aria-label="작업 목록 열기" aria-expanded={sidebarOpen} className={`absolute left-2 top-2 z-10 rounded-md border border-line bg-white p-2 text-slate-600 lg:hidden ${viewerOpen ? 'md:hidden' : 'hidden'}`}><Menu size={17} /></button>
    </div>
    {modelModalOpen && workspace && <CodingModelModal key={workspace.id} workspace={workspace} models={models} onSave={saveModelConfig} onClose={() => setModelModalOpen(false)} />}
  </div>
}