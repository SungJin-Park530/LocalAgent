import { useEffect, useRef, useState } from 'react'
import { FolderOpen, ImageOff } from 'lucide-react'
import { ApiError } from '../../api/client'
import { imageApi } from '../../api/image'
import type { ImageDataset, ImageModel, ImageTrainInput, ImageTrainStatus } from '../../api/image'
import { systemApi } from '../../api/system'

const field = 'w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-800'
const button = 'rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50'
const presets = [['fast', '빠른 테스트'], ['standard', '표준 캐릭터·화풍'], ['high', '고정밀 학습']] as const

export function ImageTrainView({ checkpoints, trained, initialPreset, onUseLora, onModelsChanged }: { checkpoints: ImageModel[]; trained: ImageModel[]; initialPreset: string; onUseLora: (model: ImageModel) => void; onModelsChanged: () => void | Promise<void> }) {
  const [folder, setFolder] = useState('')
  const [dataset, setDataset] = useState<ImageDataset | null>(null)
  const [captions, setCaptions] = useState<Record<string, string>>({})
  const captionsRef = useRef<Record<string, string>>({})
  const savedRef = useRef<Record<string, string>>({})
  const savesRef = useRef<Promise<void>>(Promise.resolve())
  const refreshRef = useRef(onModelsChanged)
  const previousStatusRef = useRef('')
  refreshRef.current = onModelsChanged
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [name, setName] = useState('')
  const [trigger, setTrigger] = useState('')
  const [baseModel, setBaseModel] = useState('')
  const [preset, setPreset] = useState(initialPreset)
  const [advanced, setAdvanced] = useState(false)
  const [epochs, setEpochs] = useState(10)
  const [learningRate, setLearningRate] = useState(0.0001)
  const [dim, setDim] = useState(32)
  const [alpha, setAlpha] = useState(16)
  const [resolution, setResolution] = useState(1024)
  const [status, setStatus] = useState<ImageTrainStatus>({ status: 'idle', step: 0, total_steps: 0, loss: null, logs: [] })

  useEffect(() => {
    let active = true
    let timer: number
    async function poll() {
      try {
        const next = await imageApi.trainStatus()
        if (!active) return
        setStatus(next)
        if (next.status === 'completed' && previousStatusRef.current !== 'completed') void refreshRef.current()
        previousStatusRef.current = next.status
      } catch (reason) { if (active) setError(reason instanceof Error ? reason.message : String(reason)) }
      if (active) timer = window.setTimeout(poll, 2000)
    }
    void poll()
    return () => { active = false; window.clearTimeout(timer) }
  }, [])

  function applyDataset(next: ImageDataset) {
    const values = Object.fromEntries(next.images.map(image => [image.filename, image.caption]))
    captionsRef.current = values; savedRef.current = { ...values }; setCaptions(values); setDataset(next); setFolder(next.folder)
  }

  function saveCaption(filename: string) {
    if (!dataset) return Promise.resolve()
    const folderPath = dataset.folder
    const text = captionsRef.current[filename] ?? ''
    const save = savesRef.current.catch(() => {}).then(async () => {
      if (savedRef.current[filename] === text) return
      await imageApi.saveCaption(folderPath, filename, text)
      savedRef.current[filename] = text
    })
    savesRef.current = save
    return save
  }

  async function flushCaptions() {
    await savesRef.current.catch(() => {})
    if (!dataset) return
    for (const image of dataset.images) {
      while (captionsRef.current[image.filename] !== savedRef.current[image.filename]) await saveCaption(image.filename)
    }
  }

  async function loadFolder(path: string) {
    if (!path.trim()) return
    setBusy(true); setError('')
    try { await flushCaptions(); applyDataset(await imageApi.dataset(path)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy(false) }
  }

  async function pickFolder() {
    setError('')
    try { const result = await systemApi.pickFolder(); if (result.path) await loadFolder(result.path) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  async function autoTag() {
    if (!dataset) return
    setBusy(true); setError('')
    try {
      await flushCaptions()
      let result
      try { result = await imageApi.autoTag(dataset.folder, trigger) }
      catch (reason) {
        if (!(reason instanceof ApiError) || reason.status !== 409) throw reason
        if (!window.confirm('기존 캡션을 덮어쓰시겠습니까?')) return
        result = await imageApi.autoTag(dataset.folder, trigger, true)
      }
      applyDataset({ folder: dataset.folder, images: result.images })
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy(false) }
  }

  async function startTraining() {
    if (!dataset) return
    setBusy(true); setError('')
    try {
      await flushCaptions()
      const input: ImageTrainInput = { folder: dataset.folder, name, trigger_word: trigger, base_model: baseModel, preset, ...(advanced ? { epochs, learning_rate: learningRate, dim, alpha, resolution } : {}) }
      const next = await imageApi.train(input)
      previousStatusRef.current = next.status
      setStatus(next)
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy(false) }
  }

  async function stopTraining() {
    setError('')
    try { setStatus(await imageApi.stopTrain()) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  const running = status.status === 'running'
  const percent = status.total_steps > 0 ? Math.max(0, Math.min(100, status.step / status.total_steps * 100)) : 0
  return <div data-ui="image-train-view" className="grid h-full min-h-0 overflow-y-auto lg:grid-cols-[minmax(240px,1fr)_minmax(240px,0.9fr)_minmax(300px,1.5fr)] lg:overflow-hidden">
    <section data-ui="lora-dataset-panel" className="space-y-4 border-b border-line bg-rail p-4 lg:overflow-y-auto lg:border-r lg:border-b-0">
      <div><h2 className="text-base font-semibold text-slate-800">데이터셋 및 캡션</h2><p className="mt-1 text-xs text-slate-500">학습 이미지와 캡션</p></div>
      {error && <p role="alert" className="break-words text-xs text-red-700">{error}</p>}
      <div className="flex gap-2"><input aria-label="데이터셋 폴더 경로" value={folder} disabled={busy} onChange={event => setFolder(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') void loadFolder(folder) }} className={field} placeholder="데이터셋 폴더 경로" /><button type="button" title="폴더 선택" aria-label="폴더 선택" disabled={busy} onClick={() => void pickFolder()} className={button}><FolderOpen size={16} /></button></div>
      <div className="flex flex-wrap gap-2"><button type="button" disabled={busy || !folder.trim()} onClick={() => void loadFolder(folder)} className={button}>이미지 폴더 불러오기</button><button type="button" disabled={busy || !dataset || !trigger.trim()} onClick={() => void autoTag()} className={button}>로컬 LLM 일괄 자동 태깅</button></div>
      <p className="text-xs text-slate-500">{dataset?.images.length ?? 0}개 이미지{dataset && ` · ${dataset.folder}`}</p>
      <div className="grid grid-cols-2 gap-3">{dataset?.images.map(image => <article data-ui="lora-dataset-item" key={image.filename} className="overflow-hidden rounded-md border border-line bg-white"><img src={imageApi.datasetImageUrl(dataset.folder, image.filename)} alt={image.filename} className="aspect-square w-full object-cover" /><textarea aria-label={`${image.filename} 캡션`} disabled={busy} value={captions[image.filename] ?? ''} onChange={event => { const next = { ...captionsRef.current, [image.filename]: event.target.value }; captionsRef.current = next; setCaptions(next) }} onBlur={() => { void saveCaption(image.filename).catch(reason => setError(reason instanceof Error ? reason.message : String(reason))) }} placeholder="캡션 입력" className="w-full p-2 text-xs outline-none" rows={2} /></article>)}</div>
    </section>
    <section data-ui="lora-config-panel" className="flex flex-col gap-4 border-b border-line bg-canvas p-4 lg:overflow-y-auto lg:border-r lg:border-b-0">
      <div><h2 className="text-base font-semibold text-slate-800">학습 설정</h2><p className="mt-1 text-xs text-slate-500">LoRA 학습 구성</p></div>
      <label className="space-y-1 text-xs font-medium text-slate-600">LoRA 이름<input className={field} value={name} onChange={event => setName(event.target.value)} placeholder="LoRA 이름" /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">트리거 워드<input className={field} value={trigger} onChange={event => setTrigger(event.target.value)} placeholder="트리거 워드" /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">베이스 모델<select className={field} value={baseModel} onChange={event => setBaseModel(event.target.value)}><option value="">모델 선택</option>{checkpoints.map(model => <option key={model.file_path} value={model.name}>{model.name}</option>)}</select></label>
      <fieldset><legend className="mb-2 text-xs font-medium text-slate-600">학습 프리셋</legend><div className="grid grid-cols-3 gap-1">{presets.map(([value, label]) => <button key={value} type="button" aria-pressed={preset === value} onClick={() => setPreset(value)} className={`${button} ${preset === value ? 'border-amber-400 bg-amber-50 text-amber-800' : ''}`}>{label}</button>)}</div></fieldset>
      <label className="flex items-center justify-between text-sm font-semibold text-slate-700">고급 설정<input data-ui="lora-advanced-toggle" type="checkbox" checked={advanced} onChange={event => setAdvanced(event.target.checked)} className="accent-amber-500" /></label>
      {advanced && <div className="grid grid-cols-2 gap-3">{([['Epochs', epochs, setEpochs], ['Learning Rate', learningRate, setLearningRate], ['Dim / Rank', dim, setDim], ['Alpha', alpha, setAlpha], ['해상도', resolution, setResolution]] as const).map(([label, value, setter]) => <label key={label} className="space-y-1 text-xs text-slate-600">{label}<input type="number" step="any" value={value} onChange={event => setter(Number(event.target.value))} className={field} /></label>)}</div>}
      <div className="mt-auto pt-4"><button data-ui="lora-train-submit-btn" type="button" disabled={busy || running || !dataset?.images.length || !name.trim() || !trigger.trim() || !baseModel} onClick={() => void startTraining()} className="w-full rounded-md bg-stark px-3 py-2.5 text-sm font-semibold text-slate-900 disabled:cursor-not-allowed disabled:opacity-50">LoRA 학습 시작</button>{running && <button type="button" onClick={() => void stopTraining()} className={`${button} mt-2 w-full`}>학습 중지</button>}</div>
    </section>
    <section data-ui="lora-monitor-panel" className="space-y-5 bg-canvas p-4 lg:overflow-y-auto">
      <h2 className="text-base font-semibold text-slate-800">학습 모니터</h2>
      <div className="rounded-md border border-line bg-white p-4"><div className="flex justify-between text-sm font-semibold text-slate-700"><span>진행률</span><span className="text-slate-500">{status.status} · {status.step} / {status.total_steps}</span></div><progress max="100" value={percent} className="mt-3 h-1.5 w-full accent-amber-500" /><div className="mt-5 border-t border-dashed border-slate-200 pt-4 text-xs text-slate-500">Loss: {status.loss ?? '-'}{status.error && <p role="alert" className="mt-2 break-words text-red-700">{status.error}</p>}</div>{status.logs.length > 0 && <pre className="mt-3 max-h-48 overflow-auto whitespace-pre-wrap break-all text-xs text-slate-500">{status.logs.join('\n')}</pre>}</div>
      <div><h3 className="mb-2 text-sm font-semibold text-slate-700">중간 샘플</h3><div className="flex h-32 items-center justify-center gap-2 rounded-md border border-dashed border-slate-300 text-xs text-slate-400"><ImageOff size={16} />샘플 없음</div></div>
      <div><h3 className="mb-2 text-sm font-semibold text-slate-700">내 LoRA <span className="font-normal text-slate-400">{trained.length}</span></h3><div className="space-y-2">{trained.length === 0 && <p className="text-xs text-slate-500">등록된 LoRA가 없습니다.</p>}{trained.map(model => <div data-ui="lora-trained-item" key={model.id ?? model.file_path} className="flex items-center gap-3 rounded-md border border-line bg-white p-3"><div className="min-w-0 flex-1"><p className="truncate text-sm font-semibold text-slate-700">{model.name}</p><p className="truncate text-xs text-slate-400">{model.trigger_word || model.file_path}</p></div><button type="button" onClick={() => onUseLora(model)} className={button}>생성 탭에서 사용</button></div>)}</div></div>
    </section>
  </div>
}