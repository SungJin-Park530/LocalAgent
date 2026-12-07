import { diffLines } from 'diff'
import { Check, Code2, FileCode2, GitCompareArrows, Pencil, Save, X } from 'lucide-react'
import { Highlight, themes, type Language } from 'prism-react-renderer'
import { useEffect, useRef, useState } from 'react'
import type { FileDiff } from '../../types'

interface CodeDiffViewerPaneProps {
  filePath: string | null
  content: string
  originalContent: string
  fileDiff: FileDiff | undefined
  diffFiles: FileDiff[]
  busy: boolean
  onChange: (value: string) => void
  onSave: () => void
  onClose: () => void
  onOpenFile: (path: string) => void
}

type DiffLine = { kind: 'added' | 'removed' | 'unchanged'; text: string; oldLine?: number; newLine?: number }

const languageByExtension: Record<string, Language> = {
  bash: 'bash', c: 'c', cpp: 'cpp', css: 'css', cs: 'csharp', go: 'go',
  html: 'markup', java: 'java', js: 'javascript', json: 'json', jsx: 'jsx',
  md: 'markdown', py: 'python', rs: 'rust', sh: 'bash', sql: 'sql',
  ts: 'typescript', tsx: 'tsx', xml: 'markup', yaml: 'yaml', yml: 'yaml',
}

function languageForPath(path: string | null): Language {
  const extension = path?.split('.').pop()?.toLowerCase() ?? ''
  return languageByExtension[extension] ?? 'text'
}

function normalizedLines(value: string): string {
  const withoutFinalNewline = value.replace(/\r\n/g, '\n').replace(/\n$/, '')
  return withoutFinalNewline ? `${withoutFinalNewline}\n` : ''
}

function buildDiff(original: string, modified: string) {
  const changes = diffLines(normalizedLines(original), normalizedLines(modified))
  const lines: DiffLine[] = []
  let oldLine = 0
  let newLine = 0
  let added = 0
  let removed = 0

  for (const change of changes) {
    const texts = change.value.split('\n')
    if (texts[texts.length - 1] === '') texts.pop()
    for (const text of texts) {
      if (change.added) {
        added += 1
        lines.push({ kind: 'added', text, newLine: ++newLine })
      } else if (change.removed) {
        removed += 1
        lines.push({ kind: 'removed', text, oldLine: ++oldLine })
      } else {
        lines.push({ kind: 'unchanged', text, oldLine: ++oldLine, newLine: ++newLine })
      }
    }
  }
  return { lines, added, removed }
}

function ChangeCounts({ added, removed }: { added: number; removed: number }) {
  return (
    <span className="flex shrink-0 items-center gap-1 font-mono text-xs" aria-label={`${added} additions, ${removed} deletions`}>
      <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-700">+{added}</span>
      <span className="rounded bg-rose-50 px-1.5 py-0.5 text-rose-700">-{removed}</span>
    </span>
  )
}

