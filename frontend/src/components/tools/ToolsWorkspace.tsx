import { useState } from 'react'
import type { ComponentType, FormEvent } from 'react'
import { ExternalLink, FolderOpen, Search, Trash2, TriangleAlert } from 'lucide-react'
import { request } from '../../api/client'
import { StickyHeader } from '../layout/StickyHeader'
import { ChatComposer } from '../chat/ChatComposer'
import { ChatMessageBubble } from '../chat/ChatMessageBubble'
import { MarkdownRenderer } from '../common/MarkdownRenderer'

type ToolId = string
type Fields = Record<string, string | boolean>
type Result = Record<string, unknown>
type ToolProps = { fields: Fields; setField: (key: string, value: string | boolean) => void; results: Result[]; search: () => void; busy: boolean; action: (path: string, command: string) => void; notice: string }
const input = 'mt-1 w-full min-w-0 rounded border border-slate-300 bg-white px-2.5 py-2 text-sm outline-none focus:border-cyan-600'
const button = 'inline-flex items-center gap-1.5 rounded border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40'

function Field({ label, name, fields, setField, type = 'text', placeholder }: { label: string; name: string; fields: Fields; setField: ToolProps['setField']; type?: string; placeholder?: string }) {
  return <label className="block min-w-0 text-xs font-medium text-slate-600">{label}<input className={input} type={type} value={String(fields[name] ?? '')} onChange={event => setField(name, event.target.value)} placeholder={placeholder} /></label>
}

