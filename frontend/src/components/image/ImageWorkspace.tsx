import { useEffect, useState } from 'react'
import { Eraser, Settings2 } from 'lucide-react'
import { imageApi } from '../../api/image'
import type { ImageGeneration, ImageModel, ImageModels, ImageSettings } from '../../api/image'
import { ImageSettingsModal } from './ImageSettingsModal'
import { ImageTrainView } from './ImageTrainView'
import { ImageGenerateView } from './ImageGenerateView'

export function ImageWorkspace() {
  const [tab, setTab] = useState<'generate' | 'train'>('generate')
  const [settings, setSettings] = useState<ImageSettings | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [connected, setConnected] = useState(false)
  const [models, setModels] = useState<ImageModels>({ checkpoints: [], loras: [], trained_loras: [] })
  const [history, setHistory] = useState<ImageGeneration[]>([])
  const [selectedLora, setSelectedLora] = useState<{ model: ImageModel; sequence: number } | null>(null)
  const [error, setError] = useState('')
  const [unloadingVram, setUnloadingVram] = useState(false)

  async function refreshModels() {
    try { setModels(await imageApi.models()) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  useEffect(() => {
    let active = true
    imageApi.settings().then(result => { if (active) setSettings(result) }).catch(reason => { if (active) setError(String(reason)) })
    imageApi.models().then(result => { if (active) setModels(result) }).catch(reason => { if (active) setError(String(reason)) })
    imageApi.history().then(result => { if (active) setHistory(result) }).catch(reason => { if (active) setError(String(reason)) })
    const refreshStatus = () => imageApi.status().then(result => { if (active) setConnected(result.connected) }).catch(() => { if (active) setConnected(false) })
    void refreshStatus()
    const timer = window.setInterval(refreshStatus, 30000)
    return () => { active = false; window.clearInterval(timer) }
  }, [])

  async function saveSettings(draft: ImageSettings) {
    const saved = await imageApi.saveSettings(draft)
    setSettings(saved)
    setSettingsOpen(false)
    try { const [nextModels, status] = await Promise.all([imageApi.models(), imageApi.status()]); setModels(nextModels); setConnected(status.connected) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  async function unloadVram() {
    setUnloadingVram(true)
    setError('')
    try {
      const result = await imageApi.unloadVram()
      if (!result.success) throw new Error(result.detail || 'VRAM을 비우지 못했습니다')
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setUnloadingVram(false) }
  }

  return <main data-ui="image-workspace-shell" className="flex h-full min-w-0 flex-col bg-canvas">
    <header data-ui="image-studio-header" className="flex min-h-14 shrink-0 flex-wrap items-center gap-3 border-b border-line bg-white px-4 py-2">
      <h1 className="mr-2 text-sm font-bold text-slate-800">이미지 스튜디오</h1>
      <div role="tablist" aria-label="이미지 스튜디오 탭" className="flex rounded-md bg-rail p-1">{([['generate', '이미지 생성'], ['train', 'LoRA 학습']] as const).map(([value, label]) => <button key={value} data-ui={`image-tab-${value}`} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={`rounded px-3 py-1.5 text-xs font-semibold ${tab === value ? 'bg-white text-slate-800 shadow-sm' : 'text-slate-500'}`}>{label}</button>)}</div>
      <div className="ml-auto flex items-center gap-2"><span data-ui="comfyui-status-badge" className={`whitespace-nowrap rounded px-2 py-1 text-xs ${connected ? 'bg-sky-50 text-sky-700' : 'bg-slate-100 text-slate-500'}`}>{connected ? '● ComfyUI 연결됨' : '○ ComfyUI 미연결'}</span><button data-ui="image-unload-vram-btn" type="button" disabled={!settings || unloadingVram} onClick={() => void unloadVram()} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 disabled:opacity-50"><Eraser size={15} />{unloadingVram ? 'VRAM 비우는 중...' : 'VRAM 비우기'}</button><button data-ui="image-settings-btn" type="button" disabled={!settings} onClick={() => setSettingsOpen(true)} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 disabled:opacity-50"><Settings2 size={15} /> 이미지 설정</button></div>
    </header>
    {error && <div role="alert" className="flex shrink-0 items-center justify-between gap-2 border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700"><span>{error}</span><button type="button" onClick={() => setError('')} aria-label="오류 닫기">닫기</button></div>}
    {settings && <><div className={tab === 'generate' ? 'min-h-0 flex-1' : 'hidden'}><ImageGenerateView settings={settings} connected={connected} models={models} history={history} setHistory={setHistory} selectedLora={selectedLora} /></div><div className={tab === 'train' ? 'min-h-0 flex-1' : 'hidden'}><ImageTrainView checkpoints={models.checkpoints} trained={models.trained_loras} initialPreset={settings.default_train_preset} onModelsChanged={refreshModels} onUseLora={model => { setSelectedLora(previous => ({ model, sequence: (previous?.sequence ?? 0) + 1 })); setTab('generate') }} /></div></>}
    {settingsOpen && settings && <ImageSettingsModal settings={settings} onSave={saveSettings} onClose={() => setSettingsOpen(false)} />}
  </main>
}