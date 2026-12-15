import type { ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'
import { SystemIndicator } from './SystemIndicator'

export interface StickyHeaderProps {
  breadcrumb: ReactNode
  model?: string
  models?: { value: string; label: string }[]
  onModelChange?: (model: string) => void
  actions?: ReactNode
}

export function StickyHeader({ breadcrumb, model, models, onModelChange, actions }: StickyHeaderProps) {
  return (
    <header data-ui="sticky-header" className="sticky top-0 z-20 flex min-h-[52px] min-w-0 flex-wrap items-center gap-2 border-b border-line bg-white/90 px-3 py-2 backdrop-blur sm:gap-4 sm:px-5">
      <div className="min-w-0 flex-1 truncate text-sm font-medium text-slate-700">{breadcrumb}</div>
      {models && onModelChange && <div className="relative min-w-0 shrink">
        <select
          aria-label="Model"
          title="Model"
          value={model}
          onChange={event => onModelChange(event.target.value)}
          className="h-8 w-full max-w-[120px] appearance-none truncate rounded-md border border-line bg-slate-50 pl-2 pr-7 text-xs font-medium text-slate-700 sm:max-w-[220px] sm:pl-3"
        >
          {models.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
        <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-slate-500" />
      </div>}
      {actions && <div className="flex shrink-0 items-center gap-1 sm:gap-2">{actions}</div>}
      <SystemIndicator />
    </header>
  )
}

export default StickyHeader