function Sort({ fields, setField, options }: { fields: Fields; setField: ToolProps['setField']; options: [string, string][] }) {
  return <label className="block text-xs font-medium text-slate-600">정렬 기준<select className={input} value={String(fields.sort ?? options[0][0])} onChange={event => setField('sort', event.target.value)}>{options.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
}

function SearchButton({ search, busy }: Pick<ToolProps, 'search' | 'busy'>) {
  return <button type="button" data-ui="tools-search-btn" disabled={busy} onClick={search} className="inline-flex items-center gap-2 rounded bg-stark px-4 py-2 text-sm font-semibold text-slate-900 hover:bg-amber-500 disabled:opacity-40"><Search size={16} />{busy ? '검색 중...' : '검색'}</button>
}

function link(value: unknown) {
  const url = String(value ?? '')
  return /^https?:\/\//i.test(url) ? <a href={url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-cyan-700 underline break-all">열기 <ExternalLink size={13} /></a> : <span className="text-slate-400">없음</span>
}

function BrowserTool(props: ToolProps) {
  return <><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5"><Field label="키워드 / 주제" name="keyword" {...props} /><Field label="시작일" name="start" type="date" {...props} /><Field label="종료일" name="end" type="date" {...props} /><Field label="도메인" name="domain" placeholder="example.com" {...props} /><Sort {...props} options={[["recent", "최신순"], ["visits", "방문횟수순"]]} /></div><SearchButton {...props} /><div className="min-h-0 overflow-auto"><table className="w-full text-left text-sm"><thead className="sticky top-0 bg-slate-100 text-xs text-slate-600"><tr>{['제목 / 도메인', '최근 방문', '방문횟수', '링크'].map(label => <th key={label} className="px-3 py-2">{label}</th>)}</tr></thead><tbody>{props.results.map((item, index) => <tr key={index} className="border-b border-slate-100"><td className="max-w-sm px-3 py-3"><div className="font-medium break-words">{String(item.title)}</div><div className="break-all text-xs text-slate-500">{String(item.url)}</div></td><td className="whitespace-nowrap px-3 py-3 text-xs">{String(item.visited_at ?? '')}</td><td className="px-3 py-3">{String(item.visits)}</td><td className="px-3 py-3">{link(item.url)}</td></tr>)}</tbody></table></div></>
}

function ShoppingTool(props: ToolProps) {
  const [column, setColumn] = useState<'title' | 'price_value' | null>(null)
  const [descending, setDescending] = useState(false)
  const sorted = [...props.results]
  if (column) sorted.sort((left, right) => {
    if (column === 'price_value') {
      if (left.price_value == null) return right.price_value == null ? 0 : 1
      if (right.price_value == null) return -1
      return (Number(left.price_value) - Number(right.price_value)) * (descending ? -1 : 1)
    }
    return String(left.title ?? '').localeCompare(String(right.title ?? ''), 'ko') * (descending ? -1 : 1)
  })
  function sortBy(next: 'title' | 'price_value') { setDescending(column === next ? !descending : false); setColumn(next) }
  return <><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Field label="검색어 / 상품명" name="query" {...props} /><Field label="최소 가격 (원)" name="min_price" type="number" {...props} /><Field label="최대 가격 (원)" name="max_price" type="number" {...props} /><Sort {...props} options={[["popular", "인기순"], ["price", "최저가순"], ["recent", "최신순"]]} /></div><SearchButton {...props} />{props.notice && <p className="text-xs text-amber-700">{props.notice}</p>}<div className="min-h-0 overflow-auto"><table className="w-full min-w-[620px] text-left text-sm"><thead className="sticky top-0 bg-slate-100 text-xs text-slate-600"><tr><th className="px-3 py-2" aria-sort={column === 'title' ? (descending ? 'descending' : 'ascending') : 'none'}><button type="button" onClick={() => sortBy('title')}>상품명 ↕</button></th><th className="px-3 py-2" aria-sort={column === 'price_value' ? (descending ? 'descending' : 'ascending') : 'none'}><button type="button" onClick={() => sortBy('price_value')}>가격 ↕</button></th>{['쇼핑몰 / 배송비', '핵심 스펙', '링크'].map(label => <th key={label} className="px-3 py-2">{label}</th>)}</tr></thead><tbody>{sorted.map((item, index) => <tr key={index} className="border-b border-slate-100"><td className="px-3 py-3 font-medium">{String(item.title ?? '')}</td><td className="whitespace-nowrap px-3 py-3">{item.price_value == null ? '정보 없음' : `${Number(item.price_value).toLocaleString()}원`}</td><td className="px-3 py-3">{String(item.mall ?? item.source ?? '정보 없음')} / {String(item.shipping ?? '정보 없음')}</td><td className="max-w-sm px-3 py-3 text-xs">{String(item.spec_summary ?? item.summary ?? '정보 없음')}</td><td className="px-3 py-3">{link(item.url)}</td></tr>)}</tbody></table></div></>
}

function FilesTool(props: ToolProps) {
  return <><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Field label="폴더 경로" name="path" placeholder="C:\\Users\\..." {...props} /><Field label="파일명 패턴" name="pattern" placeholder="*.pdf" {...props} /><Field label="확장자" name="extension" placeholder="pdf" {...props} /><Field label="수정 시작일" name="start" type="date" {...props} /><Field label="수정 종료일" name="end" type="date" {...props} /><Field label="최소 용량 (바이트)" name="min_size" type="number" {...props} /><Field label="최대 용량 (바이트)" name="max_size" type="number" {...props} /><label className="flex items-center gap-2 self-end pb-2 text-xs text-slate-600"><input type="checkbox" checked={Boolean(props.fields.recursive)} onChange={event => props.setField('recursive', event.target.checked)} />하위 폴더 포함</label></div><SearchButton {...props} /><div className="min-h-0 overflow-auto"><table className="w-full min-w-[650px] text-left text-sm"><thead className="sticky top-0 bg-slate-100 text-xs text-slate-600"><tr>{['파일', '수정일 / 크기', '작업'].map(label => <th key={label} className="px-3 py-2">{label}</th>)}</tr></thead><tbody>{props.results.map((item, index) => <tr key={index} className="border-b border-slate-100"><td className="max-w-xs px-3 py-3"><div className="font-medium break-all">{String(item.name)}</div><div className="break-all text-xs text-slate-500">{String(item.path)}</div></td><td className="whitespace-nowrap px-3 py-3 text-xs">{String(item.modified)}<br />{Number(item.size).toLocaleString()} B</td><td className="px-3 py-3"><div className="flex flex-wrap gap-1"><button type="button" className={button} onClick={() => props.action(String(item.path), 'open')}>파일 열기</button><button type="button" className={button} onClick={() => props.action(String(item.path), 'reveal')}><FolderOpen size={13} />위치 열기</button><button type="button" className={button} onClick={() => props.action(String(item.path), 'move')}>이동</button><button type="button" className={button} onClick={() => props.action(String(item.path), 'trash')}><Trash2 size={13} />휴지통으로 이동</button><button type="button" className={`${button} border-red-300 text-red-700 hover:bg-red-50`} onClick={() => props.action(String(item.path), 'permanent')}>영구 삭제 (Shift+Del)</button></div></td></tr>)}</tbody></table></div></>
}

export const TOOLS_REGISTRY: { id: ToolId; label: string; description: string; component: ComponentType<ToolProps>; defaults: Fields }[] = [
  { id: 'browser', label: '브라우저 기록', description: 'Chrome 방문 기록', component: BrowserTool, defaults: { keyword: '', domain: '', start: '', end: '', sort: 'recent' } },
  { id: 'shopping', label: '쇼핑 보조', description: '상품 검색 및 비교', component: ShoppingTool, defaults: { query: '', min_price: '', max_price: '', sort: 'popular' } },
  { id: 'files', label: '파일 관리', description: '파일 검색 및 정리', component: FilesTool, defaults: { path: '', pattern: '', extension: '', start: '', end: '', min_size: '', max_size: '', recursive: true } },
]

function payload(fields: Fields): Record<string, unknown> {
  const result: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(fields)) {
    if (value === '') continue
    result[key] = ['min_price', 'max_price', 'min_size', 'max_size'].includes(key) ? Number(value) : value
  }
  return result
}

