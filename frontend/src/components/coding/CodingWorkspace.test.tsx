// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'
import type { CodingState, CodingTask, DiffResult, OllamaStatus } from '../../types'
import { CodingWorkspace } from './CodingWorkspace'

const workspacePath = '/api/coding/workspaces/ws'
const taskPath = `${workspacePath}/tasks/task-1`
const filePath = 'src/main.py'
const original = 'print("old")\n'
const edited = 'print("new")\n'
const status: OllamaStatus = { connected: true, message: 'connected', models: ['gemma4:12b', 'local-model:latest'] }
const health: ReturnType<typeof useOllamaHealth> = {
  status,
  error: null,
  isStarting: false,
  refresh: vi.fn(async () => status),
  start: vi.fn(async () => ({ status: 'already_running' as const, message: 'connected', models: status.models })),
}

function makeTask(id = 'task-1', title = '기존 작업'): CodingTask {
  return {
    id, title, messages: [], pending_plan: null, workflow_mode: 'plan_act',
    pinned_files: [], selected_model: 'gemma4:12b', created_at: '', updated_at: '',
  }
}

function jsonResponse(body: unknown, statusCode = 200) {
  return new Response(JSON.stringify(body), { status: statusCode, headers: { 'Content-Type': 'application/json' } })
}

