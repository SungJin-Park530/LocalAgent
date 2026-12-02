import { request } from './client'
import type { FolderPickResult, OllamaStartResult, OllamaStatus } from '../types'

export const systemApi = {
  getOllamaStatus: (): Promise<OllamaStatus> => request('/api/system/ollama-status'),
  startOllama: (): Promise<OllamaStartResult> => request('/api/system/ollama-start', 'POST'),
  pickFolder: (): Promise<FolderPickResult> => request('/api/system/pick-folder', 'POST'),
}