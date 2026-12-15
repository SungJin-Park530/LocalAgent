import { useId } from 'react'
import { useSystem } from '../../hooks/systemContext'

const value = (number: number | null | undefined, digits = 0) => number == null ? '—' : number.toFixed(digits)

export function SystemIndicator() {
  const system = useSystem()
  const tooltipId = useId()
  if (!system) return null
  const { metrics, connected } = system.stream
  const { runtime, pending } = system.ai
  const statuses = [runtime?.ollama.status, runtime?.comfyui.status]
  const status = pending === 'ollama-start' || pending === 'comfyui-start' || statuses.includes('starting')
    ? 'starting' : statuses.includes('running') ? 'running' : 'stopped'
  const label = status === 'starting' ? '켜는 중' : status === 'running' ? '연결됨' : runtime ? '중지됨' : '상태 확인 중'
  const gpu = metrics?.gpu
  const tooltip = `CPU ${value(metrics?.cpu.percent)}% | RAM ${value(metrics?.ram.percent)}% (${value(metrics?.ram.used_gb, 1)}/${value(metrics?.ram.total_gb, 1)}GB) | GPU ${value(gpu?.util_percent)}% | VRAM ${value(gpu?.vram_used_gb, 1)}/${value(gpu?.vram_total_gb, 1)}GB`
  return <div data-ui="system-indicator-container" className="system-indicator-wrap">
    <button data-ui="system-indicator" type="button" onClick={system.openDashboard} aria-label={`시스템 ${label}, 대시보드 열기. ${tooltip}`} aria-describedby={tooltipId} className="system-indicator">
      {status === 'starting' ? <svg className="system-status-spin" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="20 15" /></svg> : <span className={`system-status-dot ${status}`} />}
      <span className="system-indicator-label">{label}</span>
      <span className="system-indicator-metrics">GPU {value(gpu?.util_percent)}% <span className="text-slate-300">·</span> VRAM {value(gpu?.vram_used_gb, 1)}/{value(gpu?.vram_total_gb, 1)}G</span>
    </button>
    <div id={tooltipId} role="tooltip" className="system-indicator-tooltip">{tooltip}{!connected && <span> · 수신 대기 중</span>}</div>
  </div>
}