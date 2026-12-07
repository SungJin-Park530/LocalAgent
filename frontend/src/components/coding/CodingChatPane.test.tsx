// @vitest-environment jsdom
import { cleanup, render, screen, within } from '@testing-library/react'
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
  const planCard = screen.getByRole('button', { name: '계획 승인 및 실행' }).parentElement!
  expect(within(planCard).getByRole('heading', { name: '승인 계획' })).toBeTruthy()
  expect(within(planCard).getByRole('checkbox')).toHaveProperty('checked', true)
})