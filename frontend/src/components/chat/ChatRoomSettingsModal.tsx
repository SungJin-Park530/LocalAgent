import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { chatApi } from '../../api/chat'
import type { ChatRoom, ChatRoomOptions, ToolGroup } from '../../types'

export interface RoomSettingsDraft {
  name: string
  model: string
  persona: string | null
  custom_prompt: string | null
  selected_tools: ToolGroup[]
}

const tools: { value: ToolGroup; label: string; description: string }[] = [
  { value: 'browser', label: 'Browser', description: '브라우저에서 웹 페이지를 탐색합니다.' },
  { value: 'files', label: 'Files', description: '파일을 읽고 작업합니다.' },
  { value: 'web', label: 'Web', description: '웹에서 정보를 검색합니다.' },
]

interface Props {
  mode: 'create' | 'edit'
  room?: ChatRoom
  availableModels: string[]
  onSave: (draft: RoomSettingsDraft) => Promise<void>
  onClose: () => void
}

export function ChatRoomSettingsModal({ mode, room, availableModels, onSave, onClose }: Props) {
  const [draft, setDraft] = useState<RoomSettingsDraft>(() => ({
    name: room?.name ?? '', model: room?.model ?? '', persona: room?.persona ?? null,
    custom_prompt: room?.custom_prompt ?? null, selected_tools: [...(room?.selected_tools ?? [])],
  }))
  const [options, setOptions] = useState<ChatRoomOptions | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const dialogRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let active = true
    chatApi.getOptions().then(result => {
      if (!active) return
      setOptions(result)
      setDraft(previous => ({ ...previous, model: previous.model || result.default_model }))
    }).catch(reason => { if (active) setError(reason instanceof Error ? reason.message : String(reason)) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    closeRef.current?.focus()
    return () => previousFocus?.focus()
  }, [])

  function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && !saving) { event.preventDefault(); onClose() }
    if (event.key !== 'Tab') return
    const elements = dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled)')
    if (!elements?.length) return
    const first = elements[0]
    const last = elements[elements.length - 1]
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving || !options || !draft.model) return
    setSaving(true)
    setError(null)
    try { await onSave({ ...draft, name: draft.name.trim() || '새 채팅' }) }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); setSaving(false) }
  }

  const models = availableModels.map(name => ({ value: options?.model_profiles.find(profile => profile.name === name)?.key ?? name, label: name }))
  if (draft.model && !models.some(model => model.value === draft.model)) {
    const profile = options?.model_profiles.find(item => item.key === draft.model)
    models.unshift({ value: draft.model, label: `${profile?.name ?? draft.model} (설치 확인 안 됨)` })
  }
  const fieldClass = 'mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-cyan-600 focus:ring-2 focus:ring-cyan-100 disabled:opacity-50'

  return createPortal(<div data-ui="chat-room-settings-overlay" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-[1px]" onClick={event => { if (!saving && event.target === event.currentTarget) onClose() }}>
    <div ref={dialogRef} data-ui="chat-room-settings-modal" role="dialog" aria-modal="true" aria-labelledby="chat-room-settings-title" onKeyDown={handleKeyDown} className="flex max-h-[calc(100dvh-2rem)] w-full max-w-lg flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-xl">
      <header data-ui="chat-room-settings-header" className="flex items-start gap-4 border-b border-slate-200 px-5 py-4"><div className="min-w-0 flex-1"><h2 id="chat-room-settings-title" className="text-base font-semibold text-slate-900">{mode === 'create' ? '새 채팅' : '채팅방 설정'}</h2><p className="mt-1 break-words text-sm text-slate-500">{mode === 'create' ? '새 채팅방 설정' : `현재 채팅방: ${room?.name ?? ''}`}</p></div><button ref={closeRef} type="button" title="닫기" aria-label="닫기" disabled={saving} onClick={onClose} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-50"><X size={18} /></button></header>
      <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 space-y-4 overflow-y-auto px-5 py-4">
          {error && <p role="alert" className="break-words text-sm text-red-700">{error}</p>}
          <label className="block text-sm font-medium text-slate-700">채팅방 이름<input data-ui="room-setting-name-input" value={draft.name} onChange={event => setDraft(previous => ({ ...previous, name: event.target.value }))} placeholder="새 채팅" className={fieldClass} disabled={saving} /></label>
          <label className="block text-sm font-medium text-slate-700">사용 모델<select data-ui="room-setting-model-select" value={draft.model} onChange={event => setDraft(previous => ({ ...previous, model: event.target.value }))} className={fieldClass} disabled={saving || !options}>{!draft.model && <option value="">모델 불러오는 중</option>}{models.map(model => <option key={model.value} value={model.value}>{model.label}</option>)}</select></label>
          <label className="block text-sm font-medium text-slate-700">페르소나<select data-ui="room-setting-persona-select" value={draft.persona ?? ''} onChange={event => setDraft(previous => ({ ...previous, persona: event.target.value || null }))} className={fieldClass} disabled={saving || !options}><option value="">없음</option>{draft.persona && !options?.personas.some(persona => persona.key === draft.persona) && <option value={draft.persona}>{draft.persona}</option>}{options?.personas.map(persona => <option key={persona.key} value={persona.key}>{persona.display}</option>)}</select></label>
          <label className="block text-sm font-medium text-slate-700">커스텀 프롬프트<select data-ui="room-setting-custom-prompt-select" value={draft.custom_prompt ?? ''} onChange={event => setDraft(previous => ({ ...previous, custom_prompt: event.target.value || null }))} className={fieldClass} disabled={saving || !options}><option value="">없음</option>{draft.custom_prompt && !options?.custom_prompts.includes(draft.custom_prompt) && <option value={draft.custom_prompt}>{draft.custom_prompt}</option>}{options?.custom_prompts.map(prompt => <option key={prompt} value={prompt}>{prompt}</option>)}</select></label>
          <fieldset data-ui="room-setting-tools-list" disabled={saving}><legend className="mb-2 text-sm font-medium text-slate-700">적용 도구</legend><div className="space-y-2">{tools.map(tool => <label key={tool.value} className="flex cursor-pointer items-center gap-3 rounded-md border border-slate-200 px-3 py-2.5 hover:bg-slate-50"><span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-slate-700">{tool.label}</span><span className="block text-xs text-slate-500">{tool.description}</span></span><input type="checkbox" checked={draft.selected_tools.includes(tool.value)} onChange={event => setDraft(previous => ({ ...previous, selected_tools: event.target.checked ? [...previous.selected_tools, tool.value] : previous.selected_tools.filter(item => item !== tool.value) }))} className="h-4 w-4 shrink-0 accent-cyan-700" /></label>)}</div></fieldset>
        </div>
        <footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3"><button type="button" disabled={saving} onClick={onClose} className="rounded-md border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">취소</button><button data-ui="room-setting-confirm-btn" type="submit" disabled={saving || !options || !draft.model} className="rounded-md bg-stark px-4 py-2 text-sm font-semibold text-slate-900 hover:bg-amber-500 disabled:opacity-50">{saving ? '저장 중...' : mode === 'create' ? '생성하기' : '저장하기'}</button></footer>
      </form>
    </div>
  </div>, document.body)
}