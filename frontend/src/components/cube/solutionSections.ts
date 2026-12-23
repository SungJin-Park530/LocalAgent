import type { CubeSolution, CubeSolutionSection } from '../../api/cube'

export function solutionSections(solution: Pick<CubeSolution, 'moves' | 'sections'>): Array<CubeSolutionSection & { start: number }> {
  const groupedMoves = solution.sections?.flatMap(section => section.moves)
  const sections = groupedMoves && groupedMoves.length === solution.moves.length && groupedMoves.every((move, index) => move === solution.moves[index])
    ? solution.sections!
    : [{ id: 'ai-solution', title: 'AI 해법', moves: solution.moves }]
  let start = 0
  return sections.map(section => {
    const result = { ...section, start }
    start += section.moves.length
    return result
  })
}

export function sectionLabel(section: CubeSolutionSection): string {
  const stage = section.id.toLowerCase() === 'oll' || section.title.toUpperCase() === 'OLL'
    ? 'OLL'
    : section.id.toLowerCase() === 'pll' || section.title.toUpperCase() === 'PLL'
      ? 'PLL'
      : null
  if (!stage) return section.title

  const caseId = section.meta?.case_id
  const caseName = section.meta?.case_name?.trim()
  const isSkip = caseName?.toLowerCase() === 'skip' || (!section.moves.length && caseId == null && !caseName)
  if (isSkip) return `${stage} Skip`
  if (stage === 'OLL' && caseId != null) return caseName ? `${stage} ${caseId} · ${caseName}` : `${stage} ${caseId}`
  if (caseName) return `${stage} · ${caseName}`
  return section.title
}