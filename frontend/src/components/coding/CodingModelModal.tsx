import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import type { CodingModelConfig, CodingWorkspace } from '../../types'

export function CodingModelModal({ workspace, models, onSave, onClose }: {
  workspace: CodingWorkspace
  models: { value: string; label: string }[]
  onSave: (config: CodingModelConfig) => Promise<void>
  onClose: () => void
}) {
  const [draft, setDraft] = useState<CodingModelConfig>(() => ({ ...workspace.coding_model_config }))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  const selectRef = useRef<HTMLSelectElement>(null)
  const options = [...models]
  for (const value of [workspace.coding_model_config.plan_model, workspace.coding_model_config.act_model, draft.plan_model, draft.act_model]) {
    if (value && !options.some(option => option.value === value)) options.push({ value, label: value })
  }

  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    selectRef.current?.focus()
    return () => previousFocus?.focus()
  }, [])

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') { event.preventDefault(); if (!saving) onClose(); return }
    if (event.key !== 'Tab') return
    const elements = dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), select:not(:disabled)')
    if (!elements?.length) return
    const first = elements[0]
    const last = elements[elements.length - 1]
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving || !draft.plan_model || !draft.act_model) return
    setSaving(true)
    setError(null)
    try { await onSave(draft); onClose() }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setSaving(false) }
  }

  return createPortal(<div data-ui="coding-model-overlay" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-[1px]" onClick={event => { if (!saving && event.target === event.currentTarget) onClose() }}>
    <div ref={dialogRef} data-ui="coding-model-modal" role="dialog" aria-modal="true" aria-labelledby="coding-model-title" onKeyDown={handleKeyDown} className="w-full max-w-md rounded-md border border-slate-200 bg-white shadow-xl">
      <header className="flex items-center justify-between border-b border-slate-200 px-5 py-4"><h2 id="coding-model-title" className="text-base font-semibold text-slate-900">모델 설정</h2><button type="button" title="닫기" aria-label="닫기" disabled={saving} onClick={onClose} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-40"><X size={18} /></button></header>
      <form onSubmit={submit}>
        <div className="space-y-4 px-5 py-4">
          <div className="text-sm text-slate-700"><span className="font-semibold">{workspace.name}</span><p className="mt-1 text-xs text-slate-500">모델 설정은 프로젝트의 .key.tomato에 저장됩니다.</p></div>
          <div><label htmlFor="coding-plan-model" className="text-sm font-medium text-slate-700">Plan 모델</label><select ref={selectRef} id="coding-plan-model" data-ui="coding-plan-model-select" value={draft.plan_model} disabled={saving} onChange={event => setDraft(previous => ({ ...previous, plan_model: event.target.value }))} className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700"><option value="" disabled>모델 선택</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></div>
          <div><label htmlFor="coding-act-model" className="text-sm font-medium text-slate-700">Act 모델</label><select id="coding-act-model" data-ui="coding-act-model-select" value={draft.act_model} disabled={saving} onChange={event => setDraft(previous => ({ ...previous, act_model: event.target.value }))} className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700"><option value="" disabled>모델 선택</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></div>
          {error && <p role="alert" className="break-words text-sm text-red-700">{error}</p>}
        </div>
        <footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3"><button type="button" disabled={saving} onClick={onClose} className="rounded-md border border-slate-300 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-40">취소</button><button data-ui="coding-model-save-btn" type="submit" disabled={saving || !draft.plan_model || !draft.act_model} className="rounded-md bg-stark px-4 py-2 text-sm font-semibold text-slate-900 hover:bg-amber-500 disabled:opacity-40">{saving ? '저장 중' : '저장'}</button></footer>
      </form>
    </div>
  </div>, document.body)
}