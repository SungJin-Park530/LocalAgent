import type { ReactNode } from 'react'
import { ArcReactor } from '../layout/NavigationRail'

export function ChatMessageBubble({ isUser, children, footer }: { isUser: boolean; children: ReactNode; footer?: ReactNode }) {
  return <div className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
    {!isUser && <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-sky-200 bg-sky-50 text-arc" title="J.A.R.V.I.S."><ArcReactor className="h-5 w-5" /></div>}
    <div className="min-w-0 max-w-[85%] sm:max-w-3xl">
      <div className={`mb-2 text-[11px] font-semibold ${isUser ? 'text-right text-slate-400' : 'text-slate-700'}`}>{isUser ? '나' : 'J.A.R.V.I.S.'}</div>
      <div className={`rounded-md border px-4 py-3 text-sm leading-6 shadow-xs ${isUser ? 'border-[#BAE6FD] bg-[#F0F9FF] text-slate-900' : 'border-line bg-white text-slate-800'}`}>{children}</div>
      {footer}
    </div>
  </div>
}