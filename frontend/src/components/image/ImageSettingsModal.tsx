import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import type { ImageSettings } from '../../api/image'

const fieldClass = 'mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-cyan-600 focus:ring-2 focus:ring-cyan-100'

export function ImageSettingsModal({ settings, onSave, onClose }: { settings: ImageSettings; onSave: (settings: ImageSettings) => Promise<void>; onClose: () => void }) {
  const [draft, setDraft] = useState({ ...settings })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const dialogRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    closeRef.current?.focus()
    return () => previous?.focus()
  }, [])

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && !saving) { event.preventDefault(); onClose() }
    if (event.key !== 'Tab') return
    const elements = dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled)')
    if (!elements?.length) return
    if (event.shiftKey && document.activeElement === elements[0]) { event.preventDefault(); elements[elements.length - 1].focus() }
    else if (!event.shiftKey && document.activeElement === elements[elements.length - 1]) { event.preventDefault(); elements[0].focus() }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try { await onSave(draft) } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); setSaving(false) }
  }

  return createPortal(<div data-ui="image-settings-overlay" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-[1px]" onClick={event => { if (!saving && event.target === event.currentTarget) onClose() }}>
    <div ref={dialogRef} data-ui="image-settings-modal" role="dialog" aria-modal="true" aria-labelledby="image-settings-title" onKeyDown={onKeyDown} className="flex max-h-[calc(100dvh-2rem)] w-full max-w-lg flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-xl">
      <header className="flex items-center justify-between border-b border-slate-200 px-5 py-4"><h2 id="image-settings-title" className="text-base font-semibold text-slate-900">이미지 설정</h2><button ref={closeRef} type="button" title="닫기" aria-label="닫기" disabled={saving} onClick={onClose} className="rounded p-1.5 text-slate-500 hover:bg-slate-100"><X size={18} /></button></header>
      <form onSubmit={submit} className="flex min-h-0 flex-col">
        <div className="space-y-4 overflow-y-auto px-5 py-4">
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {([['comfyui_url', 'ComfyUI 서버 URL'], ['comfyui_root_path', 'ComfyUI 설치 경로'], ['train_python_path', 'LoRA 학습기 Python 경로'], ['prompt_llm_model', '프롬프트 변환 모델 (경량 텍스트)'], ['tagger_model', '데이터셋 자동 태깅 모델 (비전)']] as const).map(([key, label]) => <label key={key} className="block text-sm font-medium text-slate-700">{label}<input data-ui={`image-setting-${key.replaceAll('_', '-')}`} className={fieldClass} value={draft[key]} required={key === 'comfyui_url'} placeholder={key === 'prompt_llm_model' ? '예: qwen2.5:1.5b' : key === 'tagger_model' ? '예: qwen2.5vl:3b, gemma3:4b' : undefined} onChange={event => setDraft(previous => ({ ...previous, [key]: event.target.value }))} /></label>)}
          <label className="block text-sm font-medium text-slate-700">기본 UI 모드<select data-ui="image-setting-ui-mode" className={fieldClass} value={draft.ui_mode} onChange={event => setDraft(previous => ({ ...previous, ui_mode: event.target.value as ImageSettings['ui_mode'] }))}><option value="easy">간편</option><option value="advanced">고급</option></select></label>
        </div>
        <footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3"><button type="button" disabled={saving} onClick={onClose} className="rounded-md border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700">취소</button><button data-ui="image-settings-save-btn" type="submit" disabled={saving} className="rounded-md bg-stark px-4 py-2 text-sm font-semibold text-slate-900 disabled:opacity-50">{saving ? '저장 중...' : '저장'}</button></footer>
      </form>
    </div>
  </div>, document.body)
}