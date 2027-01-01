import type { SVGProps } from 'react'
import { Activity, Bot, Box, Code2, Image, MessageSquare, PenTool, Presentation } from 'lucide-react'

export type Mode = 'dashboard' | 'chat' | 'tools' | 'code' | 'image' | 'cube'

function WrenchIcon(props: SVGProps<SVGSVGElement> & { size?: number }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" width={props.size ?? 20} height={props.size ?? 20} aria-hidden="true"><path d="M14.4 6.1a5 5 0 0 0-5.8 6.4l-6 6a2.1 2.1 0 0 0 3 3l6-6a5 5 0 0 0 6.4-5.8l-3.1 3.1-3.1-.7-.7-3.1z" /></svg>
}

export interface NavigationRailProps {
  mode: Mode
  onModeChange: (mode: Mode) => void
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

export function NavigationRail({ mode, onModeChange }: NavigationRailProps) {
  const items = [
    { id: 'dashboard', label: '대시보드', icon: Activity, mode: 'dashboard' as const },
    { id: 'chat', label: '채팅', icon: MessageSquare, mode: 'chat' as const },
    { id: 'tools', label: '도구', icon: WrenchIcon, mode: 'tools' as const },
    { id: 'coding', label: '코딩', icon: Code2, mode: 'code' as const },
    { id: 'image', label: '이미지', icon: Image, mode: 'image' as const },
    { id: 'ppt', label: 'PPT', icon: Presentation, mode: null },
    { id: 'svg', label: 'SVG에디터', icon: PenTool, mode: null },
    { id: 'rubiks', label: '큐브', icon: Box, mode: 'cube' as const },
    { id: 'bot', label: '봇', icon: Bot, mode: null },
  ]

  return (
    <aside data-ui="nav-rail" className="relative z-30 flex min-h-full w-[76px] shrink-0 flex-col items-center border-r border-line bg-rail py-4">
      <ArcReactor className="h-9 w-9 shrink-0 text-arc" />
      <nav aria-label="Main navigation" className="mt-8 flex min-h-0 w-full flex-col items-center gap-2 overflow-y-auto">
        {items.map(({ id, label, icon: Icon, mode: itemMode }) => {
          const active = itemMode === mode
          return (
            <button
              key={id}
              data-ui={id === 'tools' ? 'nav-tools' : `nav-item-${id}`}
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
              <span className="whitespace-nowrap">{label}</span>
            </button>
          )
        })}
      </nav>

    </aside>
  )
}

export default NavigationRail