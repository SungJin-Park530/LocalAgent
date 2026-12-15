// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { CodingTask } from '../../types'
import { CodingChatPane } from './CodingChatPane'

beforeEach(() => { vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }) })
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('renders stored and live assistant Markdown and the pending plan without parsing user messages', () => {
  const task: CodingTask = {
    id: 'task', title: '작업', created_at: '', updated_at: '', selected_model: 'gemma4:12b',
    workflow_mode: 'plan_act', pinned_files: [], pending_plan: '## 승인 계획\n\n- [x] 확인',
    messages: [{ role: 'user', content: '**사용자 원문**' }, { role: 'assistant', content: '# 저장된 답변' }],
  }
  render(<CodingChatPane task={task} isRunning={false} stepsLog={[]} livePrompt="**요청 원문**"
    finalResponse={{ content: '## 실시간 답변\n\n**완료**', phase: 'plan', steps_log: [], stopped: false }}
    openFile={null} busy={false} onRun={vi.fn()} onCancel={vi.fn()} onWorkflowChange={vi.fn()} onOpenModelModal={vi.fn()}
    onOpenSidebar={vi.fn()} onOpenViewer={vi.fn()} viewerOpen={false} />)
  expect(screen.getByRole('heading', { name: '저장된 답변' }).tagName).toBe('H1')
  expect(screen.getByRole('heading', { name: '실시간 답변' }).tagName).toBe('H2')
  expect(screen.getByText('완료').tagName).toBe('STRONG')
  expect(screen.getByText('**사용자 원문**').tagName).not.toBe('STRONG')
  expect(screen.getByText('**요청 원문**').tagName).not.toBe('STRONG')
  const plan = screen.getByRole('heading', { name: '승인 계획' }).parentElement!
  expect(within(plan).getByRole('checkbox')).toHaveProperty('checked', true)
  expect(screen.getByRole('button', { name: '계획 승인 및 실행' }).closest('[data-ui="coding-input-bar"]')).toBeTruthy()
})

it('shows the saved plan once and docks approval outside the message stream', () => {
  const task: CodingTask = {
    id: 'task', title: '작업', created_at: '', updated_at: '', selected_model: 'model',
    workflow_mode: 'plan_act', pinned_files: [], pending_plan: '## 계획 본문',
    messages: [{ id: 'coding-1', role: 'assistant', content: '## 계획 본문', steps_log: [{ step: 1, tool: 'read', ok: true }] }],
  }
  const onRun = vi.fn()
  const props = { task, isRunning: false, stepsLog: [], livePrompt: null, finalResponse: null, openFile: null, busy: false, onRun, onCancel: vi.fn(), onWorkflowChange: vi.fn(), onOpenModelModal: vi.fn(), onOpenSidebar: vi.fn(), onOpenViewer: vi.fn(), viewerOpen: false }
  const { container, rerender } = render(<CodingChatPane {...props} />)
  expect(screen.getAllByRole('heading', { name: '계획 본문' })).toHaveLength(1)
  const stream = container.querySelector('[data-ui="coding-message-stream"]')!
  const approval = screen.getByRole('button', { name: '계획 승인 및 실행' })
  expect(stream.contains(approval)).toBe(false)
  expect(approval.closest('[data-ui="coding-input-bar"]')).toBeTruthy()
  const heading = screen.getByRole('heading', { name: '계획 본문' })
  const steps = within(stream as HTMLElement).getByLabelText('실행 단계')
  const actionBar = stream.querySelector('[data-ui="message-action-bar"]')!
  expect(heading.compareDocumentPosition(steps) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(steps.compareDocumentPosition(actionBar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  fireEvent.click(approval)
  expect(onRun).toHaveBeenCalledWith('위 계획을 승인합니다. 계획에 따라 코드를 수정해 주세요.', 'act', true)
  rerender(<CodingChatPane {...props} busy />)
  expect(screen.queryByRole('button', { name: '계획 승인 및 실행' })).toBeNull()
  expect(screen.getByText('작업 처리 중')).toBeTruthy()
  rerender(<CodingChatPane {...props} task={{ ...task, pending_plan: null }} />)
  expect(container.querySelector('[data-ui="coding-plan-approval-bar"]')).toBeNull()
})

it('renders a pending plan as an assistant message when no matching response exists', () => {
  const task: CodingTask = {
    id: 'task', title: '작업', created_at: '', updated_at: '', selected_model: 'model',
    workflow_mode: 'plan_act', pinned_files: [], pending_plan: '## 복원된 계획', messages: [],
  }
  const { container } = render(<CodingChatPane task={task} isRunning={false} stepsLog={[]} livePrompt={null} finalResponse={null} openFile={null} busy={false} onRun={vi.fn()} onCancel={vi.fn()} onWorkflowChange={vi.fn()} onOpenModelModal={vi.fn()} onOpenSidebar={vi.fn()} onOpenViewer={vi.fn()} viewerOpen={false} />)
  expect(screen.getAllByRole('heading', { name: '복원된 계획' })).toHaveLength(1)
  expect(container.querySelector('[data-ui="coding-message-stream"]')?.contains(screen.getByRole('heading', { name: '복원된 계획' }))).toBe(true)
  expect(screen.queryByText('새 작업을 시작해 보세요.')).toBeNull()
})