import { expect, it } from 'vitest'
import { parseTree } from './tree'

it('reconstructs nested paths and ignores the truncation marker', () => {
  expect(parseTree('project/\n  src/\n    nested/\n      main.py\n    icon.png [Asset, 1 KB]\n  root.txt\n... (항목 수 제한)')).toEqual([
    { name: 'src', path: 'src', depth: 1, isDirectory: true, isAsset: false },
    { name: 'nested', path: 'src/nested', depth: 2, isDirectory: true, isAsset: false },
    { name: 'main.py', path: 'src/nested/main.py', depth: 3, isDirectory: false, isAsset: false },
    { name: 'icon.png', path: 'src/icon.png', depth: 2, isDirectory: false, isAsset: true },
    { name: 'root.txt', path: 'root.txt', depth: 1, isDirectory: false, isAsset: false },
  ])
})