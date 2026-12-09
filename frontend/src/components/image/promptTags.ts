import { DANBOORU_TAGS } from '../../data/danbooruTags'
import type { TagCategory } from '../../data/danbooruTags'

export type SuggestionLabel = TagCategory | 'LoRA'
export interface TagSuggestion { name: string; label: SuggestionLabel }

const WEIGHT_PREFIX = /^(?:\s|[([{]|-?\d+(?:\.\d+)?::)*/
const INDEX = DANBOORU_TAGS.map(tag => ({ ...tag, key: tag.name.toLowerCase() }))

export function extractTagToken(text: string, caret: number): { start: number; query: string } {
  const head = text.slice(0, caret)
  const boundary = Math.max(head.lastIndexOf(','), head.lastIndexOf('\n')) + 1
  const segment = head.slice(boundary)
  const prefix = WEIGHT_PREFIX.exec(segment)?.[0] ?? ''
  const query = segment.slice(prefix.length)
  return { start: boundary + prefix.length, query: /[:()[\]{}<>|]/.test(query) ? '' : query }
}

const normalize = (value: string) => value.toLowerCase().replace(/_/g, ' ')

export function existingTags(text: string): Set<string> {
  const tags = new Set<string>()
  for (const part of text.split(/[,\n]/)) {
    const tag = normalize(part.replace(WEIGHT_PREFIX, '').replace(/:-?\d+(?:\.\d+)?[)\]}]*$/, '').replace(/[)\]}]+$/, '').trim())
    if (tag) tags.add(tag)
  }
  return tags
}

export function suggestTags(query: string, triggers: readonly string[], existing: ReadonlySet<string>, limit = 8): TagSuggestion[] {
  const q = normalize(query)
  const needle = q.trim()
  if (needle.length < 2) return []
  const buckets: TagSuggestion[][] = [[], [], [], []]
  const seen = new Set<string>()
  const visit = (name: string, label: SuggestionLabel, rank: number) => {
    const key = name.toLowerCase()
    if (rank < 0 || seen.has(key) || key === needle || existing.has(key)) return
    seen.add(key)
    buckets[rank].push({ name, label })
  }
  for (const name of triggers) if (name.toLowerCase().includes(needle)) visit(name, 'LoRA', 0)
  for (const { name, key, category } of INDEX) {
    visit(name, category, key.startsWith(q) ? 1 : key.includes(` ${needle}`) ? 2 : key.includes(needle) ? 3 : -1)
  }
  return buckets.flat().slice(0, limit)
}
