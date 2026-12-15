import { useState } from 'react'
import { Activity, ArrowDownToLine, ArrowUpFromLine, Columns2, Cpu, Database, HardDrive, MemoryStick, Network, Power, RefreshCw, Server, Trash2, X } from 'lucide-react'
import type { SystemMetrics, RuntimeStatus, ServerStatus } from '../../api/system'
import { useSystem } from '../../hooks/systemContext'
import { StickyHeader } from '../layout/StickyHeader'
import { MetricGraph } from './MetricGraph'
import type { GraphSeries } from './MetricGraph'

const COLORS = { gpu: '#078b78', vram: '#b16a22', cpu: '#3479ba', ram: '#8566a8', disk: '#b06d2d', network: '#d05b65' }
const number = (value: number | null | undefined, digits = 1) => value == null ? '—' : value.toFixed(digits)
const percent = (value: number | null | undefined) => value == null ? '—' : `${value.toFixed(0)}%`
const speed = (value: number | null | undefined) => value == null ? '—' : value >= 1000 ? `${number(value / 1000)} Mbps` : `${number(value)} Kbps`
const diskSpeed = (value: number | null | undefined) => value == null ? '—' : `${number(value)} MiB/s`
const diskKey = (disk: SystemMetrics['disks'][number]) => `disk:${disk.mountpoint}`
const statusLabel = (status: RuntimeStatus | undefined) => status === 'running' ? '연결됨' : status === 'starting' ? '켜는 중' : status === 'stopped' ? '중지됨' : '확인 중'
const layoutStorageKey = 'dashboard-layout'

function initialLayout(): '1col' | '2col' {
  try { return localStorage.getItem(layoutStorageKey) === '2col' ? '2col' : '1col' }
  catch { return '1col' }
}

function expiry(value: string | null) {
  if (!value) return '—'
  const remaining = Date.parse(value) - Date.now()
  if (!Number.isFinite(remaining)) return '—'
  if (remaining > 365 * 86400000) return '무기한'
  if (remaining <= 0) return '만료됨'
  const minutes = Math.ceil(remaining / 60000)
  return minutes >= 60 ? `${Math.floor(minutes / 60)}시간 ${minutes % 60}분` : `${minutes}분`
}

function ServerControl({ name, server, pending, onStart, onStop }: { name: string; server: ServerStatus | undefined; pending: boolean; onStart: () => void; onStop: () => void }) {
  const status = server?.status
  return <section data-ui={`dashboard-${name.toLowerCase()}-server`} className="server-card">
    <div className="server-card-top"><div className="server-icon"><Server size={17} /></div><div className="min-w-0"><h3>{name}</h3><span className="server-subtitle">LOCAL SERVER</span></div><span className={`server-status ${status ?? 'unknown'}`}><span />{statusLabel(status)}</span></div>
    <div className="server-properties"><div><span>PORT</span><strong>{server?.port ?? '—'}</strong></div><div><span>PID</span><strong>{server?.pid ?? '—'}</strong></div></div>
    <div className="server-actions">
      <button data-ui={`dashboard-${name.toLowerCase()}-start`} type="button" className="dashboard-button primary" disabled={pending || !server || status !== 'stopped'} onClick={onStart}><Power size={14} />시작</button>
      <button data-ui={`dashboard-${name.toLowerCase()}-stop`} type="button" className="dashboard-button" disabled={pending || !server || status === 'stopped'} onClick={onStop}><Power size={14} />종료</button>
    </div>
  </section>
}

