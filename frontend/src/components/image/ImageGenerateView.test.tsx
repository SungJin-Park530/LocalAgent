// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { imageApi } from '../../api/image'
import type { ImageSettings } from '../../api/image'
import { ImageGenerateView } from './ImageGenerateView'

const settings: ImageSettings = { comfyui_url: '', comfyui_root_path: '', train_python_path: '', prompt_llm_model: '', tagger_model: '', ui_mode: 'easy', default_gen_preset: 'balanced', default_train_preset: 'standard' }
const model = { name: 'model', file_path: 'model', trigger_word: '', base_model: '' }
const presets = [{ id: 2, name: '테스트', base_prompt: 'base positive', base_negative_prompt: 'base negative', created_at: '' }]

afterEach(() => { cleanup(); vi.restoreAllMocks() })

it('applies both preset values, saves edited values and sends separated prompts', async () => {
  vi.spyOn(imageApi, 'presets').mockResolvedValue(presets)
  const save = vi.spyOn(imageApi, 'savePreset').mockResolvedValue({ ...presets[0], id: 3, name: '새 프리셋' })
  const generate = vi.spyOn(imageApi, 'generate').mockResolvedValue(undefined)
  render(<ImageGenerateView settings={settings} connected models={{ checkpoints: [model], loras: [], trained_loras: [] }} history={[]} setHistory={vi.fn()} selectedLora={null} />)
  await screen.findByRole('option', { name: '테스트' })
  fireEvent.change(screen.getByLabelText('프롬프트 프리셋'), { target: { value: '2' } })
  fireEvent.click(screen.getByRole('button', { name: '기본값 넣기' }))
  expect(screen.getByText('긍정·부정 기본값 적용됨')).toBeTruthy()
  const positive = screen.getByLabelText('긍정 기본 프롬프트') as HTMLTextAreaElement
  const negative = screen.getByLabelText('부정 기본 프롬프트') as HTMLTextAreaElement
  expect(positive.value).toBe('base positive')
  expect(negative.value).toBe('base negative')
  expect(positive.className).toBe(negative.className)
  fireEvent.change(positive, { target: { value: 'edited positive' } })
  fireEvent.change(negative, { target: { value: 'edited negative' } })
  fireEvent.change(screen.getByLabelText('프리셋 이름'), { target: { value: '새 프리셋' } })
  fireEvent.click(screen.getByRole('button', { name: '프리셋 저장' }))
  await waitFor(() => expect(save).toHaveBeenCalledWith({ name: '새 프리셋', base_prompt: 'edited positive', base_negative_prompt: 'edited negative' }))
  fireEvent.change(screen.getByLabelText('긍정 사용자 프롬프트'), { target: { value: 'subject' } })
  fireEvent.change(screen.getByLabelText('부정 사용자 프롬프트'), { target: { value: 'blur' } })
  fireEvent.change(screen.getByLabelText('베이스 모델'), { target: { value: 'model' } })
  fireEvent.click(screen.getByRole('button', { name: '이미지 생성' }))
  await waitFor(() => expect(generate).toHaveBeenCalledWith(expect.objectContaining({ prompt: 'subject', negative_prompt: 'blur', base_prompt: 'edited positive', base_negative_prompt: 'edited negative' }), expect.any(Function)))
})