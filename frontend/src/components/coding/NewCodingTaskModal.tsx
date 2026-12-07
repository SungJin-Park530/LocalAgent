import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'

export function NewCodingTaskModal({ onConfirm, onClose }: { onConfirm: (title: string) => void; onClose: () => void }) {
  const [title, setTitle] = useState('')
  const dialogRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    inputRef.current?.focus()
    return () => previousFocus?.focus()
  }, [])

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') { event.preventDefault(); onClose(); return }
    if (event.key !== 'Tab') return
    const elements = dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)')
    if (!elements?.length) return
    const first = elements[0]
    const last = elements[elements.length - 1]
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    onConfirm(title.trim())
  }

  return createPortal(<div data-ui="coding-new-task-overlay" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-[1px]" onClick={event => { if (event.target === event.currentTarget) onClose() }}>
    <div ref={dialogRef} data-ui="coding-new-task-modal" role="dialog" aria-modal="true" aria-labelledby="coding-new-task-title" onKeyDown={handleKeyDown} className="w-full max-w-md rounded-md border border-slate-200 bg-white shadow-xl">
      <header data-ui="coding-new-task-header" className="flex items-center justify-between border-b border-slate-200 px-5 py-4"><h2 id="coding-new-task-title" className="text-base font-semibold text-slate-900">새 작업</h2><button type="button" title="닫기" aria-label="닫기" onClick={onClose} className="rounded p-1.5 text-slate-500 hover:bg-slate-100"><X size={18} /></button></header>
      <form onSubmit={submit}><div className="px-5 py-4"><label htmlFor="coding-task-name" className="text-sm font-medium text-slate-700">작업 이름</label><input ref={inputRef} id="coding-task-name" data-ui="coding-task-name-input" value={title} onChange={event => setTitle(event.target.value)} placeholder="새 작업" className="mt-1.5 w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-cyan-600 focus:ring-2 focus:ring-cyan-100" /></div><footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3"><button type="button" onClick={onClose} className="rounded-md border border-slate-300 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50">취소</button><button data-ui="coding-new-task-confirm-btn" type="submit" className="rounded-md bg-stark px-4 py-2 text-sm font-semibold text-slate-900 hover:bg-amber-500">확인</button></footer></form>
    </div>
  </div>, document.body)
}