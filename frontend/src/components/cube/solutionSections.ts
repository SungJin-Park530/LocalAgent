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