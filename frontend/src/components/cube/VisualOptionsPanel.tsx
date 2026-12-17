import { useEffect, useRef, useState } from 'react'
import { Settings2 } from 'lucide-react'
import type { VisualOptions } from './visualOptions'

const COLORS = ['#ffb700', '#ffffff', '#26d4c2', '#fa6678', '#4b8cff']

export function VisualOptionsPanel({ options, onChange }: { options: VisualOptions; onChange: (options: VisualOptions) => void }) {
  const [open, setOpen] = useState(false)
  const container = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    function onPointerDown(event: PointerEvent) {
      if (event.target instanceof Node && !container.current?.contains(event.target)) setOpen(false)
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') { setOpen(false); trigger.current?.focus() }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('pointerdown', onPointerDown); document.removeEventListener('keydown', onKeyDown) }
  }, [open])

  return <div ref={container} className="cube-options-wrap">
    <button ref={trigger} data-ui="cube-visual-options-btn" type="button" className="cube-camera-reset" title="시각 옵션" aria-label="시각 옵션" aria-expanded={open} aria-controls="cube-visual-options" onClick={() => setOpen(value => !value)}><Settings2 size={16} /></button>
    {open && <div id="cube-visual-options" data-ui="cube-visual-options-panel" className="cube-options-panel">
      <h2>시각 옵션</h2>
      <label className="cube-options-row"><span>사영면 표시</span><input type="checkbox" checked={options.projections} onChange={event => onChange({ ...options, projections: event.target.checked })} /></label>
      <label className="cube-options-slider"><span>사영면 거리 <output>{options.projectionDistance.toFixed(2)}</output></span><input type="range" min="2" max="4.5" step="0.05" value={options.projectionDistance} onChange={event => onChange({ ...options, projectionDistance: Number(event.target.value) })} /></label>
      <label className="cube-options-row"><span>회전 화살표 표시</span><input type="checkbox" checked={options.arrows} onChange={event => onChange({ ...options, arrows: event.target.checked })} /></label>
      <label className="cube-options-row"><span>화살표 외곽선</span><input type="checkbox" checked={options.outline} onChange={event => onChange({ ...options, outline: event.target.checked })} /></label>
      <div className="cube-options-colors"><span>화살표 색상</span><div role="group" aria-label="화살표 색상 프리셋">{COLORS.map(color => <button key={color} type="button" title={color} aria-label={`색상 ${color}`} aria-pressed={options.arrowColor.toLowerCase() === color} style={{ backgroundColor: color }} onClick={() => onChange({ ...options, arrowColor: color })} />)}<input type="color" aria-label="사용자 지정 화살표 색상" value={options.arrowColor} onChange={event => onChange({ ...options, arrowColor: event.target.value })} /></div></div>
    </div>}
  </div>
}