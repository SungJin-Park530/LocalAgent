import { assertOk, request } from './client'
import { readSseStream, type StreamEvent } from './sse'

export interface ImageSettings {
  comfyui_url: string
  comfyui_root_path: string
  train_python_path: string
  prompt_llm_model: string
  tagger_model: string
  ui_mode: 'easy' | 'advanced'
  default_gen_preset: string
  default_train_preset: string
  updated_at?: string
}

export interface ImageModel { name: string; file_path: string; trigger_word: string; base_model: string; id?: number }
export interface ImageModels { checkpoints: ImageModel[]; loras: ImageModel[]; trained_loras: ImageModel[] }
export interface ImageDataset { folder: string; images: { filename: string; caption: string }[] }
export interface ImageTrainStatus { status: string; step: number; total_steps: number; loss: number | null; logs: string[]; error?: string | null }
export interface ImageTrainInput {
  folder: string; name: string; trigger_word: string; base_model: string; preset: string
  epochs?: number; learning_rate?: number; dim?: number; alpha?: number; resolution?: number
}
export interface ImageGenerateInput {
  mode: 'txt2img' | 'img2img'; prompt: string; negative_prompt: string; base_model: string
  base_prompt?: string; base_negative_prompt?: string
  loras: { name: string; weight: number }[]; ratio: string; preset: 'fast' | 'balanced' | 'high'
  steps?: number; cfg?: number; seed: number; batch: number; denoise: number
  reference_image_base64?: string; reference_generation_id?: number
}
export interface ImageGeneration {
  id: number; mode: 'txt2img' | 'img2img'; prompt: string; negative_prompt: string; base_model: string
  base_prompt?: string; base_negative_prompt?: string
  loras_json: string; width: number; height: number; steps: number; cfg: number; seed: number; image_path: string; created_at: string
}
export interface ImagePromptPreset { id: number; name: string; base_prompt: string; base_negative_prompt: string; created_at: string }

async function imageStream(path: string, body: unknown, onEvent: (event: StreamEvent) => void, expected: number) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  await assertOk(response)
  let completed = 0
  await readSseStream(response, event => {
    if (event.type === 'error') throw new Error(String(event.payload.detail || '이미지 생성 실패'))
    if (event.type === 'complete') {
      if (!event.payload.generation || typeof event.payload.generation !== 'object' || typeof (event.payload.generation as { id?: unknown }).id !== 'number' || typeof event.payload.image_url !== 'string') throw new Error('잘못된 이미지 생성 응답입니다')
      completed += 1
    }
    onEvent(event)
  })
  if (completed !== expected) throw new Error(`이미지 스트림이 일찍 종료되었습니다 (${completed}/${expected})`)
}

export function loraModelName(model: ImageModel, root: string): string {
  const normalize = (path: string) => path.replace(/\\/g, '/').replace(/\/+$/, '')
  const directory = `${normalize(root)}/models/loras/`
  const path = normalize(model.file_path)
  if (root.trim() && path.toLowerCase().startsWith(directory.toLowerCase())) {
    const relative = path.slice(directory.length)
    if (relative && !relative.split('/').some(part => part === '.' || part === '..' || !part)) return relative
  }
  if (model.id != null) throw new Error(`LoRA 경로가 ComfyUI 폴더 밖에 있습니다: ${model.file_path}`)
  return model.name
}

export const imageApi = {
  settings: () => request<ImageSettings>('/api/image/settings'),
  saveSettings: (settings: ImageSettings) => request<ImageSettings>('/api/image/settings', 'PUT', settings),
  status: () => request<{ connected: boolean; url: string; status: 'stopped' | 'starting' | 'running'; port: number; pid: number | null }>('/api/image/status'),
  unloadVram: () => request<{ success: boolean; status: string; detail?: string }>('/api/image/vram/unload', 'POST'),
  startServer: () => request<{ status: string; pid: number | null }>('/api/image/server/start', 'POST'),
  stopServer: () => request<{ status: string; pid: number | null; vram?: { success: boolean; detail?: string } }>('/api/image/server/stop', 'POST'),
  models: () => request<ImageModels>('/api/image/models'),
  presets: () => request<ImagePromptPreset[]>('/api/image/presets'),
  savePreset: (data: Pick<ImagePromptPreset, 'name' | 'base_prompt' | 'base_negative_prompt'>) => request<ImagePromptPreset>('/api/image/presets', 'POST', data),
  deletePreset: (id: number) => request<{ deleted: number }>(`/api/image/presets/${id}`, 'DELETE'),
  dataset: (folder: string) => request<ImageDataset>('/api/image/lora/dataset', 'POST', { folder }),
  datasetImageUrl: (folder: string, filename: string) => `/api/image/lora/dataset/image?${new URLSearchParams({ folder, filename })}`,
  saveCaption: (folder: string, filename: string, caption: string) => request('/api/image/lora/caption', 'PUT', { folder, filename, caption }),
  autoTag: (folder: string, trigger_word: string, overwrite = false) => request<Pick<ImageDataset, 'images'>>('/api/image/lora/auto-tag', 'POST', { folder, trigger_word, overwrite }),
  train: (data: ImageTrainInput) => request<ImageTrainStatus>('/api/image/lora/train', 'POST', data),
  trainStatus: () => request<ImageTrainStatus>('/api/image/lora/train/status'),
  stopTrain: () => request<ImageTrainStatus>('/api/image/lora/train/stop', 'POST'),
  generate: (data: ImageGenerateInput, onEvent: (event: StreamEvent) => void) => imageStream('/api/image/generate', data, onEvent, data.batch),
  upscale: (generation_id: number, onEvent: (event: StreamEvent) => void, prompts?: Pick<ImageGenerateInput, 'prompt' | 'negative_prompt' | 'base_prompt' | 'base_negative_prompt'>) => imageStream('/api/image/upscale', { generation_id, ...prompts }, onEvent, 1),
  history: (query = '') => request<ImageGeneration[]>(`/api/image/history${query.trim() ? `?${new URLSearchParams({ q: query.trim() })}` : ''}`),
  deleteHistory: (id: number, deleteFile = false) => request<{ deleted: number; file_deleted: boolean }>(`/api/image/history/${id}?delete_file=${deleteFile}`, 'DELETE'),
  batchDeleteHistory: (ids: number[], deleteFile = false) => request<{ deleted: number[]; files_deleted: number }>('/api/image/history/batch-delete', 'POST', { ids, delete_file: deleteFile }),
  promptAssist: (text: string, model_family: 'sdxl' | 'flux', trigger_words: string[]) => request<{ positive_prompt: string; negative_prompt: string; warning?: string }>('/api/image/prompt-assist', 'POST', { text, model_family, trigger_words }),
  imageUrl: (id: number) => `/api/image/history/${id}/image`,
}