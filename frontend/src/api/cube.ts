import { request } from './client'

export type CubeState = number[]
export type CubeSolverMethod = 'shortest' | 'cfop' | 'roux'
export interface CubeSolutionSection {
  id: string
  title: string
  moves: string[]
}

export interface CubeSolution {
  solved: boolean
  moves: string[]
  sections?: CubeSolutionSection[]
  steps: number
  nodes_expanded: number
  elapsed_ms: number
  step_states: CubeState[]
}

export const cubeApi = {
  scramble: (depth: number) => request<{ state: CubeState; scramble_moves: string[] }>('/api/cube/scramble', 'POST', { depth }),
  applyMoves: (state: CubeState, moves: string[]) => request<{ state: CubeState; is_solved: boolean }>('/api/cube/apply-moves', 'POST', { state, moves }),
  solve: (state: CubeState, method: CubeSolverMethod = 'shortest') => request<CubeSolution>('/api/cube/solve', 'POST', { state, method }),
  explain: (state: CubeState, moves: string[], question?: string) => request<{ explanation: string }>('/api/cube/explain', 'POST', { state, moves, question: question || null }),
}