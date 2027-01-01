import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { Check, CheckCircle2, ChevronDown, CircleStop, FileCode2, LoaderCircle, Menu, PanelRight, Send, Settings2, XCircle } from 'lucide-react'
import type { CodingFinal } from '../../hooks/useCodingAgentStream'
import type { CodingStep, CodingTask, JsonValue, MessageFeedback, WorkflowMode } from '../../types'
import { ArcReactor } from '../layout/NavigationRail'
import { MarkdownRenderer } from '../common/MarkdownRenderer'
import { ScrollToBottomButton } from '../common/ScrollToBottomButton'
import { MessageActionBar } from '../chat/MessageActionBar'

export interface CodingChatPaneProps {
  task: CodingTask | undefined
  workspaceId?: string
  isRunning: boolean
  stepsLog: CodingStep[]
  livePrompt: string | null
  finalResponse: CodingFinal | null
  openFile: string | null
  busy: boolean
  onRun: (prompt: string, phase: 'plan' | 'act', approvePlan: boolean) => void
  onCancel: () => void
  onWorkflowChange: (mode: WorkflowMode) => void
  onOpenModelModal: () => void
  onOpenSidebar: () => void
  sidebarOpen?: boolean
  onOpenViewer: () => void
  onFeedbackChange?: (messageId: string, feedback: MessageFeedback) => void
  viewerOpen: boolean
}

interface StepTimelineCardProps {
  steps: CodingStep[]
  isRunning?: boolean
  stopped?: boolean
}

export function StepTimelineCard({ steps, isRunning = false, stopped = false }: StepTimelineCardProps) {
  if (!Array.isArray(steps) || steps.length === 0) return null

  return <details aria-label="실행 단계" open={isRunning || undefined} className="rounded-md border border-line bg-slate-50 text-sm">
    <summary className="flex cursor-pointer items-center gap-2 px-3 py-2 font-semibold text-slate-700">{isRunning ? <LoaderCircle size={16} className="animate-spin text-arc" /> : <CheckCircle2 size={16} className={stopped ? 'text-amber-600' : 'text-emerald-600'} />} {isRunning ? '작업 실행 중' : stopped ? '작업 중단' : '작업 완료'} ({steps.length}단계 실행)</summary>
    <div className="space-y-1 border-t border-line p-2">
    {steps.map((step, index) => {
      const active = step.ok === null && isRunning && !stopped
      const interrupted = step.ok === null && !active
      const status = active ? '진행 중' : interrupted ? '중단됨' : step.ok ? '완료' : '실패'
      const Icon = active ? LoaderCircle : interrupted ? CircleStop : step.ok ? CheckCircle2 : XCircle
      const color = active ? 'text-arc' : interrupted ? 'text-amber-600' : step.ok ? 'text-emerald-600' : 'text-red-600'
      return <details key={`${step.step}-${index}`} data-ui="coding-tool-step" className="group rounded-md border border-line bg-white text-sm">
        <summary className="flex cursor-pointer list-none items-start gap-2 px-3 py-2 marker:content-none">
          <Icon size={16} aria-hidden="true" className={`shrink-0 ${color} ${active ? 'animate-spin' : ''}`} />
          <span className="min-w-0 flex-1">
            <span className="block break-words font-medium text-slate-800">{step.context || step.detail || step.tool}</span>
            <span className="mt-1 block break-words text-xs text-slate-500">{step.step}. {step.tool}{step.context && step.detail ? ` · ${step.detail}` : ''}</span>
          </span>
          <span className={`shrink-0 rounded border border-current px-1.5 py-0.5 text-xs ${color}`}>{status}</span>
          <ChevronDown size={15} aria-hidden="true" className="shrink-0 text-slate-400 transition-transform group-open:rotate-180" />
        </summary>
        {((step.detail && !step.context) || step.summary) && <div className="space-y-2 border-t border-line px-3 py-2 text-xs text-slate-600">
          {step.detail && !step.context && <div className="whitespace-pre-wrap break-words">{step.detail}</div>}
          {step.summary && <div className="whitespace-pre-wrap break-words">{step.summary}</div>}
        </div>}
      </details>
    })}
    </div>
  </details>
}

