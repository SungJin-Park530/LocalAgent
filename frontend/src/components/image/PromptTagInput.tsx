import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { extractTagToken, existingTags, suggestTags } from './promptTags'

const badgeClass: Record<string, string> = {
  LoRA: 'bg-sky-100 text-sky-700',
  '인원/구도': 'bg-violet-100 text-violet-700',
  '머리/눈': 'bg-pink-100 text-pink-700',
  '표정/포즈': 'bg-amber-100 text-amber-800',
  '의상/소품': 'bg-emerald-100 text-emerald-700',
  '배경/조명': 'bg-cyan-100 text-cyan-700',
  '화질/스타일': 'bg-slate-200 text-slate-700',
}

const textareaClass = 'relative block w-full resize-y rounded-md border border-slate-300 bg-transparent px-2.5 py-2 text-sm text-slate-800 outline-none focus:border-cyan-600 focus:ring-2 focus:ring-cyan-100'

export function PromptTagInput({ id, dataUi, value, onChange, rows, triggers }: { id: string; dataUi: string; value: string; onChange: (value: string) => void; rows: number; triggers: readonly string[] }) {
  const areaRef = useRef<HTMLTextAreaElement>(null)
  const mirrorRef = useRef<HTMLDivElement>(null)
  const pendingCaret = useRef<number | null>(null)
  const listId = useId()
  const [caret, setCaret] = useState(value.length)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [navigated, setNavigated] = useState(false)

  const position = Math.min(caret, value.length)
  const { start, query } = useMemo(() => extractTagToken(value, position), [value, position])
  const suggestions = useMemo(() => open ? suggestTags(query, triggers, existingTags(value)) : [], [open, query, triggers, value])
  const current = suggestions[Math.min(active, suggestions.length - 1)]
  const after = value.slice(position)
  const ghost = current && /^[ \t]*(\n|$)/.test(after) && current.name.toLowerCase().startsWith(query.toLowerCase().replace(/_/g, ' ')) ? current.name.slice(query.length) : ''

  useLayoutEffect(() => {
    if (pendingCaret.current === null || !areaRef.current) return
    const next = pendingCaret.current
    pendingCaret.current = null
    areaRef.current.setSelectionRange(next, next)
    setCaret(next)
  }, [value])

  function accept(tag: string) {
    const separator = /^\s*,/.test(after) ? '' : ', '
    const head = value.slice(0, start) + tag + separator
    pendingCaret.current = head.length
    onChange(head + (separator ? after.replace(/^ +/, '') : after))
    setOpen(false)
    setActive(0)
    setNavigated(false)
    areaRef.current?.focus()
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight' || event.key === 'Home' || event.key === 'End') setOpen(false)
    if (!suggestions.length || !current) return
    if (event.key === 'Tab' && !event.shiftKey && !event.ctrlKey && !event.altKey) { event.preventDefault(); accept(current.name) }
    else if (event.key === 'Enter' && navigated) { event.preventDefault(); accept(current.name) }
    else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((Math.min(active, suggestions.length - 1) + (event.key === 'ArrowDown' ? 1 : suggestions.length - 1)) % suggestions.length)
      setNavigated(true)
    } else if (event.key === 'Escape') { event.preventDefault(); setOpen(false) }
  }

  return <div data-ui="prompt-tag-input" className="relative rounded-md bg-white">
    <div ref={mirrorRef} aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden whitespace-pre-wrap break-words rounded-md border border-transparent px-2.5 py-2 text-sm">
      <span className="text-transparent">{value.slice(0, position)}</span>{ghost && <span data-ui="prompt-tag-ghost" className="text-slate-400">{ghost}</span>}<span className="text-transparent">{after}</span>
    </div>
    <textarea
      ref={areaRef} id={id} data-ui={dataUi} value={value} rows={rows} className={textareaClass}
      aria-autocomplete="list" aria-controls={suggestions.length ? listId : undefined}
      onChange={event => { setCaret(event.target.selectionStart); setOpen(true); setActive(0); setNavigated(false); onChange(event.target.value) }}
      onSelect={event => setCaret(event.currentTarget.selectionStart)}
      onScroll={event => { if (mirrorRef.current) mirrorRef.current.scrollTop = event.currentTarget.scrollTop }}
      onClick={() => setOpen(false)}
      onBlur={() => setOpen(false)}
      onKeyDown={onKeyDown}
    />
    {suggestions.length > 0 && <ul id={listId} data-ui="prompt-tag-autocomplete" role="listbox" className="absolute left-0 right-0 top-full z-30 mt-1 max-h-60 overflow-y-auto rounded-md border border-slate-200 bg-white py-1 text-xs shadow-lg">
      {suggestions.map((suggestion, index) => <li key={suggestion.name} data-ui="prompt-tag-option" role="option" aria-selected={suggestion === current} onMouseDown={event => { event.preventDefault(); accept(suggestion.name) }} onMouseEnter={() => setActive(index)} className={`flex cursor-pointer items-center justify-between gap-2 px-2 py-1 ${suggestion === current ? 'bg-amber-50' : ''}`}>
        <span className="min-w-0 truncate font-medium text-slate-800">{suggestion.name}</span>
        <span data-ui="prompt-tag-badge" className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${badgeClass[suggestion.label]}`}>{suggestion.label}</span>
      </li>)}
    </ul>}
  </div>
}