export function ToolsWorkspace() {
  const [selected, setSelected] = useState<ToolId>(() => TOOLS_REGISTRY[0].id)
  const [forms, setForms] = useState<Record<ToolId, Fields>>(() => Object.fromEntries(TOOLS_REGISTRY.map(tool => [tool.id, { ...tool.defaults }])) as Record<ToolId, Fields>)
  const [results, setResults] = useState<Record<ToolId, Result[]>>(() => Object.fromEntries(TOOLS_REGISTRY.map(item => [item.id, []])))
  const [messages, setMessages] = useState<Record<ToolId, { role: string; text: string }[]>>(() => Object.fromEntries(TOOLS_REGISTRY.map(item => [item.id, []])))
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [dialog, setDialog] = useState<{ path: string; command: string } | null>(null)
  const [destination, setDestination] = useState('')
  const tool = TOOLS_REGISTRY.find(item => item.id === selected)!
  const Component = tool.component
  function setField(key: string, value: string | boolean) { setForms(previous => ({ ...previous, [selected]: { ...previous[selected], [key]: value } })) }
  async function search() {
    const active = selected
    setBusy(true); setError(''); setNotice('')
    try {
      const response = await request<{ items: Result[]; sort_notice?: string; truncated?: boolean }>(`/api/tools/${active}/search`, 'POST', payload(forms[active]))
      setResults(previous => ({ ...previous, [active]: response.items }))
      setNotice(response.sort_notice ?? (response.truncated ? '결과가 많아 일부만 표시합니다.' : ''))
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) } finally { setBusy(false) }
  }
  async function ask(event: FormEvent) {
    event.preventDefault()
    const text = draft.trim(); if (!text || busy) return
    const active = selected
    setDraft(''); setBusy(true); setError('')
    setMessages(previous => ({ ...previous, [active]: [...previous[active], { role: '나', text }] }))
    try {
      const response = await request<{ message: string; filters: Fields }>('/api/tools/assistant', 'POST', { tool: active, message: text, filters: payload(forms[active]), results: results[active].slice(0, 30), history: messages[active].slice(-12) })
      setForms(previous => ({ ...previous, [active]: { ...previous[active], ...Object.fromEntries(Object.entries(response.filters).filter(([key]) => key in previous[active])) } }))
      setMessages(previous => ({ ...previous, [active]: [...previous[active], { role: '보조자', text: response.message }] }))
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) } finally { setBusy(false) }
  }
  function action(path: string, command: string) { setDestination(''); setDialog({ path, command }) }
  async function confirmAction() {
    if (!dialog) return
    setBusy(true); setError('')
    try {
      const command = dialog.command === 'trash' || dialog.command === 'permanent' ? 'delete' : dialog.command
      await request(`/api/files/${command}`, 'POST', { path: dialog.path, ...(command === 'delete' ? { mode: dialog.command, confirmed: true } : command === 'move' ? { destination } : {}) })
      if (['trash', 'permanent', 'move'].includes(dialog.command)) setResults(previous => ({ ...previous, files: previous.files.filter(item => item.path !== dialog.path) }))
      setDialog(null)
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) } finally { setBusy(false) }
  }
  return <div data-ui="tools-workspace" className="flex h-full min-h-0 flex-col bg-white text-slate-900"><StickyHeader breadcrumb="도구" /><div data-ui="tools-header" className="border-b border-line px-5"><div role="tablist" aria-label="도구 선택" className="flex gap-1 overflow-x-auto">{TOOLS_REGISTRY.map(item => <button key={item.id} type="button" role="tab" aria-selected={selected === item.id} onClick={() => { setSelected(item.id); setError(''); setNotice('') }} className={`shrink-0 border-b-2 px-4 py-2 text-sm font-medium ${selected === item.id ? 'border-cyan-700 text-cyan-800' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{item.label}</button>)}</div></div>
    {error && <div role="alert" className="border-b border-red-200 bg-red-50 px-5 py-2 text-sm text-red-700">{error}</div>}
    <div className="flex min-h-0 flex-1 flex-col lg:flex-row"><main data-ui="tools-main" onKeyDown={event => { if (selected !== 'files' || !event.shiftKey || event.key !== 'Delete' || !(event.target instanceof HTMLElement)) return; const row = event.target.closest('tbody tr'); if (!row) return; const rows = Array.from(event.currentTarget.querySelectorAll('tbody tr')); const item = results.files[rows.indexOf(row)]; if (item) { event.preventDefault(); action(String(item.path), 'permanent') } }} className="flex min-h-0 min-w-0 flex-[2] flex-col gap-4 overflow-auto p-5"><div><h2 className="text-sm font-semibold">{tool.label}</h2><p className="mt-1 text-xs text-slate-500">{tool.description}</p></div><Component fields={forms[selected]} setField={setField} results={results[selected]} search={() => void search()} busy={busy} action={action} notice={notice} />{!results[selected].length && <p className="text-sm text-slate-400">검색 결과가 없습니다.</p>}</main>
      <aside data-ui="tools-assistant-panel" className="flex min-h-48 min-w-0 flex-1 flex-col border-t border-slate-200 bg-slate-50 lg:w-80 lg:max-w-md lg:border-l lg:border-t-0"><header data-ui="tools-assistant-header" className="flex h-14 shrink-0 items-center border-b border-line px-4 text-sm font-semibold">{tool.label} 보조 채팅</header><div className="min-h-20 flex-1 space-y-5 overflow-y-auto p-4">{messages[selected].map((message, index) => <ChatMessageBubble key={index} isUser={message.role === '나'}>{message.role === '나' ? <div className="whitespace-pre-wrap break-words">{message.text}</div> : <MarkdownRenderer content={message.text} />}</ChatMessageBubble>)}</div><div className="border-t border-slate-200 bg-white p-4"><ChatComposer value={draft} onChange={setDraft} onSubmit={ask} inputLabel="도구 보조 메시지" sendDataUi="tools-assistant-send-btn" sendDisabled={busy || !draft.trim()} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /></div></aside></div>
    {dialog && <div data-ui="file-action-overlay" className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"><div data-ui="file-action-dialog" role="dialog" aria-modal="true" aria-labelledby="file-action-title" className="w-full max-w-lg rounded-md bg-white p-5 shadow-xl"><h2 id="file-action-title" className="flex items-center gap-2 text-base font-semibold">{dialog.command === 'permanent' && <TriangleAlert className="text-red-600" size={18} />}{({ trash: '휴지통으로 이동', permanent: '영구 삭제', move: '파일 이동', open: '파일 열기', reveal: '위치 열기' } as Record<string, string>)[dialog.command]}</h2><p className="mt-3 break-all text-sm text-slate-600">{dialog.path}</p>{dialog.command === 'trash' && <p className="mt-3 text-sm">OS 휴지통으로 이동합니다. 언제든 복구할 수 있습니다. (파일 개수가 매우 많거나 HDD인 경우 시간이 걸릴 수 있습니다.)</p>}{dialog.command === 'permanent' && <p className="mt-3 text-sm text-red-700">휴지통을 거치지 않고 즉시 삭제합니다. 이 작업은 되돌릴 수 없습니다.</p>}{dialog.command === 'move' && <label className="mt-3 block text-sm">대상 폴더<input autoFocus className={input} value={destination} onChange={event => setDestination(event.target.value)} /></label>}<div className="mt-5 flex justify-end gap-2"><button className={button} onClick={() => setDialog(null)} disabled={busy}>취소</button><button type="button" onClick={() => void confirmAction()} disabled={busy || (dialog.command === 'move' && !destination.trim())} className={`rounded px-3 py-2 text-xs font-semibold text-white disabled:opacity-40 ${dialog.command === 'permanent' ? 'bg-red-700' : 'bg-cyan-700'}`}>확인</button></div></div></div>}
  </div>
}