export function SystemDashboard() {
  const system = useSystem()
  const [selected, setSelected] = useState('gpu')
  const [model, setModel] = useState('')
  const [layout, setLayout] = useState<'1col' | '2col'>(initialLayout)

  function toggleLayout() {
    const next = layout === '1col' ? '2col' : '1col'
    setLayout(next)
    try { localStorage.setItem(layoutStorageKey, next) } catch {}
  }
  if (!system) return null
  const { metrics, history, connected } = system.stream
  const { runtime, pending, error, runAction, refresh, clearError } = system.ai
  const gpu = metrics?.gpu
  const disk = metrics?.disks.find(item => diskKey(item) === selected)
  const ollama = runtime?.ollama
  const comfy = runtime?.comfyui
  const ollamaStatus = ollama && pending === 'ollama-start' ? { ...ollama, status: 'starting' as const } : ollama
  const comfyStatus = comfy && pending === 'comfyui-start' ? { ...comfy, status: 'starting' as const } : comfy
  const samples = (get: (sample: SystemMetrics) => number | null | undefined) => history.map(get)
  const resources = [
    { key: 'gpu', title: 'GPU 0', subtitle: gpu?.name ?? 'GPU 없음', summary: `${percent(gpu?.util_percent)} · ${gpu?.temp_c == null ? '—' : `${number(gpu.temp_c, 0)}°C`}`, color: COLORS.gpu, icon: Activity, values: samples(sample => sample.gpu?.util_percent), max: 100 },
    { key: 'cpu', title: 'CPU', subtitle: `${metrics?.cpu.cores ?? '—'}코어 · ${metrics?.cpu.threads ?? '—'}스레드`, summary: `${percent(metrics?.cpu.percent)} · ${number(metrics?.cpu.freq_ghz, 2)} GHz`, color: COLORS.cpu, icon: Cpu, values: samples(sample => sample.cpu.percent), max: 100 },
    { key: 'ram', title: '메모리', subtitle: `${number(metrics?.ram.used_gb)} / ${number(metrics?.ram.total_gb)} GB`, summary: percent(metrics?.ram.percent), color: COLORS.ram, icon: MemoryStick, values: samples(sample => sample.ram.percent), max: 100 },
    ...(metrics?.disks ?? []).map(item => ({ key: diskKey(item), title: `디스크 ${item.mountpoint}`, subtitle: `${number(item.used_gb)} / ${number(item.total_gb)} GB · ${percent(item.percent)}`, summary: `읽기 ${diskSpeed(item.read_mb_s)} · 쓰기 ${diskSpeed(item.write_mb_s)}`, color: COLORS.disk, icon: HardDrive, values: samples(sample => { const match = sample.disks.find(entry => entry.mountpoint === item.mountpoint); return match?.read_mb_s == null || match.write_mb_s == null ? null : match.read_mb_s + match.write_mb_s }), max: 0 })),
    { key: 'network', title: '네트워크', subtitle: `송신 ${speed(metrics?.network.send_kbps)}`, summary: `수신 ${speed(metrics?.network.recv_kbps)}`, color: COLORS.network, icon: Network, values: samples(sample => sample.network.send_kbps + sample.network.recv_kbps), max: 0 },
  ]
  const selectedResource = resources.find(item => item.key === selected) ?? resources[0]
  let series: GraphSeries[] = [{ name: selectedResource.title, color: selectedResource.color, values: selectedResource.values }]
  let maximum = selectedResource.max
  let details: { label: string; value: string }[] = []
  if (selected === 'gpu' || !resources.some(item => item.key === selected)) {
    series = [{ name: 'GPU 사용률', color: COLORS.gpu, values: samples(sample => sample.gpu?.util_percent) }, { name: '전용 VRAM', color: COLORS.vram, values: samples(sample => sample.gpu?.vram_percent) }]
    maximum = 100
    details = [{ label: '사용률', value: percent(gpu?.util_percent) }, { label: '전용 VRAM', value: `${number(gpu?.vram_used_gb)} / ${number(gpu?.vram_total_gb)} GB` }, { label: 'VRAM 사용률', value: percent(gpu?.vram_percent) }, { label: '온도', value: gpu?.temp_c == null ? '—' : `${number(gpu.temp_c, 0)} °C` }, { label: '전력', value: gpu?.power_w == null ? '—' : `${number(gpu.power_w)} W` }]
  } else if (selected === 'cpu') {
    details = [{ label: '사용률', value: percent(metrics?.cpu.percent) }, { label: '현재 클럭', value: `${number(metrics?.cpu.freq_ghz, 2)} GHz` }, { label: '물리 코어', value: String(metrics?.cpu.cores ?? '—') }, { label: '논리 프로세서', value: String(metrics?.cpu.threads ?? '—') }]
  } else if (selected === 'ram') {
    details = [{ label: '사용 중', value: `${number(metrics?.ram.used_gb)} GB` }, { label: '전체', value: `${number(metrics?.ram.total_gb)} GB` }, { label: '사용률', value: percent(metrics?.ram.percent) }]
  } else if (selected === 'network') {
    series = [{ name: '송신', color: COLORS.network, values: samples(sample => sample.network.send_kbps) }, { name: '수신', color: COLORS.cpu, values: samples(sample => sample.network.recv_kbps) }]
    details = [{ label: '송신', value: speed(metrics?.network.send_kbps) }, { label: '수신', value: speed(metrics?.network.recv_kbps) }]
  } else if (disk) {
    series = [{ name: '읽기', color: COLORS.disk, values: samples(sample => sample.disks.find(item => item.mountpoint === disk.mountpoint)?.read_mb_s) }, { name: '쓰기', color: COLORS.cpu, values: samples(sample => sample.disks.find(item => item.mountpoint === disk.mountpoint)?.write_mb_s) }]
    details = [{ label: '사용 중', value: `${number(disk.used_gb)} / ${number(disk.total_gb)} GB` }, { label: '사용률', value: percent(disk.percent) }, { label: '읽기', value: diskSpeed(disk.read_mb_s) }, { label: '쓰기', value: diskSpeed(disk.write_mb_s) }, { label: '장치', value: disk.device }]
  }
  if (!maximum) maximum = Math.max(1, ...series.flatMap(item => item.values.map(value => value ?? 0))) * 1.15
  const available = ollama?.available_models ?? []
  const chosenModel = available.includes(model) ? model : available[0] ?? ''

  return <main data-ui="system-dashboard" className="dashboard-shell">
    <StickyHeader breadcrumb="대시보드" />
    <div className="dashboard-scroll">
      <div className="dashboard-content">
        <div className="dashboard-heading"><div><div className="dashboard-eyebrow"><span /> SYSTEM OVERVIEW</div><h1>성능 모니터</h1></div><div className="dashboard-heading-actions"><div className={`stream-status ${connected ? 'connected' : ''}`}><span />{connected ? '실시간 연결' : '연결 대기 중'}</div><button data-ui="dashboard-layout-toggle" type="button" className="dashboard-layout-toggle" aria-pressed={layout === '2col'} title="1280px 미만에서는 1열로 표시됩니다" onClick={toggleLayout}><Columns2 size={15} />2열 보기</button></div></div>
        <div data-ui="dashboard-sections" data-layout={layout} className="dashboard-columns">
        <div data-ui="dashboard-performance-column" className="dashboard-performance-column">
        <section data-ui="dashboard-performance" className="performance-layout" aria-label="시스템 성능">
          <div data-ui="dashboard-resource-tabs" className="resource-list" role="tablist" aria-label="리소스 선택">
            {resources.map(item => <button key={item.key} data-ui={`dashboard-resource-${item.key.startsWith('disk:') ? `disk-${item.key.slice(5).replace(/[^a-zA-Z0-9]+/g, '-')}` : item.key}`} role="tab" type="button" aria-selected={selectedResource.key === item.key} onClick={() => setSelected(item.key)} className={`resource-tab ${selectedResource.key === item.key ? 'active' : ''}`} style={{ '--resource-color': item.color } as React.CSSProperties}>
              <span className="resource-icon"><item.icon size={16} /></span><span className="resource-copy"><strong>{item.title}</strong><span title={item.subtitle}>{item.subtitle}</span><b>{item.summary}</b></span><MetricGraph compact series={[{ name: item.title, color: item.color, values: item.values }]} max={item.max || Math.max(1, ...item.values.map(value => value ?? 0)) * 1.15} />
            </button>)}
          </div>
          <div data-ui="dashboard-resource-detail" className="performance-detail" role="tabpanel">
            <div className="performance-title"><div><div className="section-kicker">PERFORMANCE</div><h2>{selectedResource.title}</h2></div><span title={selectedResource.subtitle}>{selectedResource.subtitle}</span></div>
            <div className="chart-caption"><span>이용 현황</span><strong>{selectedResource.max ? '100%' : selected === 'network' ? speed(maximum) : diskSpeed(maximum)}</strong></div>
            <div data-ui="dashboard-main-graph" className="metric-chart"><MetricGraph series={series} max={maximum} /></div>
            <div className="chart-axis"><span>60초</span><span>현재</span></div>
            <div className="chart-legend">{series.map(item => <span key={item.name}><i style={{ backgroundColor: item.color }} />{item.name}</span>)}</div>
            <div data-ui="dashboard-resource-details" className="metric-details">{details.map(item => <div key={item.label}><span>{item.label}</span><strong title={item.value}>{item.value}</strong></div>)}</div>
          </div>
        </section>
        </div>
        <div data-ui="dashboard-server-column" className="dashboard-server-column">
        <div className="dashboard-divider" />
        <div className="dashboard-section-heading"><div><div className="section-kicker">LOCAL AI</div><h2>서버 및 모델</h2></div><button data-ui="dashboard-runtime-refresh" type="button" title="상태 새로고침" aria-label="상태 새로고침" onClick={() => void refresh()} className="icon-button"><RefreshCw size={16} /></button></div>
        {error && <div role="alert" className="dashboard-error"><span>{error}</span><button type="button" title="오류 닫기" aria-label="오류 닫기" onClick={clearError}><X size={15} /></button></div>}
        <div data-ui="dashboard-server-controls" className="server-grid">
          <ServerControl name="Ollama" server={ollamaStatus} pending={!!pending} onStart={() => void runAction('ollama-start')} onStop={() => void runAction('ollama-stop')} />
          <ServerControl name="ComfyUI" server={comfyStatus} pending={!!pending} onStart={() => void runAction('comfyui-start')} onStop={() => void runAction('comfyui-stop')} />
        </div>
        <section data-ui="dashboard-model-manager" className="model-manager">
          <div className="model-heading"><div><div className="section-kicker">VRAM MANAGEMENT</div><h3><Database size={16} /> 적재된 모델</h3></div><span>{ollama?.loaded_models == null ? '확인 불가' : `${ollama.loaded_models.length}개 모델`}</span></div>
          <div className="model-table-wrap"><table><thead><tr><th>모델</th><th>VRAM</th><th>만료까지</th><th><span className="sr-only">작업</span></th></tr></thead><tbody>
            {ollama?.loaded_models?.map(item => <tr key={item.name}><td title={item.name}>{item.name}</td><td>{item.size_vram_gb == null ? '—' : `${number(item.size_vram_gb)} GB`}</td><td>{expiry(item.expires_at)}</td><td><button data-ui="dashboard-model-unload" type="button" disabled={!!pending} onClick={() => void runAction('model-unload', item.name)} className="dashboard-button small"><ArrowUpFromLine size={14} />언로드</button></td></tr>)}
            {!ollama?.loaded_models?.length && <tr><td colSpan={4} className="table-empty">{ollama?.loaded_models == null ? '모델 상태를 확인할 수 없습니다.' : '현재 적재된 모델이 없습니다.'}</td></tr>}
          </tbody></table></div>
          <div className="model-actions"><div className="model-load"><select data-ui="dashboard-model-select" aria-label="로드할 Ollama 모델" value={chosenModel} onChange={event => setModel(event.target.value)} disabled={!available.length || !!pending}><option value="" disabled>설치된 모델 없음</option>{available.map(name => <option key={name} value={name}>{name}</option>)}</select><button data-ui="dashboard-model-load" type="button" className="dashboard-button primary" disabled={!chosenModel || !!pending || ollama?.status !== 'running'} onClick={() => void runAction('model-load', chosenModel)}><ArrowDownToLine size={14} />{pending === 'model-load' ? '로드 중' : 'VRAM에 로드'}</button></div><button data-ui="dashboard-comfyui-vram-unload" type="button" className="dashboard-button" disabled={!!pending || comfy?.status !== 'running'} onClick={() => void runAction('comfyui-unload')}><Trash2 size={14} />ComfyUI VRAM 비우기</button></div>
        </section>
        </div>
        </div>
      </div>
    </div>
  </main>
}