export function CodeDiffViewerPane({
  filePath, content, originalContent, fileDiff, diffFiles, busy, onChange, onSave, onClose, onOpenFile,
}: CodeDiffViewerPaneProps) {
  const [mode, setMode] = useState<'code' | 'diff'>('code')
  const [editing, setEditing] = useState(false)
  const editorRef = useRef<HTMLTextAreaElement>(null)
  const highlightRef = useRef<HTMLPreElement>(null)
  const gutterRef = useRef<HTMLDivElement>(null)
  const dirty = filePath !== null && content !== originalContent
  const baseline = fileDiff?.file_path === filePath ? fileDiff.original : originalContent
  const currentDiff = buildDiff(baseline, content)
  const language = languageForPath(filePath)
  const fileName = filePath?.split(/[\\/]/).pop() || filePath

  useEffect(() => {
    setEditing(false)
  }, [filePath])

  useEffect(() => {
    if (editing && mode === 'code') editorRef.current?.focus()
  }, [editing, mode, filePath])

  function syncScroll() {
    const editor = editorRef.current
    if (!editor) return
    if (highlightRef.current) {
      highlightRef.current.scrollTop = editor.scrollTop
      highlightRef.current.scrollLeft = editor.scrollLeft
    }
    if (gutterRef.current) gutterRef.current.scrollTop = editor.scrollTop
  }

  return (
    <section data-ui="coding-viewer-pane" className="flex h-full min-h-0 min-w-0 flex-col border-l border-slate-200 bg-white text-slate-800" aria-label="코드 및 Diff 뷰어">
      <header className="flex min-h-14 items-center gap-3 border-b border-slate-200 px-4">
        <FileCode2 className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold" title={filePath ?? undefined}>{fileName ?? '파일을 선택하세요'}</div>
          {filePath && filePath !== fileName && <div className="truncate text-xs text-slate-500" title={filePath}>{filePath}</div>}
        </div>
        {dirty && <span className="h-2 w-2 shrink-0 rounded-full bg-amber-500" title="저장되지 않은 변경사항" aria-label="저장되지 않은 변경사항" />}
        <button type="button" onClick={onClose} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800" title="패널 닫기" aria-label="패널 닫기">
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </header>

      {diffFiles.length > 0 && (
        <nav className="max-h-40 shrink-0 overflow-auto border-b border-slate-200 py-1" aria-label="변경된 파일">
          {diffFiles.map((file) => {
            const counts = file.file_path === filePath ? currentDiff : buildDiff(file.original, file.modified)
            const selected = file.file_path === filePath
            return (
              <button key={file.file_path} type="button" disabled={busy} onClick={() => onOpenFile(file.file_path)}
                aria-current={selected ? 'true' : undefined} title={file.file_path}
                className={`flex w-full items-center gap-2 px-4 py-1.5 text-left text-xs disabled:opacity-50 ${selected ? 'bg-sky-50 font-semibold text-sky-800' : 'text-slate-600 hover:bg-slate-50'}`}>
                <FileCode2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate">{file.file_path}</span>
                <ChangeCounts added={counts.added} removed={counts.removed} />
              </button>
            )
          })}
        </nav>
      )}

      {filePath ? (
        <>
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 px-4 py-2">
            <div data-ui="coding-viewer-tabs" className="flex rounded border border-slate-200 bg-slate-50 p-0.5" role="group" aria-label="보기 모드">
              <button type="button" aria-pressed={mode === 'code'} onClick={() => setMode('code')} title="코드 보기"
                className={`flex items-center gap-1.5 rounded px-2.5 py-1 text-xs ${mode === 'code' ? 'bg-white font-semibold text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
                <Code2 className="h-3.5 w-3.5" aria-hidden="true" /> 코드 보기
              </button>
              <button type="button" aria-pressed={mode === 'diff'} onClick={() => setMode('diff')} title="Diff 비교"
                className={`flex items-center gap-1.5 rounded px-2.5 py-1 text-xs ${mode === 'diff' ? 'bg-white font-semibold text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
                <GitCompareArrows className="h-3.5 w-3.5" aria-hidden="true" /> Diff 비교
              </button>
            </div>
            <ChangeCounts added={currentDiff.added} removed={currentDiff.removed} />
            <div className="flex-1" />
            {mode === 'code' && (
              <button type="button" disabled={busy} onClick={() => setEditing(!editing)} aria-pressed={editing} title={editing ? '편집 완료' : '파일 편집'}
                aria-label={editing ? '편집 완료' : '파일 편집'} className="rounded p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-50">
                {editing ? <Check className="h-4 w-4" aria-hidden="true" /> : <Pencil className="h-4 w-4" aria-hidden="true" />}
              </button>
            )}
            <button type="button" disabled={busy || !dirty} onClick={onSave} title="파일 저장" aria-label="파일 저장"
              className="rounded p-1.5 text-sky-700 hover:bg-sky-50 disabled:opacity-40">
              <Save className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {mode === 'code' ? (
            <Highlight theme={themes.github} code={content} language={language}>
              {({ tokens, getLineProps, getTokenProps }) => (
                <div data-ui="coding-code-editor" className="flex min-h-0 flex-1 overflow-hidden font-mono text-xs leading-5">
                  <div ref={gutterRef} aria-hidden="true" className="shrink-0 overflow-hidden border-r border-slate-100 bg-slate-50 px-3 py-3 text-right text-slate-400">
                    {tokens.map((_, index) => <div key={index} className="h-5">{index + 1}</div>)}
                  </div>
                  <div className="relative min-w-0 flex-1">
                    <pre ref={highlightRef} aria-hidden={editing || undefined}
                      onScroll={(event) => { if (!editing && gutterRef.current) gutterRef.current.scrollTop = event.currentTarget.scrollTop }}
                      className={`absolute inset-0 m-0 whitespace-pre p-3 ${editing ? 'pointer-events-none overflow-hidden' : 'overflow-auto'}`}>
                      {tokens.map((line, index) => (
                        <div key={index} {...getLineProps({ line })} className="h-5">
                          {line.map((token, tokenIndex) => <span key={tokenIndex} {...getTokenProps({ token })} />)}
                        </div>
                      ))}
                    </pre>
                    {editing && <textarea ref={editorRef} value={content} onChange={(event) => onChange(event.target.value)} onScroll={syncScroll}
                      disabled={busy} aria-label={`${fileName} 편집`} spellCheck={false} wrap="off"
                      className="absolute inset-0 h-full w-full resize-none overflow-auto whitespace-pre border-0 bg-transparent p-3 font-mono text-xs leading-5 text-transparent caret-slate-900 outline-none selection:bg-sky-200/60" />}
                  </div>
                </div>
              )}
            </Highlight>
          ) : (
            <div data-ui="coding-diff-viewer" className="min-h-0 flex-1 overflow-auto font-mono text-xs leading-5" aria-label="줄별 Diff">
              <Highlight theme={themes.github} code={baseline.replace(/\r\n/g, '\n')} language={language}>
                {({ tokens: oldTokens, getTokenProps: oldTokenProps }) => (
                  <Highlight theme={themes.github} code={content.replace(/\r\n/g, '\n')} language={language}>
                    {({ tokens: newTokens, getTokenProps: newTokenProps }) => (
                      <div className="min-w-max py-2">
                        {currentDiff.lines.map((line, index) => {
                          const isRemoved = line.kind === 'removed'
                          const tokens = isRemoved ? oldTokens[(line.oldLine ?? 1) - 1] : newTokens[(line.newLine ?? 1) - 1]
                          const tokenProps = isRemoved ? oldTokenProps : newTokenProps
                          return (
                            <div key={index} className={`flex min-h-5 ${line.kind === 'added' ? 'bg-emerald-50' : isRemoved ? 'bg-rose-50' : ''}`}>
                              <span className="w-11 shrink-0 select-none px-1 text-right text-slate-400">{line.oldLine ?? ''}</span>
                              <span className="w-11 shrink-0 select-none px-1 text-right text-slate-400">{line.newLine ?? ''}</span>
                              <span className={`w-5 shrink-0 select-none text-center ${line.kind === 'added' ? 'text-emerald-700' : isRemoved ? 'text-rose-700' : 'text-slate-400'}`}>{line.kind === 'added' ? '+' : isRemoved ? '-' : ' '}</span>
                              <span className="whitespace-pre pr-4">{tokens ? tokens.map((token, tokenIndex) => <span key={tokenIndex} {...tokenProps({ token })} />) : line.text}</span>
                            </div>
                          )
                        })}
                        {currentDiff.lines.length === 0 && <div className="px-4 py-3 text-slate-400">표시할 줄이 없습니다.</div>}
                      </div>
                    )}
                  </Highlight>
                )}
              </Highlight>
            </div>
          )}
        </>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2 px-6 text-center text-sm text-slate-500">
          <FileCode2 className="h-7 w-7 text-slate-300" aria-hidden="true" />
          <span>파일을 선택하세요</span>
        </div>
      )}
    </section>
  )
}

export default CodeDiffViewerPane