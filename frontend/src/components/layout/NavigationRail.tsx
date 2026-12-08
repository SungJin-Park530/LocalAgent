import { useEffect, useId, useRef, useState } from 'react'
import type { SVGProps } from 'react'
import { createPortal } from 'react-dom'
import { Bot, Box, Code2, Image, MessageSquare, PenTool, Presentation, X } from 'lucide-react'
import type { useOllamaHealth } from '../../hooks/useOllamaHealth'

export type Mode = 'chat' | 'code' | 'image'

export interface NavigationRailProps {
  mode: Mode
  onModeChange: (mode: Mode) => void
  health: ReturnType<typeof useOllamaHealth>
}

export function ArcReactor(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 40 40" fill="none" aria-hidden="true" {...props}>
      <circle cx="20" cy="20" r="17" stroke="currentColor" strokeWidth="1.5" opacity="0.35" />
      <circle cx="20" cy="20" r="12" stroke="currentColor" strokeWidth="2" />
      <circle cx="20" cy="20" r="7" stroke="currentColor" strokeWidth="1.5" opacity="0.7" />
      <circle cx="20" cy="20" r="3" fill="currentColor" />
    </svg>
  )
}

export function NavigationRail({ mode, onModeChange, health }: NavigationRailProps) {
  const [popupOpen, setPopupOpen] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [popupPosition, setPopupPosition] = useState({ top: 0, left: 0 })
  const popupId = useId()
  const triggerRef = useRef<HTMLDivElement>(null)
  const popupRef = useRef<HTMLElement>(null)
  const online = Boolean(health.status?.connected && !health.error)

  useEffect(() => {
    if (!popupOpen) return

    function handlePointerDown(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) return
      if (triggerRef.current?.contains(target) || popupRef.current?.contains(target)) return
      setPopupOpen(false)
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') setPopupOpen(false)
    }

    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [popupOpen])

  async function startOllama() {
    setStartError(null)
    try {
      await health.start()
    } catch (reason) {
      setStartError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  const items = [
    { id: 'chat', label: '채팅', icon: MessageSquare, mode: 'chat' as const },
    { id: 'coding', label: '코딩', icon: Code2, mode: 'code' as const },
    { id: 'image', label: '이미지', icon: Image, mode: 'image' as const },
    { id: 'ppt', label: 'PPT', icon: Presentation, mode: null },
    { id: 'svg', label: 'SVG에디터', icon: PenTool, mode: null },
    { id: 'rubiks', label: '루빅스 큐빅 풀이 모델', icon: Box, mode: null },
    { id: 'bot', label: '봇', icon: Bot, mode: null },
  ]

  return (
    <>
    <aside data-ui="nav-rail" className="relative z-30 flex min-h-full w-[68px] shrink-0 flex-col items-center border-r border-line bg-rail py-4">
      <div ref={triggerRef} className="relative">
        <button data-ui="arc-health-indicator" type="button" title={online ? 'Ollama 연결됨' : 'Ollama 연결 안 됨'} aria-label={online ? 'Ollama 연결됨' : 'Ollama 연결 설정'} aria-expanded={popupOpen} aria-controls={popupId} onClick={event => {
          const bounds = event.currentTarget.getBoundingClientRect()
          setPopupPosition({ top: bounds.top, left: bounds.right + 12 })
          setPopupOpen(current => !current)
        }} className="flex w-14 flex-col items-center gap-1 rounded-md py-1 hover:bg-white">
          <ArcReactor className={`h-9 w-9 ${online ? 'text-arc drop-shadow-[0_0_6px_rgba(56,189,248,0.65)]' : 'text-slate-400'}`} />
          <span className={`rounded px-1.5 py-0.5 text-[9px] font-bold ${online ? 'bg-sky-100 text-arc' : 'bg-slate-200 text-slate-500'}`}>{online ? 'ON' : 'OFF'}</span>
        </button>
      </div>
      <nav aria-label="Main navigation" className="mt-12 flex min-h-0 w-full flex-col items-center gap-2 overflow-y-auto">
        {items.map(({ id, label, icon: Icon, mode: itemMode }) => {
          const active = itemMode === mode
          return (
            <button
              key={id}
              data-ui={`nav-item-${id}`}
              type="button"
              title={itemMode ? label : '준비 중인 기능입니다'}
              aria-label={itemMode ? label : `${label}, 준비 중인 기능입니다`}
              aria-current={active ? 'page' : undefined}
              aria-disabled={!itemMode}
              onClick={() => itemMode && onModeChange(itemMode)}
              className={`flex h-16 w-14 shrink-0 flex-col items-center justify-center gap-1 rounded-md px-0.5 text-center text-[10px] font-semibold leading-tight transition-colors ${
                active ? 'border-l-2 border-stark bg-stark-soft text-amber-700' : itemMode ? 'text-slate-500 hover:bg-white hover:text-slate-800' : 'cursor-not-allowed text-slate-400 opacity-50'
              }`}
            >
              <Icon size={20} aria-hidden="true" />
              <span>{label}</span>
            </button>
          )
        })}
      </nav>

    </aside>
    {popupOpen && createPortal(
      <section
        ref={popupRef}
        id={popupId}
        aria-label="Ollama 상태"
        style={{ top: popupPosition.top, left: popupPosition.left }}
        className="fixed z-[1000] w-64 max-w-[calc(100vw-84px)] rounded-md border border-line bg-white p-4 text-slate-700 shadow-lg"
      >
        <div className="flex items-center justify-between gap-3"><h2 className="text-sm font-semibold">Ollama</h2><button type="button" title="닫기" aria-label="닫기" onClick={() => setPopupOpen(false)} className="rounded p-1 text-slate-500 hover:bg-slate-100"><X size={16} /></button></div>
        <p className="mt-2 text-xs text-slate-500">{online ? '연결됨' : '연결 안 됨'}</p>
        {(health.error || startError) && <p role="alert" className="mt-2 break-words text-xs text-red-700">{health.error || startError}</p>}
        {!online && <button type="button" disabled={health.isStarting} onClick={() => void startOllama()} className="mt-3 w-full rounded-md bg-arc px-3 py-2 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-50">{health.isStarting ? '시작 중...' : 'Ollama 백그라운드 실행'}</button>}
      </section>,
      document.body,
    )}
    </>
  )
}

export default NavigationRail