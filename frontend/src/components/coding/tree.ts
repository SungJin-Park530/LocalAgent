export interface TreeEntry {
  name: string
  path: string
  depth: number
  isDirectory: boolean
  isAsset: boolean
}

export function parseTree(tree: string): TreeEntry[] {
  const parents: string[] = []
  const entries: TreeEntry[] = []
  for (const line of tree.split('\n').slice(1)) {
    if (!line.startsWith('  ')) continue
    const depth = Math.floor((line.length - line.trimStart().length) / 2)
    const label = line.trim()
    const isAsset = / \[Asset, [^\]]+\]$/.test(label)
    const name = label.replace(/ \[Asset, [^\]]+\]$/, '').replace(/\/$/, '')
    if (!name || depth < 1) continue
    const isDirectory = label.endsWith('/')
    parents.length = depth - 1
    const path = [...parents, name].join('/')
    entries.push({ name, path, depth, isDirectory, isAsset })
    if (isDirectory) parents[depth - 1] = name
  }
  return entries
}