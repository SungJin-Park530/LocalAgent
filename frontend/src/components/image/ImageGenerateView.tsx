import { useEffect, useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import { ChevronLeft, ChevronRight, Dice5, Download, Image as ImageIcon, RefreshCw, Trash2, X } from 'lucide-react'
import { imageApi, loraModelName } from '../../api/image'
import type { ImageGenerateInput, ImageGeneration, ImageModel, ImageModels, ImageSettings } from '../../api/image'
import type { StreamEvent } from '../../api/sse'

const field = 'w-full rounded-md border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-800 outline-none focus:border-cyan-600 focus:ring-2 focus:ring-cyan-100'
const button = 'inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50'
const ratios = ['1:1', '16:9', '9:16'] as const
const qualities = [['draft', '빠른 초안'], ['balanced', '표준 균형'], ['high', '고품질 디테일']] as const
const defaultPositivePrefix = 'masterpiece, best quality, amazing quality, very aesthetic, absurdres'
const defaultNegativePrompt = 'lowres, (bad), text, error, fewer, extra, missing, worst quality, jpeg artifacts, low quality, watermark, unfinished, displeasing, oldest, early, chromatic aberration, signature, extra digits, artistic error, username, scan, [abstract]'
type LoraSelection = Record<string, { enabled: boolean; weight: number }>

function fileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => typeof reader.result === 'string' ? resolve(reader.result) : reject(new Error('이미지를 읽을 수 없습니다'))
    reader.onerror = () => reject(new Error('이미지를 읽을 수 없습니다'))
    reader.readAsDataURL(file)
  })
}