function messageText(content: JsonValue): string {
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''
  return content.flatMap(block => {
    if (typeof block === 'string') return [block]
    if (block && typeof block === 'object' && !Array.isArray(block) && block.type === 'text' && typeof block.text === 'string') return [block.text]
    return []
  }).join('\n')
}

function MessageBubble({ role, content, steps, messageId, feedback, disabled, onFeedbackChange }: { role: 'user' | 'assistant'; content: string; steps?: CodingStep[]; messageId?: string; feedback?: MessageFeedback; disabled?: boolean; onFeedbackChange?: (next: MessageFeedback) => void }) {
  const isUser = role === 'user'
  if (!content && (!Array.isArray(steps) || steps.length === 0)) return null
  return <div className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
    {!isUser && <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-sky-200 bg-sky-50 text-arc"><ArcReactor className="h-5 w-5" /></div>}
    <div className="min-w-0 max-w-[90%] space-y-2 sm:max-w-3xl">
      <div className={`text-[11px] font-semibold ${isUser ? 'text-right text-slate-400' : 'text-slate-700'}`}>{isUser ? '나' : 'J.A.R.V.I.S.'}</div>
      {content && <div className={`break-words rounded-md border px-4 py-3 text-sm leading-6 ${isUser ? 'border-sky-200 bg-sky-50 text-slate-900' : 'border-line bg-white text-slate-800'}`}>{isUser ? <div className="whitespace-pre-wrap">{content}</div> : <MarkdownRenderer content={content} />}</div>}
      {steps && <StepTimelineCard steps={steps} />}
      {!isUser && <MessageActionBar messageId={messageId ?? ''} role="assistant" content={content} feedback={feedback ?? null} onFeedbackChange={onFeedbackChange} disabled={disabled} />}
    </div>
  </div>
}

export function CodingChatPane({ task, workspaceId, isRunning, stepsLog, livePrompt, finalResponse, openFile, busy, onRun, onCancel, onWorkflowChange, onOpenModelModal, onOpenSidebar, onOpenViewer, onFeedbackChange, viewerOpen, sidebarOpen = false }: CodingChatPaneProps) {
  const [draft, setDraft] = useState('')
  const [modeOpen, setModeOpen] = useState(false)
  const modeRef = useRef<HTMLDivElement>(null)
  const messagesContainer = useRef<HTMLDivElement>(null)
  const messagesContent = useRef<HTMLDivElement>(null)
  const blocked = busy || isRunning

  useEffect(() => { setDraft('') }, [task?.id])
  useLayoutEffect(() => {
    const container = messagesContainer.current
    if (!container || !task) return
    if (container.clientHeight > 0) {
      container.scrollTop = container.scrollHeight
      return
    }
    const observer = new ResizeObserver(() => {
      if (container.clientHeight > 0) {
        container.scrollTop = container.scrollHeight
        observer.disconnect()
      }
    })
    observer.observe(container)
    return () => observer.disconnect()
  }, [workspaceId, task?.id])
  useEffect(() => { setModeOpen(false) }, [task?.id])
  useEffect(() => {
    if (!modeOpen) return
    function onPointerDown(event: PointerEvent) {
      if (event.target instanceof Node && !modeRef.current?.contains(event.target)) setModeOpen(false)
    }
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === 'Escape') { setModeOpen(false); modeRef.current?.querySelector<HTMLButtonElement>('button')?.focus() }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('pointerdown', onPointerDown); document.removeEventListener('keydown', onKeyDown) }
  }, [modeOpen])

  function send(event?: FormEvent) {
    event?.preventDefault()
    const prompt = draft.trim()
    if (!task || !prompt || blocked) return
    onRun(prompt, task.workflow_mode === 'auto_act' ? 'act' : 'plan', false)
    setDraft('')
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {
      event.preventDefault()
      send()
    }
  }

  const messages = Array.isArray(task?.messages) ? task.messages.filter(message => message.role === 'user' || message.role === 'assistant') : []
  const hasLive = Boolean(livePrompt || stepsLog.length || finalResponse || isRunning)
  const pendingPlan = task?.pending_plan?.trim()
  const planInMessages = pendingPlan && (messages.some(message => message.role === 'assistant' && messageText(message.content).trim() === pendingPlan) || finalResponse?.content.trim() === pendingPlan)

  return <section data-ui="coding-chat-pane" aria-label="코딩 대화" className="flex h-full min-h-0 min-w-0 flex-col bg-canvas">
    <header data-ui="coding-chat-header" className="flex h-14 shrink-0 items-center gap-2 border-b border-line bg-white px-3 sm:px-5">
      <button data-ui="coding-sidebar-toggle-btn" type="button" title="작업 목록 열기" aria-label="작업 목록 열기" aria-expanded={sidebarOpen} onClick={onOpenSidebar} className="rounded-md p-2 text-slate-500 hover:bg-slate-100 lg:hidden"><Menu size={19} /></button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-sm font-semibold text-slate-800">{task?.title || '코딩 워크스페이스'}</h1>
        <div className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500"><span className={`h-1.5 w-1.5 rounded-full ${isRunning ? 'bg-sky-500' : task ? 'bg-emerald-500' : 'bg-slate-300'}`} />{isRunning ? '실행 중' : task?.pending_plan ? '계획 승인 대기' : task?.messages.length ? '완료' : task ? '대기 중' : '작업 없음'}</div>
      </div>
      {openFile && <button type="button" title={openFile} aria-label={`파일 보기: ${openFile}`} onClick={onOpenViewer} className="flex max-w-24 min-w-0 items-center gap-1.5 rounded-md border border-line bg-slate-50 px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100 sm:max-w-48"><FileCode2 size={14} className="shrink-0" /><span className="truncate">{openFile}</span></button>}
      <button type="button" title={viewerOpen ? '파일 뷰어 닫기' : '파일 뷰어 열기'} aria-label={viewerOpen ? '파일 뷰어 닫기' : '파일 뷰어 열기'} aria-pressed={viewerOpen} onClick={onOpenViewer} className={`rounded-md p-2 ${viewerOpen ? 'bg-sky-50 text-arc' : 'text-slate-500 hover:bg-slate-100'}`}><PanelRight size={19} /></button>
    </header>

    {!task ? <div className="flex flex-1 flex-col items-center justify-center gap-3 px-6 text-center text-slate-500"><ArcReactor className="h-10 w-10 text-slate-300" /><p className="text-sm">워크스페이스와 작업을 선택해 주세요.</p><button type="button" onClick={onOpenSidebar} title="작업 목록 열기" className="rounded-md border border-line bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50 lg:hidden">작업 목록 열기</button></div> : <>
      <div ref={messagesContainer} data-ui="coding-message-stream" className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6" aria-live="polite">
        <div ref={messagesContent} className="mx-auto max-w-4xl space-y-6">
          {messages.length === 0 && !hasLive && !pendingPlan && <div className="py-16 text-center text-sm text-slate-400">새 작업을 시작해 보세요.</div>}
          {messages.map((message, index) => message.role === 'user' || message.role === 'assistant' ? <MessageBubble key={message.id ?? index} role={message.role} content={messageText(message.content)} steps={message.steps_log} messageId={message.id} feedback={message.feedback} disabled={blocked} onFeedbackChange={message.id && onFeedbackChange ? next => onFeedbackChange(message.id!, next) : undefined} /> : null)}
          {livePrompt && <MessageBubble role="user" content={livePrompt} />}
          {(isRunning || stepsLog.length > 0 || finalResponse) && <div className="flex gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-sky-200 bg-sky-50 text-arc"><ArcReactor className="h-5 w-5" /></div>
            <div className="min-w-0 w-full max-w-3xl space-y-2"><div className="text-[11px] font-semibold text-slate-700">J.A.R.V.I.S.</div>
              {isRunning && !finalResponse && stepsLog.length === 0 && <div className="flex items-center gap-2 text-sm text-slate-500"><LoaderCircle size={16} className="animate-spin text-arc" />실행 중</div>}
              {finalResponse && <div className="space-y-2 rounded-md border border-line bg-white px-4 py-3 text-sm leading-6 text-slate-800">{finalResponse.stopped && <div className="font-medium text-amber-700">실행 중단됨</div>}<MarkdownRenderer content={finalResponse.content} />{finalResponse.verification && <div className="whitespace-pre-wrap break-words border-t border-line pt-2 text-xs text-slate-600">{finalResponse.verification}</div>}</div>}
              <StepTimelineCard steps={stepsLog} isRunning={isRunning && !finalResponse} stopped={finalResponse?.stopped} />
              {finalResponse && <MessageActionBar messageId="" role="assistant" content={finalResponse.content} feedback={null} disabled />}
            </div>
          </div>}
          {pendingPlan && !planInMessages && <MessageBubble role="assistant" content={task.pending_plan!} disabled={blocked} />}
        </div>
      </div>
      <form data-ui="coding-input-bar" onSubmit={send} className="relative shrink-0 border-t border-line bg-white px-4 py-3 sm:px-6">
        <ScrollToBottomButton containerRef={messagesContainer} contentRef={messagesContent} />
        <div className="mx-auto max-w-4xl">
          {pendingPlan && <div data-ui="coding-plan-approval-bar" className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2">
            {blocked ? <span role="status" className="flex items-center gap-2 text-sm text-amber-900"><LoaderCircle size={15} className="animate-spin" />작업 처리 중</span> : <><span className="text-sm text-amber-900">계획 수립 완료 · 검토 후 실행을 승인하세요</span><button data-ui="coding-plan-approve-btn" type="button" title="계획을 승인하고 실행" onClick={() => onRun('위 계획을 승인합니다. 계획에 따라 코드를 수정해 주세요.', 'act', true)} className="rounded-md bg-amber-600 px-3 py-2 text-sm font-semibold text-white hover:bg-amber-700">계획 승인 및 실행</button></>}
          </div>}
          <label htmlFor="coding-prompt" className="sr-only">작업 메시지</label>
          <textarea id="coding-prompt" value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={handleKeyDown} disabled={blocked} placeholder="작업을 입력하세요" rows={3} className="block w-full rounded-md border border-line bg-slate-50 px-3 py-2 text-sm text-slate-800 placeholder:text-slate-400 disabled:opacity-50" />
          <div className="mt-2 flex items-center gap-2"><div ref={modeRef} className="relative shrink-0">
            <button data-ui="coding-mode-picker-btn" type="button" aria-label="워크플로 모드" aria-expanded={modeOpen} aria-haspopup="menu" disabled={blocked} onClick={() => setModeOpen(previous => !previous)} className="flex items-center gap-1 rounded-md border border-line bg-white px-2 py-1.5 text-xs text-slate-600 disabled:opacity-50">{task.workflow_mode === 'auto_act' ? 'Act' : 'Plan → Act'}<ChevronDown size={14} /></button>
            {modeOpen && <div data-ui="coding-mode-popover" role="menu" aria-label="워크플로 모드" className="absolute bottom-full left-0 z-20 mb-1 w-44 rounded-md border border-line bg-white p-1 text-sm text-slate-700 shadow-lg">
              {([['plan_act', 'Plan → Act'], ['auto_act', 'Act']] as const).map(([mode, label]) => <button key={mode} type="button" role="menuitemradio" aria-checked={task.workflow_mode === mode} onClick={() => { setModeOpen(false); if (task.workflow_mode !== mode) onWorkflowChange(mode) }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left hover:bg-slate-100"><span className="w-4">{task.workflow_mode === mode && <Check size={15} />}</span>{label}</button>)}
              <div className="my-1 border-t border-line" />
              <button data-ui="coding-open-model-modal-btn" type="button" role="menuitem" onClick={() => { setModeOpen(false); onOpenModelModal() }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left hover:bg-slate-100"><Settings2 size={15} />모델 설정</button>
            </div>}
          </div>{openFile && <button type="button" title={openFile} onClick={onOpenViewer} className="flex min-w-0 max-w-40 items-center gap-1 truncate rounded bg-slate-100 px-2 py-1.5 text-xs text-slate-600"><FileCode2 size={13} className="shrink-0" /><span className="truncate">{openFile}</span></button>}<div className="flex-1" />
            {isRunning ? <button type="button" title="실행 중단" aria-label="실행 중단" onClick={onCancel} className="flex h-9 w-9 items-center justify-center rounded-md bg-stop text-white hover:bg-red-700"><CircleStop size={19} /></button> : <button type="submit" title="메시지 전송" aria-label="메시지 전송" disabled={blocked || !draft.trim()} className="flex h-9 w-9 items-center justify-center rounded-md bg-stark text-slate-900 hover:bg-amber-500 disabled:opacity-50"><Send size={17} /></button>}
          </div>
        </div>
      </form>
    </>}
  </section>
}

export default CodingChatPane