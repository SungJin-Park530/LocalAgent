import { useEffect, useState } from 'react'
import { Power, Settings2 } from 'lucide-react'
import { imageApi } from '../../api/image'
import type { ImageGeneration, ImageModel, ImageModels, ImageSettings } from '../../api/image'
import { ImageSettingsModal } from './ImageSettingsModal'
import { ImageTrainView } from './ImageTrainView'
import { ImageGenerateView } from './ImageGenerateView'
import { SystemIndicator } from '../layout/SystemIndicator'

export function ImageWorkspace() {
  const [tab, setTab] = useState<'generate' | 'train'>('generate')
  const [settings, setSettings] = useState<ImageSettings | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [connected, setConnected] = useState(false)
  const [models, setModels] = useState<ImageModels>({ checkpoints: [], loras: [], trained_loras: [] })
  const [history, setHistory] = useState<ImageGeneration[]>([])
  const [selectedLora, setSelectedLora] = useState<{ model: ImageModel; sequence: number } | null>(null)
  const [error, setError] = useState('')
  const [serverAction, setServerAction] = useState<'starting' | 'stopping' | null>(null)

  async function refreshModels() {
    try { setModels(await imageApi.models()) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  useEffect(() => {
    let active = true
    imageApi.settings().then(result => { if (active) setSettings(result) }).catch(reason => { if (active) setError(String(reason)) })
    imageApi.models().then(result => { if (active) setModels(result) }).catch(reason => { if (active) setError(String(reason)) })
    imageApi.history().then(result => { if (active) setHistory(result) }).catch(reason => { if (active) setError(String(reason)) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    const refreshStatus = () => imageApi.status().then(result => {
      if (!active) return
      setConnected(result.connected)
      if (result.connected && serverAction === 'starting') setServerAction(null)
      else if (result.status === 'starting' && serverAction === null) setServerAction('starting')
    }).catch(() => { if (active) setConnected(false) })
    void refreshStatus()
    const timer = window.setInterval(refreshStatus, serverAction === 'starting' ? 1500 : 30000)
    const timeout = serverAction === 'starting' ? window.setTimeout(() => {
      setServerAction(null)
      setError('ComfyUI 기동 시간을 초과했습니다. 서버 상태를 확인하세요.')
    }, 120000) : undefined
    return () => { active = false; window.clearInterval(timer); window.clearTimeout(timeout) }
  }, [serverAction])

  async function saveSettings(draft: ImageSettings) {
    const saved = await imageApi.saveSettings(draft)
    setSettings(saved)
    setSettingsOpen(false)
    try { const [nextModels, status] = await Promise.all([imageApi.models(), imageApi.status()]); setModels(nextModels); setConnected(status.connected) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  async function toggleServer() {
    const action = connected ? 'stopping' : 'starting'
    setServerAction(action)
    setError('')
    try {
      if (action === 'starting') {
        await imageApi.startServer()
        const status = await imageApi.status()
        setConnected(status.connected)
        if (status.connected) setServerAction(null)
      } else {
        const result = await imageApi.stopServer()
        const status = await imageApi.status()
        setConnected(status.connected)
        setServerAction(null)
        if (result.vram && !result.vram.success) setError(`서버는 종료했지만 VRAM 해제 요청에 실패했습니다: ${result.vram.detail || '연결 오류'}`)
      }
    } catch (reason) { setServerAction(null); setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  return <main data-ui="image-workspace-shell" className="flex h-full min-w-0 flex-col bg-canvas">
    <header data-ui="image-studio-header" className="flex min-h-14 shrink-0 flex-wrap items-center gap-3 border-b border-line bg-white px-4 py-2">
      <h1 className="mr-2 text-sm font-bold text-slate-800">이미지 스튜디오</h1>
      <div role="tablist" aria-label="이미지 스튜디오 탭" className="flex rounded-md bg-rail p-1">{([['generate', '이미지 생성'], ['train', 'LoRA 학습']] as const).map(([value, label]) => <button key={value} data-ui={`image-tab-${value}`} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={`rounded px-3 py-1.5 text-xs font-semibold ${tab === value ? 'bg-white text-slate-800 shadow-sm' : 'text-slate-500'}`}>{label}</button>)}</div>
      <div className="ml-auto flex flex-wrap items-center gap-2"><span data-ui="comfyui-status-badge" className={`whitespace-nowrap rounded px-2 py-1 text-xs ${connected ? 'bg-sky-50 text-sky-700' : 'bg-slate-100 text-slate-500'}`}>{connected ? '● ComfyUI 연결됨' : '○ ComfyUI 미연결'}</span><button data-ui="comfyui-server-toggle-btn" type="button" disabled={!settings || serverAction !== null} onClick={() => void toggleServer()} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 disabled:opacity-50"><Power size={15} />{serverAction === 'starting' ? 'ComfyUI 기동 중...' : serverAction === 'stopping' ? 'ComfyUI 종료 중...' : connected ? 'ComfyUI 종료' : 'ComfyUI 시작'}</button><button data-ui="image-settings-btn" type="button" disabled={!settings} onClick={() => setSettingsOpen(true)} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 disabled:opacity-50"><Settings2 size={15} /> 이미지 설정</button><SystemIndicator /></div>
    </header>
    {error && <div role="alert" className="flex shrink-0 items-center justify-between gap-2 border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700"><span>{error}</span><button type="button" onClick={() => setError('')} aria-label="오류 닫기">닫기</button></div>}
    {settings && <><div className={tab === 'generate' ? 'min-h-0 flex-1' : 'hidden'}><ImageGenerateView settings={settings} connected={connected} models={models} history={history} setHistory={setHistory} selectedLora={selectedLora} /></div><div className={tab === 'train' ? 'min-h-0 flex-1' : 'hidden'}><ImageTrainView checkpoints={models.checkpoints} trained={models.trained_loras} initialPreset={settings.default_train_preset} onModelsChanged={refreshModels} onUseLora={model => { setSelectedLora(previous => ({ model, sequence: (previous?.sequence ?? 0) + 1 })); setTab('generate') }} /></div></>}
    {settingsOpen && settings && <ImageSettingsModal settings={settings} onSave={saveSettings} onClose={() => setSettingsOpen(false)} />}
  </main>
}