import { request } from './client'

export type CubeState = number[]
export type CubeSolverMethod = 'shortest' | 'cfop' | 'roux'
export type CubeSolveOrientation = 'yellow_top' | 'white_top' | 'color_neutral'
export interface CubeSolutionSection {
  id: string
  title: string
  moves: string[]
  meta?: {
    case_id?: number | string | null
    case_name?: string | null
  }
}

export interface CubeSolution {
  solved: boolean
  moves: string[]
  sections?: CubeSolutionSection[]
  pre_rotation?: string[]
  steps: number
  nodes_expanded: number
  elapsed_ms: number
  step_states: CubeState[]
}

export const cubeApi = {
  scramble: (depth: number) => request<{ state: CubeState; scramble_moves: string[] }>('/api/cube/scramble', 'POST', { depth }),
  applyMoves: (state: CubeState, moves: string[]) => request<{ state: CubeState; is_solved: boolean }>('/api/cube/apply-moves', 'POST', { state, moves }),
  solve: (state: CubeState, method: CubeSolverMethod = 'shortest', orientation: CubeSolveOrientation = 'yellow_top') => request<CubeSolution>('/api/cube/solve', 'POST', { state, method, orientation }),
  explain: (state: CubeState, moves: string[], question?: string) => request<{ explanation: string }>('/api/cube/explain', 'POST', { state, moves, question: question || null }),
}