import type { FormEvent, KeyboardEvent } from 'react'
import { Send, Square } from 'lucide-react'

export function ChatComposer({ value, onChange, onSubmit, onKeyDown, inputDisabled = false, sendDisabled = false, running = false, cancelling = false, onCancel, inputLabel = '메시지 입력', sendDataUi }: {
  value: string
  onChange: (value: string) => void
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
  onKeyDown?: (event: KeyboardEvent<HTMLTextAreaElement>) => void
  inputDisabled?: boolean
  sendDisabled?: boolean
  running?: boolean
  cancelling?: boolean
  onCancel?: () => void
  inputLabel?: string
  sendDataUi?: string
}) {
  return <form onSubmit={onSubmit} className="flex items-end gap-2 rounded-lg border border-slate-300 bg-white p-2 focus-within:border-cyan-600 focus-within:ring-2 focus-within:ring-cyan-100">
    <textarea value={value} onChange={event => onChange(event.target.value)} onKeyDown={onKeyDown} disabled={inputDisabled} rows={2} placeholder="메시지 입력" aria-label={inputLabel} className="max-h-48 min-h-12 min-w-0 flex-1 resize-y bg-transparent px-2 py-1.5 text-sm outline-none disabled:opacity-50" />
    {running ? <button type="button" onClick={onCancel} disabled={cancelling} title="생성 중단" aria-label="생성 중단" className="flex h-10 w-10 shrink-0 items-center justify-center rounded bg-stop text-white hover:bg-red-700 disabled:opacity-40"><Square size={16} fill="currentColor" /></button> : <button data-ui={sendDataUi} type="submit" disabled={sendDisabled} title="메시지 전송" aria-label="메시지 전송" className="flex h-10 w-10 shrink-0 items-center justify-center rounded bg-stark text-slate-900 hover:bg-amber-500 disabled:opacity-40"><Send size={17} /></button>}
  </form>
}