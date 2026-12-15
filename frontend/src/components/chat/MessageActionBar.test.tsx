// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { MessageActionBar } from './MessageActionBar'

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('copies markdown and toggles feedback', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  const onFeedbackChange = vi.fn()
  const { rerender } = render(<MessageActionBar messageId="chat-1" role="assistant" content="**원문**" feedback={1} onFeedbackChange={onFeedbackChange} />)
  fireEvent.click(screen.getByRole('button', { name: '복사' }))
  await waitFor(() => expect(screen.getByRole('button', { name: '복사됨' })).toBeTruthy())
  expect(writeText).toHaveBeenCalledWith('**원문**')
  fireEvent.click(screen.getByRole('button', { name: '좋아요' }))
  expect(onFeedbackChange).toHaveBeenCalledWith(null)
  rerender(<MessageActionBar messageId="chat-1" role="assistant" content="text" feedback={null} onFeedbackChange={onFeedbackChange} />)
  fireEvent.click(screen.getByRole('button', { name: '싫어요' }))
  expect(onFeedbackChange).toHaveBeenCalledWith(-1)
})

it('supports optional menu actions and closes on outside click', () => {
  const action = vi.fn()
  render(<MessageActionBar messageId="coding-1" role="assistant" content="text" feedback={null} extraMenuItems={[{ label: '확장 동작', onClick: action }]} />)
  expect(screen.queryByRole('button', { name: '재시도' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '메시지 메뉴' }))
  fireEvent.click(screen.getByRole('menuitem', { name: '확장 동작' }))
  expect(action).toHaveBeenCalledOnce()
  fireEvent.click(screen.getByRole('button', { name: '메시지 메뉴' }))
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('menu')).toBeNull()
})