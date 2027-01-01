import { useId } from 'react'
import { useSystem } from '../../hooks/systemContext'
import { MetricGraph } from '../dashboard/MetricGraph'

const value = (number: number | null | undefined, digits = 0) => number == null ? '—' : number.toFixed(digits)

export function SystemIndicator() {
  const system = useSystem()
  const tooltipId = useId()
  if (!system) return null
  const { metrics, history, connected } = system.stream
  const { runtime, pending } = system.ai
  const statuses = [runtime?.ollama.status, runtime?.comfyui.status]
  const status = pending === 'ollama-start' || pending === 'comfyui-start' || statuses.includes('starting')
    ? 'starting' : statuses.includes('running') ? 'running' : 'stopped'
  const label = status === 'starting' ? '켜는 중' : status === 'running' ? '연결됨' : runtime ? '중지됨' : '상태 확인 중'
  const gpu = metrics?.gpu
  const tooltip = `CPU ${value(metrics?.cpu.percent)}% | RAM ${value(metrics?.ram.percent)}% (${value(metrics?.ram.used_gb, 1)}/${value(metrics?.ram.total_gb, 1)}GB) | GPU ${value(gpu?.util_percent)}% | VRAM ${value(gpu?.vram_used_gb, 1)}/${value(gpu?.vram_total_gb, 1)}GB`
  return <div data-ui="system-indicator-container" className="system-indicator-wrap">
    <button data-ui="system-indicator" type="button" onClick={system.openDashboard} aria-label={`시스템 ${label}, 대시보드 열기. ${tooltip}`} aria-describedby={tooltipId} className="system-indicator tabular-nums">
      {status === 'starting' ? <svg className="system-status-spin" width="13" height="13" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="20 15" /></svg> : <span className={`system-status-dot ${status}`} />}
      <span className="system-indicator-label">{label}</span>
      <span className="system-indicator-metrics">GPU {value(gpu?.util_percent)}% <span className="text-slate-300">·</span> VRAM {value(gpu?.vram_used_gb, 1)}/{value(gpu?.vram_total_gb, 1)}G</span>
    </button>
    <div id={tooltipId} role="tooltip" className="system-indicator-tooltip">
      <div>{tooltip}{!connected && <span> · 수신 대기 중</span>}</div>
      <div data-ui="system-indicator-graphs" className="system-indicator-graphs">
        {[
          { name: 'CPU', color: '#67b7ff', values: history.map(sample => sample.cpu.percent) },
          { name: 'RAM', color: '#c4a4ed', values: history.map(sample => sample.ram.percent) },
          { name: 'GPU', color: '#42d4bc', values: history.map(sample => sample.gpu?.util_percent) },
          { name: 'VRAM', color: '#f5b66e', values: history.map(sample => sample.gpu?.vram_percent) },
        ].map(series => <div key={series.name} className="system-indicator-graph"><span>{series.name}</span><MetricGraph compact series={[series]} max={100} /></div>)}
      </div>
    </div>
  </div>
}