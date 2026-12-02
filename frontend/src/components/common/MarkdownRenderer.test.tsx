// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { MarkdownRenderer } from './MarkdownRenderer'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('renders headings, GFM tables, lists, task checkboxes, and code', () => {
  const markdown = '# 제목\n\n**굵게** `inline`\n\n- [x] 완료\n- [ ] 대기\n\n| 열 | 값 |\n| --- | --- |\n| A | B |\n\n> 인용\n\n```python\nprint(1)\n```'
  render(<MarkdownRenderer content={markdown} />)
  expect(screen.getByRole('heading', { name: '제목' }).tagName).toBe('H1')
  expect(screen.getByText('굵게').tagName).toBe('STRONG')
  expect(screen.getByRole('table').textContent).toContain('값')
  expect(screen.getAllByRole('checkbox')).toHaveLength(2)
  expect(screen.getAllByRole('checkbox')[0]).toHaveProperty('checked', true)
  expect(screen.getByText('inline').tagName).toBe('CODE')
  expect(screen.getByText('print(1)').closest('pre')).not.toBeNull()
  expect(screen.getByText('인용').closest('blockquote')).not.toBeNull()
})

it('copies exact code and reports clipboard failures', async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('denied'))
  vi.stubGlobal('navigator', { clipboard: { writeText } })
  render(<MarkdownRenderer content={'```\nfirst\nsecond\n```'} />)
  fireEvent.click(screen.getByRole('button', { name: '코드 복사' }))
  await waitFor(() => expect(writeText).toHaveBeenCalledWith('first\nsecond\n'))
  expect(await screen.findByText('복사됨')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '코드 복사' }))
  expect((await screen.findByRole('alert')).textContent).toBe('복사 실패')
})