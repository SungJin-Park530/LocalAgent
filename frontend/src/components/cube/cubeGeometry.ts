export type Face = 'U' | 'R' | 'F' | 'D' | 'L' | 'B'
export type Position = [number, number, number]

export const SOLVED_STATE = Array.from({ length: 54 }, (_, index) => Math.floor(index / 9))
export const FACES: Face[] = ['U', 'R', 'F', 'D', 'L', 'B']
export const COLORS = ['#f4f4ed', '#d62c36', '#159c68', '#f7d643', '#f58427', '#3065d7']

export function stickerIndex(face: Face, [x, y, z]: Position): number {
  const [row, col] = face === 'U' ? [z + 1, x + 1]
    : face === 'R' ? [1 - y, 1 - z]
      : face === 'F' ? [1 - y, x + 1]
        : face === 'D' ? [1 - z, x + 1]
          : face === 'L' ? [1 - y, z + 1]
            : [1 - y, 1 - x]
  return FACES.indexOf(face) * 9 + row * 3 + col
}

export function faceAt(face: Face, [x, y, z]: Position): boolean {
  return face === 'U' ? y === 1 : face === 'R' ? x === 1 : face === 'F' ? z === 1
    : face === 'D' ? y === -1 : face === 'L' ? x === -1 : z === -1
}

export function inverseMove(move: string): string {
  return move.endsWith('2') ? move : move.endsWith("'") ? move[0] : `${move}'`
}

export function rotationForMove(move: string): { axis: 'x' | 'y' | 'z'; angle: number } {
  const face = move[0] as Face
  const axis = face === 'U' || face === 'D' ? 'y' : face === 'R' || face === 'L' ? 'x' : 'z'
  const sign = face === 'D' || face === 'L' || face === 'B' ? -1 : 1
  const angle = -sign * (move.endsWith("'") ? -1 : 1) * (move.endsWith('2') ? Math.PI : Math.PI / 2)
  return { axis, angle }
}