import { request } from './client'
import type { FolderPickResult, OllamaStartResult, OllamaStatus } from '../types'

export type RuntimeStatus = 'stopped' | 'starting' | 'running'
export interface SystemMetrics {
  cpu: { percent: number; freq_ghz: number | null; cores: number | null; threads: number | null }
  ram: { used_gb: number; total_gb: number; percent: number }
  gpu: { name: string; util_percent: number | null; vram_used_gb: number; vram_total_gb: number; vram_percent: number; temp_c: number | null; power_w: number | null } | null
  disks: { device: string; mountpoint: string; used_gb: number; total_gb: number; percent: number; read_mb_s: number | null; write_mb_s: number | null }[]
  network: { send_kbps: number; recv_kbps: number }
}
export interface ServerStatus { status: RuntimeStatus; port: number | null; pid: number | null }
export interface AiRuntime {
  ollama: ServerStatus & { available_models: string[] | null; loaded_models: { name: string; size_vram_gb: number | null; expires_at: string | null }[] | null }
  comfyui: ServerStatus & { system_stats: unknown | null }
}

export const systemApi = {
  getOllamaStatus: (): Promise<OllamaStatus> => request('/api/system/ollama-status'),
  startOllama: (): Promise<OllamaStartResult> => request('/api/system/ollama-start', 'POST'),
  stopOllama: () => request<ServerStatus>('/api/system/ollama-stop', 'POST'),
  runtime: () => request<AiRuntime>('/api/system/ai-runtime'),
  loadModel: (model: string) => request('/api/system/ollama/models/load', 'POST', { model }),
  unloadModel: (model: string) => request('/api/system/ollama/models/unload', 'POST', { model }),
  unloadComfyVram: () => request('/api/system/comfyui/vram/unload', 'POST'),
  pickFolder: (): Promise<FolderPickResult> => request('/api/system/pick-folder', 'POST'),
}