import { Children, isValidElement, useState } from 'react'
import type { ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Check, Copy } from 'lucide-react'

function textContent(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textContent).join('')
  if (isValidElement<{ children?: ReactNode }>(node)) return textContent(node.props.children)
  return ''
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const [status, setStatus] = useState<'idle' | 'copied' | 'error'>('idle')
  const text = Children.toArray(children).map(textContent).join('')

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setStatus('copied')
    } catch {
      setStatus('error')
    }
  }

  return <div className="relative my-3 min-w-0">
    <button type="button" onClick={() => void copy()} title="코드 복사" aria-label="코드 복사" className="absolute right-2 top-2 inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-xs text-slate-600 hover:bg-slate-100">
      {status === 'copied' ? <Check size={14} /> : <Copy size={14} />} {status === 'copied' ? '복사됨' : '복사'}
    </button>
    {status === 'error' && <span role="alert" className="absolute right-2 top-9 rounded bg-white px-1 text-xs text-red-700">복사 실패</span>}
    <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-slate-50 p-3 pr-20 font-mono text-xs leading-5 text-slate-800 [&_code]:bg-transparent [&_code]:p-0">{children}</pre>
  </div>
}

export function MarkdownRenderer({ content }: { content: string }) {
  return <div className="min-w-0 break-words text-sm leading-6 text-slate-800">
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
      h1: ({ node: _node, ...props }) => <h1 className="mb-1.5 mt-3 text-xl font-semibold" {...props} />,
      h2: ({ node: _node, ...props }) => <h2 className="mb-1.5 mt-3 text-lg font-semibold" {...props} />,
      h3: ({ node: _node, ...props }) => <h3 className="mb-1.5 mt-3 text-base font-semibold" {...props} />,
      p: ({ node: _node, ...props }) => <p className="my-2 whitespace-pre-wrap" {...props} />,
      ul: ({ node: _node, ...props }) => <ul className="my-2 list-disc space-y-1 pl-5" {...props} />,
      ol: ({ node: _node, ...props }) => <ol className="my-2 list-decimal space-y-1 pl-5" {...props} />,
      li: ({ node: _node, ...props }) => <li className="pl-0.5" {...props} />,
      blockquote: ({ node: _node, ...props }) => <blockquote className="my-3 border-l-2 border-sky-300 pl-4 text-slate-600" {...props} />,
      a: ({ node: _node, ...props }) => <a className="break-all text-sky-700 underline hover:text-sky-900" {...props} />,
      table: ({ node: _node, ...props }) => <div className="my-3 overflow-x-auto"><table className="w-full border-collapse border border-slate-200 text-left" {...props} /></div>,
      thead: ({ node: _node, ...props }) => <thead className="bg-slate-50" {...props} />,
      tbody: ({ node: _node, ...props }) => <tbody {...props} />,
      tr: ({ node: _node, ...props }) => <tr className="border border-slate-200" {...props} />,
      th: ({ node: _node, ...props }) => <th className="border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-semibold" {...props} />,
      td: ({ node: _node, ...props }) => <td className="border border-slate-200 px-3 py-1.5 text-sm" {...props} />,
      pre: ({ node: _node, children }) => <CodeBlock>{children}</CodeBlock>,
      code: ({ node, className, ...props }) => <code className={node?.position?.start.line !== node?.position?.end.line || className?.startsWith('language-') ? `font-mono ${className ?? ''}` : 'rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800'} {...props} />,
    }}>{content}</ReactMarkdown>
  </div>
}