export function ImageGenerateView({ settings, connected, models, history, setHistory, selectedLora }: { settings: ImageSettings; connected: boolean; models: ImageModels; history: ImageGeneration[]; setHistory: Dispatch<SetStateAction<ImageGeneration[]>>; selectedLora: { model: ImageModel; sequence: number } | null }) {
  const [selected, setSelected] = useState<ImageGeneration | null>(null)
  const [selectedUrl, setSelectedUrl] = useState('')
  const [historyOpen, setHistoryOpen] = useState(true)
  const [error, setError] = useState('')
  const [assistWarning, setAssistWarning] = useState('')
  const [assistantText, setAssistantText] = useState('')
  const [assisting, setAssisting] = useState(false)
  const [family, setFamily] = useState<'sdxl' | 'flux'>('sdxl')
  const [mode, setMode] = useState<'txt2img' | 'img2img'>('txt2img')
  const [prompt, setPrompt] = useState(defaultPositivePrefix)
  const [negative, setNegative] = useState(defaultNegativePrompt)
  const [baseModel, setBaseModel] = useState('')
  const [loras, setLoras] = useState<LoraSelection>({})
  const [paramMode, setParamMode] = useState(settings.ui_mode)
  const [ratio, setRatio] = useState<(typeof ratios)[number]>('1:1')
  const [quality, setQuality] = useState(settings.default_gen_preset === 'fast' ? 'draft' : settings.default_gen_preset)
  const [steps, setSteps] = useState(20)
  const [cfg, setCfg] = useState(7)
  const [seed, setSeed] = useState(-1)
  const [batch, setBatch] = useState(1)
  const [strength, setStrength] = useState(0.7)
  const [referenceFile, setReferenceFile] = useState<File | null>(null)
  const [referenceId, setReferenceId] = useState<number | null>(null)
  const [referenceUrl, setReferenceUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState({ step: 0, max: 0, percent: 0, completed: 0 })

  useEffect(() => { setParamMode(settings.ui_mode) }, [settings.ui_mode])
  useEffect(() => {
    if (!selectedLora) return
    const model = selectedLora.model
    setLoras(previous => ({ ...previous, [model.file_path]: { enabled: true, weight: previous[model.file_path]?.weight ?? 1 } }))
    if (model.trigger_word.trim()) setPrompt(previous => previous.trim() ? `${previous.trim()}, ${model.trigger_word.trim()}` : model.trigger_word.trim())
  }, [selectedLora])
  useEffect(() => {
    if (!referenceFile) return
    const url = URL.createObjectURL(referenceFile)
    setReferenceUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [referenceFile])

  async function assist() {
    setAssisting(true); setError(''); setAssistWarning('')
    try {
      const triggers = models.loras.filter(model => loras[model.file_path]?.enabled && model.trigger_word).map(model => model.trigger_word)
      const result = await imageApi.promptAssist(assistantText, family, triggers)
      setPrompt(result.positive_prompt); setNegative(result.negative_prompt)
      setAssistWarning(result.warning ?? '')
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setAssisting(false) }
  }

  function restore(entry: ImageGeneration) {
    setSelected(entry); setSelectedUrl(imageApi.imageUrl(entry.id)); setMode(entry.mode); setPrompt(entry.prompt); setNegative(entry.negative_prompt)
    setBaseModel(entry.base_model); setSteps(entry.steps); setCfg(entry.cfg); setSeed(entry.seed)
    setRatio(entry.width === entry.height ? '1:1' : entry.width > entry.height ? '16:9' : '9:16')
    try {
      const saved: unknown = JSON.parse(entry.loras_json)
      const next: LoraSelection = {}
      if (Array.isArray(saved)) saved.forEach((item: unknown) => {
        if (typeof item !== 'object' || item === null) return
        const value = item as { file_path?: string; name?: string; weight?: number }
        const model = models.loras.find(candidate => {
          if (candidate.file_path === value.file_path || candidate.name === value.name) return true
          try { return loraModelName(candidate, settings.comfyui_root_path).replace(/\\/g, '/').toLowerCase() === value.name?.replace(/\\/g, '/').toLowerCase() } catch { return false }
        })
        if (model) next[model.file_path] = { enabled: true, weight: typeof value.weight === 'number' ? value.weight : 1 }
      })
      setLoras(next)
    } catch { setLoras({}) }
  }

  function handleStream(event: StreamEvent) {
    if (event.type === 'progress') setProgress(previous => ({ ...previous, step: Number(event.payload.step) || 0, max: Number(event.payload.max_steps) || 0, percent: Number(event.payload.percent) || 0 }))
    if (event.type === 'complete') {
      const entry = event.payload.generation as ImageGeneration
      setHistory(previous => [entry, ...previous.filter(item => item.id !== entry.id)])
      setSelected(entry); setSelectedUrl(event.payload.image_url as string)
      setProgress(previous => ({ ...previous, completed: previous.completed + 1 }))
    }
  }

  async function runGeneration(upscale = false) {
    setBusy(true); setError(''); setProgress({ step: 0, max: 0, percent: 0, completed: 0 })
    try {
      if (upscale) {
        if (!selected) throw new Error('이미지를 선택하세요')
        await imageApi.upscale(selected.id, handleStream)
      } else {
        const input: ImageGenerateInput = {
          mode, prompt, negative_prompt: negative, base_model: baseModel,
          loras: models.loras.filter(model => loras[model.file_path]?.enabled).map(model => ({ name: loraModelName(model, settings.comfyui_root_path), weight: loras[model.file_path].weight })),
          ratio, preset: quality === 'draft' || quality === 'fast' ? 'fast' : quality === 'high' ? 'high' : 'balanced', seed, batch, denoise: strength,
          ...(paramMode === 'advanced' ? { steps, cfg } : {}),
        }
        if (mode === 'img2img') {
          if (referenceFile) input.reference_image_base64 = await fileAsBase64(referenceFile)
          else if (referenceId !== null) input.reference_generation_id = referenceId
          else throw new Error('참조 이미지를 선택하세요')
        }
        await imageApi.generate(input, handleStream)
      }
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy(false) }
  }

  function closeSelected() {
    setSelected(null)
    setSelectedUrl('')
    setPrompt(defaultPositivePrefix)
    setNegative(defaultNegativePrompt)
  }

  async function removeSelected() {
    if (!selected || !window.confirm('이 생성 기록을 삭제하시겠습니까? 원본 파일은 유지됩니다.')) return
    try { await imageApi.deleteHistory(selected.id); setHistory(previous => previous.filter(entry => entry.id !== selected.id)); if (referenceId === selected.id) { setReferenceId(null); setReferenceUrl('') }; setSelected(null); setSelectedUrl('') }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
  }

  return <div data-ui="image-generate-view" className={`grid h-full min-h-0 overflow-y-auto lg:overflow-hidden ${historyOpen ? 'lg:grid-cols-[minmax(245px,290px)_minmax(320px,1fr)_200px]' : 'lg:grid-cols-[minmax(245px,290px)_minmax(320px,1fr)_48px]'}`}>
    <aside data-ui="image-controls-panel" className="flex flex-col gap-4 border-b border-line bg-rail p-4 lg:overflow-y-auto lg:border-r lg:border-b-0">
      {error && <p role="alert" className="break-words text-xs text-red-700">{error}</p>}
      {assistWarning && <p role="status" className="break-words text-xs text-amber-800">{assistWarning}</p>}
      <section data-ui="image-prompt-assistant" className="space-y-2 rounded-md border border-line bg-white p-3"><h2 className="text-sm font-semibold text-slate-800">프롬프트 어시스턴트</h2><textarea value={assistantText} onChange={event => setAssistantText(event.target.value)} placeholder="만들고 싶은 이미지를 설명하세요" aria-label="이미지 설명" rows={3} className={field} /><div className="flex gap-2"><select aria-label="모델 계열" value={family} onChange={event => setFamily(event.target.value as 'sdxl' | 'flux')} className={`${field} min-w-0 flex-1`}><option value="sdxl">SDXL</option><option value="flux">Flux</option></select><button type="button" disabled={assisting || !assistantText.trim()} onClick={() => void assist()} className={button}>{assisting ? '변환 중...' : '태그로 변환'}</button></div></section>
      <div data-ui="image-generation-mode" className="grid grid-cols-2 rounded-md bg-slate-200 p-1">{([['txt2img', '텍스트로 생성'], ['img2img', '이미지로 변형']] as const).map(([value, label]) => <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)} className={`rounded px-1 py-2 text-xs font-semibold ${mode === value ? 'bg-white text-slate-800 shadow-sm' : 'text-slate-500'}`}>{label}</button>)}</div>
      {mode === 'img2img' && <section data-ui="image-reference-panel" className="space-y-2"><label className="block text-xs font-semibold text-slate-700">참조 이미지<input type="file" accept="image/png,image/jpeg,image/webp" className="mt-2 block w-full text-xs" onChange={event => { setReferenceFile(event.target.files?.[0] ?? null); setReferenceId(null); setReferenceUrl('') }} /></label>{referenceUrl && <img src={referenceUrl} alt="참조 이미지" className="h-24 max-w-full rounded object-contain" />}<label className="block text-xs text-slate-600">변화 강도 {strength.toFixed(2)}<input type="range" min="0" max="1" step="0.01" value={strength} onChange={event => setStrength(Number(event.target.value))} className="mt-1 w-full accent-amber-500" /></label></section>}
      <label className="space-y-1 text-xs font-semibold text-slate-600">긍정 프롬프트<textarea value={prompt} onChange={event => setPrompt(event.target.value)} rows={3} className={field} /></label><div className="space-y-1"><div className="flex items-center justify-between gap-2"><label htmlFor="image-negative-prompt" className="text-xs font-semibold text-slate-600">부정 프롬프트 (Negative Prompt)</label><button data-ui="image-fill-default-negative-btn" type="button" onClick={() => setNegative(defaultNegativePrompt)} className="shrink-0 rounded border border-slate-300 bg-white px-2 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50">기본값 넣기</button></div><textarea id="image-negative-prompt" value={negative} onChange={event => setNegative(event.target.value)} rows={2} className={field} /></div>
      <section data-ui="image-model-mixer" className="space-y-2"><h2 className="text-sm font-semibold text-slate-800">베이스 모델 &amp; LoRA</h2><select aria-label="베이스 모델" value={baseModel} onChange={event => setBaseModel(event.target.value)} className={field}><option value="">체크포인트 선택</option>{baseModel && !models.checkpoints.some(model => model.name === baseModel) && <option value={baseModel}>{baseModel}</option>}{models.checkpoints.map(model => <option key={model.file_path} value={model.name}>{model.name}</option>)}</select>{models.loras.length === 0 && <p className="text-xs text-slate-500">사용 가능한 LoRA가 없습니다.</p>}{models.loras.map(model => <div data-ui="image-lora-item" key={model.file_path} className="rounded-md border border-line bg-white p-2"><label className="flex items-center gap-2 text-xs font-semibold text-slate-700"><input type="checkbox" checked={loras[model.file_path]?.enabled ?? false} onChange={event => setLoras(previous => ({ ...previous, [model.file_path]: { enabled: event.target.checked, weight: previous[model.file_path]?.weight ?? 1 } }))} className="accent-amber-500" /><span className="min-w-0 flex-1 break-all">{model.name}</span>{model.trigger_word && <span className="rounded bg-sky-50 px-1 text-sky-700">{model.trigger_word}</span>}</label><div className="mt-2 flex items-center gap-2"><input aria-label={`${model.name} 가중치`} type="range" min="0" max="1.5" step="0.05" value={loras[model.file_path]?.weight ?? 1} onChange={event => setLoras(previous => ({ ...previous, [model.file_path]: { enabled: previous[model.file_path]?.enabled ?? false, weight: Number(event.target.value) } }))} className="w-full accent-amber-500" /><span className="text-xs text-slate-500">{(loras[model.file_path]?.weight ?? 1).toFixed(2)}</span></div></div>)}</section>
      <section data-ui="image-parameters" className="space-y-3"><div className="flex items-center justify-between"><h2 className="text-sm font-semibold text-slate-800">생성 설정</h2><div data-ui="image-param-mode-toggle" className="flex rounded bg-slate-200 p-0.5">{([['easy', '간편'], ['advanced', '고급']] as const).map(([value, label]) => <button type="button" key={value} aria-pressed={paramMode === value} onClick={() => setParamMode(value)} className={`rounded px-2 py-1 text-xs ${paramMode === value ? 'bg-white font-semibold text-slate-800' : 'text-slate-500'}`}>{label}</button>)}</div></div><div className="grid grid-cols-3 gap-1">{ratios.map(value => <button type="button" key={value} aria-pressed={ratio === value} onClick={() => setRatio(value)} className={`${button} ${ratio === value ? 'border-amber-400 bg-amber-50' : ''}`}>{value}</button>)}</div>{paramMode === 'easy' ? <div className="grid grid-cols-3 gap-1">{qualities.map(([value, label]) => <button type="button" key={value} aria-pressed={quality === value} onClick={() => setQuality(value)} className={`${button} ${quality === value ? 'border-amber-400 bg-amber-50' : ''}`}>{label}</button>)}</div> : <div className="grid grid-cols-2 gap-2"><label className="text-xs text-slate-600">Steps<input type="number" min="1" max="150" value={steps} onChange={event => setSteps(Number(event.target.value))} className={field} /></label><label className="text-xs text-slate-600">CFG Scale<input type="number" min="0" max="30" step="0.1" value={cfg} onChange={event => setCfg(Number(event.target.value))} className={field} /></label></div>}<div className="grid grid-cols-2 gap-2"><label className="text-xs text-slate-600">Seed<span className="flex gap-1"><input type="number" min="-1" value={seed} onChange={event => setSeed(Number(event.target.value))} className={field} /><button type="button" title="랜덤 시드" aria-label="랜덤 시드" onClick={() => setSeed(-1)} className={button}><Dice5 size={15} /></button></span></label><label className="text-xs text-slate-600">생성 매수<input type="number" min="1" max="8" value={batch} onChange={event => setBatch(Number(event.target.value))} className={field} /></label></div></section>
      <div className="sticky bottom-0 mt-auto bg-rail pt-2"><button data-ui="image-generate-submit-btn" type="button" disabled={busy || !connected || !prompt.trim() || !baseModel} onClick={() => void runGeneration()} className="w-full rounded-md bg-stark px-3 py-2.5 text-sm font-semibold text-slate-900 disabled:cursor-not-allowed disabled:opacity-50">이미지 생성</button></div>
    </aside>
    <section data-ui="image-main-canvas" className="flex min-h-[420px] min-w-0 flex-col gap-3 p-4 lg:overflow-y-auto"><div className="flex items-start justify-between gap-3"><div><h2 className="text-base font-semibold text-slate-800">이미지 생성</h2><p className="mt-1 text-xs text-slate-500">{selected ? `생성 기록 #${selected.id}` : '선택된 이미지 없음'}</p></div><button data-ui="image-canvas-close-btn" type="button" title="선택 이미지 닫기" aria-label="선택 이미지 닫기" disabled={!selected || busy || assisting} onClick={closeSelected} className="rounded p-1.5 text-slate-500 hover:bg-slate-200 disabled:cursor-not-allowed disabled:opacity-40"><X size={18} /></button></div><div className="relative flex min-h-[300px] flex-1 items-center justify-center overflow-hidden rounded-md border border-line bg-rail">{selected ? <img src={selectedUrl || imageApi.imageUrl(selected.id)} alt={`생성 이미지 ${selected.id}`} className="max-h-full max-w-full object-contain" /> : <div className="mx-4 max-w-sm rounded-md border border-line bg-white p-5 text-center"><ImageIcon size={28} className="mx-auto text-slate-400" /><p className="mt-3 text-sm font-semibold text-slate-700">{connected ? '생성된 이미지가 없습니다' : 'ComfyUI에 연결되지 않았습니다'}</p></div>}{busy && <div data-ui="image-generation-progress" role="status" className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-white/85 text-sm font-semibold text-slate-700"><span>이미지 처리 중 {progress.completed > 0 && `· ${progress.completed}개 완료`}</span><span>{progress.max > 0 ? `${progress.step} / ${progress.max} · ${Math.round(progress.percent)}%` : '요청 처리 중...'}</span><progress max="100" value={Math.max(0, Math.min(100, progress.percent))} className="w-48 accent-amber-500" /></div>}</div><div data-ui="image-canvas-actions" className="flex flex-wrap justify-center gap-2">{selected ? <a href={imageApi.imageUrl(selected.id)} download className={button}><Download size={14} />다운로드</a> : <button type="button" disabled className={button}><Download size={14} />다운로드</button>}<button type="button" disabled={!selected || busy} onClick={() => { if (selected) { setReferenceFile(null); setReferenceId(selected.id); setReferenceUrl(imageApi.imageUrl(selected.id)); setMode('img2img') } }} className={button}><ImageIcon size={14} />img2img로 보내기</button><button type="button" disabled={!selected || busy || !connected} onClick={() => void runGeneration(true)} className={button}>2배 업스케일</button><button type="button" disabled={!selected} onClick={() => { if (selected) restore(selected) }} className={button}><RefreshCw size={14} />설정 불러오기</button><button type="button" disabled={!selected || busy} onClick={() => void removeSelected()} className={`${button} text-red-700`}><Trash2 size={14} />삭제</button></div>{selected && <p className="text-center text-xs text-slate-500">{selected.base_model} · {selected.width} × {selected.height} · {selected.steps} steps · CFG {selected.cfg} · Seed {selected.seed}</p>}</section>
    <aside data-ui="image-history-panel" className="border-t border-line bg-rail p-3 lg:overflow-y-auto lg:border-t-0 lg:border-l"><div className="flex items-center justify-between gap-1"><h2 className={`text-sm font-semibold text-slate-800 ${historyOpen ? '' : 'sr-only'}`}>히스토리 <span className="font-normal text-slate-400">{history.length}</span></h2><button type="button" title={historyOpen ? '히스토리 접기' : '히스토리 펼치기'} aria-label={historyOpen ? '히스토리 접기' : '히스토리 펼치기'} aria-expanded={historyOpen} onClick={() => setHistoryOpen(previous => !previous)} className="rounded p-1 text-slate-500 hover:bg-white">{historyOpen ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}</button></div>{historyOpen && <div className="mt-3 grid grid-cols-2 gap-2">{history.length === 0 && <p className="col-span-2 text-xs text-slate-500">생성 기록이 없습니다.</p>}{history.map(entry => <button data-ui="image-history-item" type="button" key={entry.id} onClick={() => restore(entry)} aria-label={`생성 기록 ${entry.id}`} aria-pressed={selected?.id === entry.id} className={`min-w-0 overflow-hidden rounded-md border text-left ${selected?.id === entry.id ? 'border-amber-500' : 'border-line'}`}><img src={imageApi.imageUrl(entry.id)} alt="" className="aspect-square w-full object-cover" /><span className="block truncate bg-white p-1 text-xs text-slate-500">#{entry.id} · {entry.created_at}</span></button>)}</div>}</aside>
  </div>
}