import { useEffect, useRef, useState } from 'react'
import { Check, Copy, MoreVertical, RotateCw, ThumbsDown, ThumbsUp, Trash2 } from 'lucide-react'
import type { MessageFeedback } from '../../types'

interface MessageActionBarProps {
  messageId: string
  role: 'user' | 'assistant'
  content: string
  feedback: MessageFeedback
  onFeedbackChange?: (next: MessageFeedback) => void
  onRegenerate?: () => void
  onDelete?: () => void
  extraMenuItems?: Array<{ label: string; onClick: () => void }>
  disabled?: boolean
}

export function MessageActionBar({ messageId, role, content, feedback, onFeedbackChange, onRegenerate, onDelete, extraMenuItems = [], disabled = false }: MessageActionBarProps) {
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])
  useEffect(() => {
    if (!menuOpen) return
    function onPointerDown(event: PointerEvent) {
      if (event.target instanceof Node && !menuRef.current?.contains(event.target)) setMenuOpen(false)
    }
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === 'Escape') { setMenuOpen(false); menuRef.current?.querySelector<HTMLButtonElement>('button')?.focus() }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('pointerdown', onPointerDown); document.removeEventListener('keydown', onKeyDown) }
  }, [menuOpen])
  useEffect(() => { if (disabled) setMenuOpen(false) }, [disabled])

  async function copy() {
    try {
      await navigator.clipboard.writeText(content)
      setCopyError(false)
      setCopied(true)
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopied(false), 1500)
    } catch { setCopyError(true); setCopied(false) }
  }

  const buttonClass = 'flex h-8 w-8 items-center justify-center rounded text-slate-500 hover:bg-slate-100 hover:text-slate-800 disabled:opacity-40'
  return <div data-ui="message-action-bar" data-message-id={messageId} className="flex items-center gap-0.5 pt-1">
    <button data-ui="message-copy-btn" type="button" title={copied ? '복사됨' : '복사'} aria-label={copied ? '복사됨' : '복사'} disabled={disabled} onClick={() => void copy()} className={buttonClass}>{copied ? <Check size={16} /> : <Copy size={16} />}</button>
    {role === 'assistant' && onRegenerate && <button data-ui="message-regenerate-btn" type="button" title="재시도" aria-label="재시도" disabled={disabled} onClick={onRegenerate} className={buttonClass}><RotateCw size={16} /></button>}
    {role === 'assistant' && <>
      <button data-ui="message-like-btn" type="button" title="좋아요" aria-label="좋아요" aria-pressed={feedback === 1} disabled={disabled || !onFeedbackChange} onClick={() => onFeedbackChange?.(feedback === 1 ? null : 1)} className={`${buttonClass} ${feedback === 1 ? '!text-emerald-700 bg-emerald-50' : ''}`}><ThumbsUp size={16} /></button>
      <button data-ui="message-dislike-btn" type="button" title="싫어요" aria-label="싫어요" aria-pressed={feedback === -1} disabled={disabled || !onFeedbackChange} onClick={() => onFeedbackChange?.(feedback === -1 ? null : -1)} className={`${buttonClass} ${feedback === -1 ? '!text-red-700 bg-red-50' : ''}`}><ThumbsDown size={16} /></button>
    </>}
    <div ref={menuRef} className="relative">
      <button data-ui="message-more-btn" type="button" title="메시지 메뉴" aria-label="메시지 메뉴" aria-haspopup="menu" aria-expanded={menuOpen} disabled={disabled} onClick={() => setMenuOpen(open => !open)} className={buttonClass}><MoreVertical size={17} /></button>
      {menuOpen && <div data-ui="message-action-menu" role="menu" className="absolute bottom-full left-0 z-20 mb-1 w-48 rounded-md border border-line bg-white p-1 text-sm text-slate-700 shadow-lg">
        <button data-ui="message-copy-markdown-btn" role="menuitem" type="button" onClick={() => { setMenuOpen(false); void copy() }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left hover:bg-slate-100"><Copy size={15} />원문 마크다운 복사</button>
        {extraMenuItems.map((item, index) => <button key={`${item.label}-${index}`} data-ui="message-extra-menu-item" role="menuitem" type="button" onClick={() => { setMenuOpen(false); item.onClick() }} className="w-full rounded px-3 py-2 text-left hover:bg-slate-100">{item.label}</button>)}
        {onDelete && <button data-ui="message-delete-btn" role="menuitem" type="button" onClick={() => { setMenuOpen(false); onDelete() }} className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-red-700 hover:bg-red-50"><Trash2 size={15} />메시지 삭제</button>}
      </div>}
    </div>
    {copyError && <span role="alert" className="ml-1 text-xs text-red-700">복사 실패</span>}
  </div>
}