function fixture(options: { holdRun?: boolean; cancelConflict?: boolean; diffConflictAfterCancel?: boolean; modelSaveFails?: boolean } = {}) {
  const task = makeTask()
  const state: CodingState = {
    version: 1, active_workspace_id: 'ws', workspaces: {
      ws: { id: 'ws', name: '프로젝트', root_path: 'F:/project', connected: true, coding_model_config: { plan_model: 'gemma4:12b', act_model: 'gemma4:12b' }, active_task_id: task.id, tasks: { [task.id]: task }, created_at: '', updated_at: '' },
      disconnected: { id: 'disconnected', name: '연결 해제된 프로젝트', root_path: 'F:/old', connected: false, coding_model_config: { plan_model: 'gemma4:12b', act_model: 'gemma4:12b' }, active_task_id: '', tasks: {}, created_at: '', updated_at: '' },
    },
  }
  let content = original
  let changed = false
  let retryDiff = false
  let controller: ReadableStreamDefaultController<Uint8Array> | undefined
  const workspace = state.workspaces.ws
  const calls: { url: string; method: string; body: unknown }[] = []
  const fetchMock = vi.fn(async (input: string | URL | Request, init: RequestInit = {}) => {
    const url = String(input)
    const method = init.method ?? 'GET'
    const body = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    calls.push({ url, method, body })

    if (url === '/api/coding/state' && method === 'GET') return jsonResponse(state)
    if (url === `${workspacePath}/model-config` && method === 'PATCH') {
      if (options.modelSaveFails) return jsonResponse({ detail: '모델 저장 실패' }, 500)
      workspace.coding_model_config = body
      return jsonResponse(workspace)
    }
    if (url === `${workspacePath}/tree` && method === 'GET') return jsonResponse({ tree: 'project/\n  src/\n    main.py\n    image.png [Asset, 1 KB]' })
    if (url === `${workspacePath}/file?path=${encodeURIComponent(filePath)}` && method === 'GET') return jsonResponse({ path: filePath, content, line_count: 1 })
    if (url === `${workspacePath}/file` && method === 'PUT') {
      content = body.content
      changed = true
      return jsonResponse({ path: body.path, line_count: 1 })
    }
    if (url === `${workspacePath}/diff` && method === 'GET') {
      if (retryDiff) {
        retryDiff = false
        return jsonResponse({ detail: 'Workspace is busy' }, 409)
      }
      const diff: DiffResult = { unified_diff: changed ? '-old\n+new' : '', files: changed ? [{ file_path: filePath, original, modified: content }] : [] }
      return jsonResponse(diff)
    }
    if (url === `${workspacePath}/undo` && method === 'POST') {
      content = original
      changed = false
      return jsonResponse({ restored: [filePath] })
    }
    if (url === `${workspacePath}/tasks` && method === 'POST') {
      const created = makeTask('task-2', '새 작업')
      workspace.tasks[created.id] = created
      workspace.active_task_id = created.id
      return jsonResponse(created, 201)
    }
    if (url === `${workspacePath}/tasks/task-2` && method === 'PATCH') {
      Object.assign(workspace.tasks['task-2'], body)
      return jsonResponse(workspace.tasks['task-2'])
    }
    if (url === taskPath && method === 'PATCH') {
      Object.assign(task, body)
      return jsonResponse(task)
    }
    if (url === `${workspacePath}/tasks/task-2` && method === 'DELETE') {
      delete workspace.tasks['task-2']
      workspace.active_task_id = 'task-1'
      return jsonResponse({ deleted: 'task-2' })
    }
    if (url === `${taskPath}/run` && method === 'POST') {
      if (options.holdRun) {
        const stream = new ReadableStream<Uint8Array>({ start(value) { controller = value } })
        init.signal?.addEventListener('abort', () => controller?.error(new DOMException('Aborted', 'AbortError')))
        return new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } })
      }
      const responseText = body.phase === 'plan' ? '계획을 작성했습니다.' : '파일을 수정했습니다.'
      task.messages.push({ role: 'user', content: body.prompt }, { role: 'assistant', content: responseText, steps_log: [] })
      task.pending_plan = body.phase === 'plan' ? responseText : null
      if (body.phase === 'act') { content = edited; changed = true }
      const event = { type: 'final', payload: { content: responseText, steps_log: [], stopped: false, phase: body.phase } }
      return new Response(`event: final\ndata: ${JSON.stringify(event)}\n\n`, { headers: { 'Content-Type': 'text/event-stream' } })
    }
    if (url === '/api/coding/tasks/task-1/cancel' && method === 'POST') {
      retryDiff = Boolean(options.diffConflictAfterCancel)
      return options.cancelConflict ? jsonResponse({ detail: 'Already finished' }, 409) : jsonResponse({ cancel_requested: true })
    }
    throw new Error(`Unexpected request: ${method} ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  return { calls, fetchMock }
}

async function openWorkspace() {
  render(<CodingWorkspace health={health} />)
  await screen.findByRole('button', { name: '기존 작업' })
  await waitFor(() => expect(screen.getByRole('button', { name: '새 작업' }).hasAttribute('disabled')).toBe(false))
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('CodingWorkspace', () => {
  it('saves workspace model settings and retains them on reopening', async () => {
    const { calls } = fixture()
    await openWorkspace()
    expect(screen.queryByRole('combobox', { name: 'Model' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '워크플로 모드' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '모델 설정' }))
    const dialog = screen.getByRole('dialog', { name: '모델 설정' })
    expect(within(dialog).getByText('프로젝트')).toBeTruthy()
    expect(within(dialog).getByText(/\.key\.tomato/)).toBeTruthy()
    fireEvent.change(within(dialog).getByLabelText('Plan 모델'), { target: { value: 'ollama:local-model:latest' } })
    fireEvent.change(within(dialog).getByLabelText('Act 모델'), { target: { value: 'coder:qwen2.5-coder:14b' } })
    fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: '모델 설정' })).toBeNull())
    expect(calls).toContainEqual({ url: `${workspacePath}/model-config`, method: 'PATCH', body: { plan_model: 'ollama:local-model:latest', act_model: 'coder:qwen2.5-coder:14b' } })
    expect(calls.some(call => call.url === taskPath && call.method === 'PATCH')).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: '워크플로 모드' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '모델 설정' }))
    expect((screen.getByLabelText('Plan 모델') as HTMLSelectElement).value).toBe('ollama:local-model:latest')
    expect((screen.getByLabelText('Act 모델') as HTMLSelectElement).value).toBe('coder:qwen2.5-coder:14b')
  })

  it('keeps the draft and error on save failure and discards it on cancel', async () => {
    const { calls } = fixture({ modelSaveFails: true })
    await openWorkspace()
    fireEvent.click(screen.getByRole('button', { name: '워크플로 모드' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '모델 설정' }))
    fireEvent.change(screen.getByLabelText('Plan 모델'), { target: { value: 'ollama:local-model:latest' } })
    fireEvent.click(screen.getByRole('button', { name: '저장' }))
    expect((await screen.findByRole('alert')).textContent).toContain('모델 저장 실패')
    expect((screen.getByLabelText('Plan 모델') as HTMLSelectElement).value).toBe('ollama:local-model:latest')
    fireEvent.click(screen.getByRole('button', { name: '취소' }))
    fireEvent.click(screen.getByRole('button', { name: '워크플로 모드' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '모델 설정' }))
    expect((screen.getByLabelText('Plan 모델') as HTMLSelectElement).value).toBe('gemma4:12b')
    fireEvent.keyDown(screen.getByRole('dialog', { name: '모델 설정' }), { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: '모델 설정' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '워크플로 모드' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '모델 설정' }))
    const overlay = document.querySelector<HTMLElement>('[data-ui="coding-model-overlay"]')!
    fireEvent.click(overlay)
    expect(screen.queryByRole('dialog', { name: '모델 설정' })).toBeNull()
    expect(calls.filter(call => call.url === `${workspacePath}/model-config`)).toHaveLength(1)
  })

  it('hides disconnected workspaces and changes workflow mode through the menu', async () => {
    const { calls } = fixture()
    await openWorkspace()
    fireEvent.click(screen.getByRole('button', { name: '워크스페이스 설정' }))
    expect(screen.queryByRole('button', { name: '연결 해제된 프로젝트' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '워크플로 모드' }))
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Act' }))
    await waitFor(() => expect(calls).toContainEqual({ url: taskPath, method: 'PATCH', body: { workflow_mode: 'auto_act' } }))
    await waitFor(() => expect(screen.getByRole('button', { name: '워크플로 모드' }).textContent).toContain('Act'))
  })

  it('initializes state and opens a text file from the project tree', async () => {
    const { calls } = fixture()
    await openWorkspace()
    expect(screen.getAllByText('파일을 선택하세요')).toHaveLength(2)
    await waitFor(() => expect(calls).toContainEqual({ url: `${workspacePath}/diff`, method: 'GET', body: undefined }))
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 파일' }))
    fireEvent.click(await screen.findByRole('button', { name: 'src' }))
    fireEvent.click(await screen.findByRole('button', { name: 'main.py' }))
    expect(await screen.findByRole('button', { name: `파일 보기: ${filePath}` })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'image.png' }).hasAttribute('disabled')).toBe(true)
    expect(calls).toContainEqual({ url: `${workspacePath}/file?path=${encodeURIComponent(filePath)}`, method: 'GET', body: undefined })
  })

  it('edits and saves a file, displays its diff, and restores it with undo', async () => {
    const { calls } = fixture()
    await openWorkspace()
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 파일' }))
    fireEvent.click(await screen.findByRole('button', { name: 'src' }))
    fireEvent.click(await screen.findByRole('button', { name: 'main.py' }))
    fireEvent.click(await screen.findByRole('button', { name: '파일 편집' }))
    const editor = screen.getByRole('textbox', { name: 'main.py 편집' }) as HTMLTextAreaElement
    expect(editor.value).toBe(original)
    fireEvent.change(editor, { target: { value: edited } })
    expect(screen.getByLabelText('저장되지 않은 변경사항')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '파일 저장' }))
    await screen.findByText('파일이 저장되었습니다.')
    expect(calls).toContainEqual({ url: `${workspacePath}/file`, method: 'PUT', body: { path: filePath, content: edited } })
    expect(within(screen.getByRole('navigation', { name: '변경된 파일' })).getByText(filePath)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Diff 비교' }))
    expect(screen.getByLabelText('줄별 Diff').textContent).toContain('print("old")')
    expect(screen.getByLabelText('줄별 Diff').textContent).toContain('print("new")')
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
    await screen.findByText(`복원됨: ${filePath}`)
    expect(screen.queryByRole('navigation', { name: '변경된 파일' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '코드 보기' }))
    expect((screen.getByRole('textbox', { name: 'main.py 편집' }) as HTMLTextAreaElement).value).toBe(original)
    expect(calls).toContainEqual({ url: `${workspacePath}/undo`, method: 'POST', body: undefined })
  })

  it('creates, renames, and deletes a task while refreshing state', async () => {
    const { calls } = fixture()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await openWorkspace()
    fireEvent.click(screen.getByRole('button', { name: '새 작업' }))
    fireEvent.click(screen.getByRole('button', { name: '확인' }))
    const created = await screen.findByRole('button', { name: '새 작업', current: true })
    expect(created).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '새 작업 메뉴' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '이름 변경' }))
    const title = screen.getByRole('textbox', { name: '작업 이름' })
    fireEvent.change(title, { target: { value: '수정 작업' } })
    fireEvent.submit(title.closest('form')!)
    await screen.findByRole('button', { name: '수정 작업', current: true })
    fireEvent.click(screen.getByRole('button', { name: '수정 작업 메뉴' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '삭제' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: '수정 작업' })).toBeNull())
    expect(screen.getByRole('button', { name: '기존 작업', current: true })).toBeTruthy()
    expect(calls).toContainEqual({ url: `${workspacePath}/tasks`, method: 'POST', body: {} })
    expect(calls).toContainEqual({ url: `${workspacePath}/tasks/task-2`, method: 'PATCH', body: { title: '수정 작업' } })
    expect(calls).toContainEqual({ url: `${workspacePath}/tasks/task-2`, method: 'DELETE', body: undefined })
  })

  it('pins and unpins a file on the selected task', async () => {
    const { calls } = fixture()
    await openWorkspace()
    fireEvent.click(screen.getByRole('button', { name: /고정 파일/ }))
    fireEvent.change(screen.getByLabelText('고정할 파일 경로'), { target: { value: filePath } })
    fireEvent.click(screen.getByRole('button', { name: '파일 고정' }))
    fireEvent.click(await screen.findByRole('button', { name: `${filePath} 고정 해제` }))
    await waitFor(() => expect(screen.queryByRole('button', { name: `${filePath} 고정 해제` })).toBeNull())
    expect(calls).toContainEqual({ url: taskPath, method: 'PATCH', body: { pinned_files: [filePath] } })
    expect(calls).toContainEqual({ url: taskPath, method: 'PATCH', body: { pinned_files: [] } })
  })

  it('protects unsaved changes before running or undoing', async () => {
    const { calls } = fixture()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await openWorkspace()
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 파일' }))
    fireEvent.click(await screen.findByRole('button', { name: 'src' }))
    fireEvent.click(await screen.findByRole('button', { name: 'main.py' }))
    fireEvent.click(await screen.findByRole('button', { name: '파일 편집' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'main.py 편집' }), { target: { value: edited } })
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
    expect(confirm).toHaveBeenCalled()
    expect(calls.some(call => call.url === `${workspacePath}/undo`)).toBe(false)
    expect((screen.getByRole('textbox', { name: 'main.py 편집' }) as HTMLTextAreaElement).value).toBe(edited)
  })

  it('approves a completed plan and focuses the first file changed by act', async () => {
    const { calls } = fixture()
    await openWorkspace()
    fireEvent.change(screen.getByRole('textbox', { name: '작업 메시지' }), { target: { value: '코드를 수정해 주세요' } })
    fireEvent.click(screen.getByRole('button', { name: '메시지 전송' }))
    const approval = await screen.findByRole('button', { name: '계획 승인 및 실행' })
    await waitFor(() => expect(approval.hasAttribute('disabled')).toBe(false))
    expect(screen.getAllByText('계획을 작성했습니다.')).toHaveLength(1)
    fireEvent.click(approval)
    expect(screen.queryByRole('button', { name: '계획 승인 및 실행' })).toBeNull()
    expect(screen.getByText('작업 처리 중')).toBeTruthy()
    await screen.findByRole('button', { name: `파일 보기: ${filePath}` })
    expect(screen.getByText('파일을 수정했습니다.')).toBeTruthy()
    expect(screen.queryByText('계획 승인 대기')).toBeNull()
    const runCalls = calls.filter(call => call.url === `${taskPath}/run`)
    expect(runCalls).toEqual([
      { url: `${taskPath}/run`, method: 'POST', body: { prompt: '코드를 수정해 주세요', phase: 'plan', approve_plan: false } },
      { url: `${taskPath}/run`, method: 'POST', body: { prompt: '위 계획을 승인합니다. 계획에 따라 코드를 수정해 주세요.', phase: 'act', approve_plan: true } },
    ])
    const actIndex = calls.findIndex(call => call === runCalls[1])
    expect(calls.slice(actIndex + 1).map(call => call.url)).toEqual([
      `${workspacePath}/diff`, '/api/coding/state', `${workspacePath}/file?path=${encodeURIComponent(filePath)}`,
    ])
    expect(within(screen.getByRole('navigation', { name: '변경된 파일' })).getByRole('button', { current: true }).textContent).toContain(filePath)
  })

  it('reports a 409 cancellation and retries a busy diff before restoring state', async () => {
    const { calls } = fixture({ holdRun: true, cancelConflict: true, diffConflictAfterCancel: true })
    await openWorkspace()
    fireEvent.change(screen.getByRole('textbox', { name: '작업 메시지' }), { target: { value: '작업 실행' } })
    fireEvent.click(screen.getByRole('button', { name: '메시지 전송' }))
    fireEvent.click(await screen.findByRole('button', { name: '실행 중단' }))
    expect((await screen.findByRole('alert')).textContent).toContain('중단 요청 실패')
    await waitFor(() => expect(calls.filter(call => call.url === `${workspacePath}/diff`)).toHaveLength(3), { timeout: 2000 })
    await waitFor(() => expect(screen.getByRole('button', { name: '새 작업' }).hasAttribute('disabled')).toBe(false))
    expect(screen.getByRole('alert').textContent).toContain('Already finished')
    expect(calls).toContainEqual({ url: '/api/coding/tasks/task-1/cancel', method: 'POST', body: undefined })
    expect(calls.filter(call => call.url === '/api/coding/state')).toHaveLength(2)
  })
})