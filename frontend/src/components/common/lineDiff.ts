import { diffLines } from 'diff'

export type DiffLine = { kind: 'added' | 'removed' | 'unchanged'; text: string; oldLine?: number; newLine?: number }

function normalizedLines(value: string): string {
  const withoutFinalNewline = value.replace(/\r\n/g, '\n').replace(/\n$/, '')
  return withoutFinalNewline ? `${withoutFinalNewline}\n` : ''
}

export function buildDiff(original: string, modified: string) {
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