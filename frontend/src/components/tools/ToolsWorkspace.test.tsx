// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { NavigationRail } from '../layout/NavigationRail'
import { ToolsWorkspace } from './ToolsWorkspace'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('places tools between chat and coding', () => {
  const change = vi.fn()
  render(<NavigationRail mode="chat" onModeChange={change} />)
  const buttons = Array.from(screen.getByRole('navigation').querySelectorAll('button'))
  expect(buttons.map(button => button.getAttribute('aria-label')).slice(1, 4)).toEqual(['채팅', '도구', '코딩'])
  expect(screen.getByRole('button', { name: '도구' }).getAttribute('data-ui')).toBe('nav-tools')
  fireEvent.click(screen.getByRole('button', { name: '도구' }))
  expect(change).toHaveBeenCalledWith('tools')
})

it('requires confirmation for permanent deletion and supports Shift+Delete', async () => {
  const fetchMock = vi.fn(async (url: string) => {
    if (url === '/api/tools/files/search') return Response.json({ items: [{ name: 'one.txt', path: 'C:\\one.txt', modified: '2026-01-01', size: 12 }] })
    if (url === '/api/files/delete') return Response.json({ ok: true })
    throw new Error(url)
  })
  vi.stubGlobal('fetch', fetchMock)
  render(<ToolsWorkspace />)
  fireEvent.click(screen.getByRole('tab', { name: '파일 관리' }))
  fireEvent.change(screen.getByLabelText('폴더 경로'), { target: { value: 'C:\\' } })
  fireEvent.click(screen.getByRole('button', { name: '검색' }))
  const open = await screen.findByRole('button', { name: '파일 열기' })
  fireEvent.keyDown(open, { key: 'Delete', shiftKey: true })
  const dialog = screen.getByRole('dialog')
  expect(within(dialog).getByText('휴지통을 거치지 않고 즉시 삭제합니다. 이 작업은 되돌릴 수 없습니다.')).toBeTruthy()
  expect(fetchMock.mock.calls.filter(([url]) => url === '/api/files/delete')).toHaveLength(0)
  fireEvent.click(within(dialog).getByRole('button', { name: '취소' }))
  fireEvent.click(screen.getByRole('button', { name: '휴지통으로 이동' }))
  expect(within(screen.getByRole('dialog')).getByText(/OS 휴지통으로 이동합니다/)).toBeTruthy()
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '확인' }))
  await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => url === '/api/files/delete')).toHaveLength(1))
})

it('applies assistant filters only to the selected tool', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/tools/assistant') return Response.json({ message: '검색 조건을 설정했습니다.', filters: { keyword: '문서', domain: 'example.com' } })
    throw new Error(url)
  }))
  render(<ToolsWorkspace />)
  fireEvent.change(screen.getByLabelText('도구 보조 메시지'), { target: { value: 'example.com 문서 기록' } })
  fireEvent.click(screen.getByRole('button', { name: '전송' }))
  await screen.findByText('검색 조건을 설정했습니다.')
  expect((screen.getByLabelText('키워드 / 주제') as HTMLInputElement).value).toBe('문서')
  expect((screen.getByLabelText('도메인') as HTMLInputElement).value).toBe('example.com')
})

it('sorts the shopping comparison table by price', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/tools/shopping/search') return Response.json({ items: [{ title: '비싼 상품', price_value: 30000 }, { title: '저렴한 상품', price_value: 10000 }], sort_notice: '정렬 정보 없음' })
    throw new Error(url)
  }))
  render(<ToolsWorkspace />)
  fireEvent.click(screen.getByRole('tab', { name: '쇼핑 보조' }))
  fireEvent.change(screen.getByLabelText('검색어 / 상품명'), { target: { value: '상품' } })
  fireEvent.click(screen.getByRole('button', { name: '검색' }))
  await screen.findByText('비싼 상품')
  fireEvent.click(screen.getByRole('button', { name: '가격 ↕' }))
  const rows = within(screen.getByRole('table')).getAllByRole('row')
  expect(rows[1].textContent).toContain('저렴한 상품')
  expect(screen.getByText('정렬 정보 없음')).toBeTruthy()
})