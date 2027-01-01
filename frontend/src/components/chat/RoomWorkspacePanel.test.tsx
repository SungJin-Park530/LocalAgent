// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { chatApi } from '../../api/chat'
import type { RoomWorkspace } from '../../api/chat'
import { RoomWorkspacePanel } from './RoomWorkspacePanel'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

function workspace(content: string, version: number, updated_by: 'user' | 'agent' = 'user'): RoomWorkspace {
  return { memory: { content, version, updated_by, updated_at: null }, document: { content: '문서', previous_content: '', version: 0, updated_by: 'user', updated_at: null } }
}

it('preserves unsaved drafts when the agent updates and across rooms', async () => {
  const get = vi.spyOn(chatApi, 'getWorkspace')
  get.mockResolvedValueOnce(workspace('기존', 1)).mockResolvedValueOnce(workspace('새 기억', 2, 'agent')).mockResolvedValueOnce(workspace('다른 방', 1)).mockResolvedValueOnce(workspace('새 기억', 2, 'agent'))
  const view = render(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={null} />)
  const editor = await screen.findByLabelText('장기기억') as HTMLTextAreaElement
  await waitFor(() => expect(editor.value).toBe('기존'))
  fireEvent.change(editor, { target: { value: '내 초안' } })
  view.rerender(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={{ roomId: 'one', sequence: 1 }} />)
  expect((await screen.findByRole('alert')).textContent).toContain('서버 내용이 변경')
  expect(editor.value).toBe('내 초안')
  expect((screen.getByRole('button', { name: '저장' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText('마지막 수정: 에이전트')).toBeTruthy()
  view.rerender(<RoomWorkspacePanel roomId="two" open onClose={() => {}} update={null} />)
  await waitFor(() => expect((screen.getByLabelText('장기기억') as HTMLTextAreaElement).value).toBe('다른 방'))
  view.rerender(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={null} />)
  expect((await screen.findByLabelText('장기기억') as HTMLTextAreaElement).value).toBe('내 초안')
  fireEvent.click(screen.getByRole('button', { name: '변경 취소' }))
  await waitFor(() => expect((screen.getByLabelText('장기기억') as HTMLTextAreaElement).value).toBe('새 기억'))
})

it('saves the selected document using its original version', async () => {
  vi.spyOn(chatApi, 'getWorkspace').mockResolvedValue(workspace('기억', 1))
  const save = vi.spyOn(chatApi, 'saveWorkspace').mockResolvedValue({ ...workspace('기억', 1), document: { content: '편집', previous_content: '문서', version: 1, updated_at: null, updated_by: 'user' } })
  render(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={null} />)
  await screen.findByLabelText('장기기억')
  fireEvent.click(screen.getByRole('tab', { name: '문서' }))
  fireEvent.change(screen.getByLabelText('문서'), { target: { value: '편집' } })
  fireEvent.click(screen.getByRole('button', { name: '저장' }))
  await waitFor(() => expect(save).toHaveBeenCalledWith('one', 'document', '편집', 0))
  await waitFor(() => expect(screen.getByText('저장됨')).toBeTruthy())
})

it('shows document changes, preserves drafts, and hides diff in memory', async () => {
  const first = { ...workspace('기억', 1), document: { content: '첫 줄\n새 줄', previous_content: '첫 줄\n이전 줄', version: 2, updated_at: null, updated_by: 'agent' as const } }
  vi.spyOn(chatApi, 'getWorkspace').mockResolvedValue(first)
  render(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={null} />)
  await screen.findByLabelText('장기기억')
  expect(screen.queryByRole('button', { name: 'Diff 보기' })).toBeNull()
  fireEvent.click(screen.getByRole('tab', { name: '문서' }))
  fireEvent.change(screen.getByLabelText('문서'), { target: { value: '미저장 초안' } })
  fireEvent.click(screen.getByRole('button', { name: 'Diff 보기' }))
  expect(screen.getByText('이전 줄')).toBeTruthy()
  expect(screen.getByText('새 줄')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '편집' }))
  expect((screen.getByLabelText('문서') as HTMLTextAreaElement).value).toBe('미저장 초안')
})

it('shows no changes for an empty or identical previous document', async () => {
  const data = { ...workspace('기억', 1), document: { content: '동일', previous_content: '동일', version: 2, updated_at: null, updated_by: 'user' as const } }
  vi.spyOn(chatApi, 'getWorkspace').mockResolvedValue(data)
  render(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={null} />)
  await screen.findByLabelText('장기기억')
  fireEvent.click(screen.getByRole('tab', { name: '문서' }))
  fireEvent.click(screen.getByRole('button', { name: 'Diff 보기' }))
  expect(screen.getByText('변경 내역이 없습니다.')).toBeTruthy()
})

it('refreshes document diff after an agent update', async () => {
  const first = { ...workspace('기억', 1), document: { content: '첫 내용', previous_content: '', version: 1, updated_at: null, updated_by: 'user' as const } }
  const second = { ...first, document: { content: '새 내용', previous_content: '첫 내용', version: 2, updated_at: null, updated_by: 'agent' as const } }
  vi.spyOn(chatApi, 'getWorkspace').mockResolvedValueOnce(first).mockResolvedValueOnce(second)
  const view = render(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={null} />)
  await screen.findByLabelText('장기기억')
  fireEvent.click(screen.getByRole('tab', { name: '문서' }))
  fireEvent.click(screen.getByRole('button', { name: 'Diff 보기' }))
  expect(screen.getByText('변경 내역이 없습니다.')).toBeTruthy()
  view.rerender(<RoomWorkspacePanel roomId="one" open onClose={() => {}} update={{ roomId: 'one', sequence: 1 }} />)
  expect(await screen.findByText('새 내용')).toBeTruthy()
  expect(screen.getByText('첫 내용')).toBeTruthy()
  expect(screen.getByText('마지막 수정: 에이전트')).toBeTruthy()
})