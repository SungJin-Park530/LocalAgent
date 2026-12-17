export type Face = 'U' | 'R' | 'F' | 'D' | 'L' | 'B'
export type Position = [number, number, number]

export const SOLVED_STATE = Array.from({ length: 54 }, (_, index) => Math.floor(index / 9))
export const FACES: Face[] = ['U', 'R', 'F', 'D', 'L', 'B']
export const COLORS = ['#f4f4ed', '#d62c36', '#159c68', '#f7d643', '#f58427', '#3065d7']
export const FACE_NORMALS: Record<Face, Position> = {
  U: [0, 1, 0], R: [1, 0, 0], F: [0, 0, 1], D: [0, -1, 0], L: [-1, 0, 0], B: [0, 0, -1],
}
export const IDENTITY_ORIENTATION = Array.from({ length: 54 }, (_, index) => index)

export function stickerPosition(face: Face, row: number, col: number): Position {
  return face === 'U' ? [col - 1, 1, row - 1] : face === 'R' ? [1, 1 - row, 1 - col]
    : face === 'F' ? [col - 1, 1 - row, 1] : face === 'D' ? [col - 1, -1, 1 - row]
      : face === 'L' ? [-1, 1 - row, col - 1] : [1 - col, 1 - row, -1]
}

export function rotateOrientation(orientation: number[], move: string): number[] {
  const axis = move[0]
  const inverse = move.endsWith("'")
  const rotate = ([x, y, z]: Position): Position => axis === 'x'
    ? inverse ? [x, -z, y] : [x, z, -y]
    : axis === 'y' ? inverse ? [z, y, -x] : [-z, y, x]
      : inverse ? [-y, x, z] : [y, -x, z]
  const result = Array<number>(54)
  FACES.forEach(face => {
    const normal = rotate(FACE_NORMALS[face])
    const destinationFace = FACES.find(candidate => FACE_NORMALS[candidate].every((value, index) => value === normal[index]))!
    for (let row = 0; row < 3; row++) for (let col = 0; col < 3; col++) {
      const source = FACES.indexOf(face) * 9 + row * 3 + col
      result[stickerIndex(destinationFace, rotate(stickerPosition(face, row, col)))] = orientation[source]
    }
  })
  return result
}

export function orientedState(state: number[], orientation: number[]): number[] {
  return orientation.map(index => state[index])
}

export function orientedMove(move: string, orientation: number[], toCanonical: boolean): string {
  const sourceFace = FACES.indexOf(move[0] as Face)
  const centers = FACES.map((_, index) => Math.floor(orientation[index * 9 + 4] / 9))
  const destinationFace = toCanonical ? centers[sourceFace] : centers.indexOf(sourceFace)
  return FACES[destinationFace] + move.slice(1)
}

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