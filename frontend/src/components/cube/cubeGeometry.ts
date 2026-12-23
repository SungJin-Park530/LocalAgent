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
  if (move[0] === 'x' || move[0] === 'y' || move[0] === 'z') {
    const positiveFace: Record<string, Face> = { x: 'R', y: 'U', z: 'F' }
    const sourceFace = FACES.indexOf(positiveFace[move[0]])
    const centers = FACES.map((_, index) => Math.floor(orientation[index * 9 + 4] / 9))
    const destinationFaceIndex = toCanonical ? centers[sourceFace] : centers.indexOf(sourceFace)
    const destinationFace = FACES[destinationFaceIndex]
    const axis = destinationFace === 'U' || destinationFace === 'D' ? 'y'
      : destinationFace === 'R' || destinationFace === 'L' ? 'x' : 'z'
    const positive = destinationFace === 'U' || destinationFace === 'R' || destinationFace === 'F'
    const suffix = move.slice(1)
    const adjustedSuffix = suffix === '2' || positive ? suffix : suffix === "'" ? '' : "'"
    return axis + adjustedSuffix
  }
  const sliceBasis: Record<string, Face> = { M: 'L', E: 'D', S: 'F' }
  const slice = sliceBasis[move[0]]
  if (slice) {
    const sourceFace = FACES.indexOf(slice)
    const centers = FACES.map((_, index) => Math.floor(orientation[index * 9 + 4] / 9))
    const destinationFace = toCanonical ? centers[sourceFace] : centers.indexOf(sourceFace)
    const destination = FACES[destinationFace]
    const resultSlice = destination === 'L' || destination === 'R' ? 'M'
      : destination === 'U' || destination === 'D' ? 'E' : 'S'
    const reverse = destination === 'R' || destination === 'U' || destination === 'B'
    const suffix = move.slice(1)
    const adjustedSuffix = suffix === '2' || !reverse ? suffix : suffix === "'" ? '' : "'"
    return resultSlice + adjustedSuffix
  }
  const isWide = move[0] === move[0].toLowerCase()
  const sourceFace = FACES.indexOf(move[0].toUpperCase() as Face)
  const centers = FACES.map((_, index) => Math.floor(orientation[index * 9 + 4] / 9))
  const destinationFace = toCanonical ? centers[sourceFace] : centers.indexOf(sourceFace)
  const face = isWide ? FACES[destinationFace].toLowerCase() : FACES[destinationFace]
  return face + move.slice(1)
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

export function layerAtMove(move: string, position: Position): boolean {
  if (move[0] === 'x' || move[0] === 'y' || move[0] === 'z') return true
  if (move[0] === 'M') return position[0] === 0
  if (move[0] === 'E') return position[1] === 0
  if (move[0] === 'S') return position[2] === 0
  if (move[0] !== move[0].toLowerCase()) return faceAt(move[0] as Face, position)
  const [x, y, z] = position
  switch (move[0]) {
    case 'u': return y >= 0
    case 'r': return x >= 0
    case 'f': return z >= 0
    case 'd': return y <= 0
    case 'l': return x <= 0
    case 'b': return z <= 0
    default: return false
  }
}

export function guideFaceForMove(move: string): Face | null {
  if (move[0] === 'M') return 'L'
  if (move[0] === 'E') return 'D'
  if (move[0] === 'S') return 'F'
  if (move[0] === 'x' || move[0] === 'y' || move[0] === 'z') return null
  return move[0].toUpperCase() as Face
}

export function highlightForMove(move: string): { position: Position; size: Position } | null {
  if (move[0] === 'x' || move[0] === 'y' || move[0] === 'z') return null
  const slice = move[0] === 'M' || move[0] === 'E' || move[0] === 'S'
  const wide = move[0] === move[0].toLowerCase()
  const face = slice ? ({ M: 'L', E: 'D', S: 'F' } as const)[move[0] as 'M' | 'E' | 'S'] : move[0].toUpperCase() as Face
  const axis = face === 'U' || face === 'D' ? 1 : face === 'R' || face === 'L' ? 0 : 2
  const positive = face === 'U' || face === 'R' || face === 'F'
  const position: Position = [0, 0, 0]
  const size: Position = [3.08, 3.08, 3.08]
  position[axis] = slice ? 0 : (positive ? 1 : -1) * (wide ? 0.5 : 1)
  size[axis] = wide ? 2.08 : 1.08
  return { position, size }
}

export function inverseMove(move: string): string {
  return move.endsWith('2') ? move : move.endsWith("'") ? move[0] : `${move}'`
}

export function rotationForMove(move: string): { axis: 'x' | 'y' | 'z'; angle: number } {
  if (move[0] === 'x' || move[0] === 'y' || move[0] === 'z') {
    const angle = -(move.endsWith("'") ? -1 : 1) * (move.endsWith('2') ? Math.PI : Math.PI / 2)
    return { axis: move[0], angle }
  }
  const face = (move[0] === 'M' ? 'L' : move[0] === 'E' ? 'D' : move[0] === 'S' ? 'F' : move[0].toUpperCase()) as Face
  const axis = face === 'U' || face === 'D' ? 'y' : face === 'R' || face === 'L' ? 'x' : 'z'
  const sign = face === 'D' || face === 'L' || face === 'B' ? -1 : 1
  const angle = -sign * (move.endsWith("'") ? -1 : 1) * (move.endsWith('2') ? Math.PI : Math.PI / 2)
  return { axis, angle }
}