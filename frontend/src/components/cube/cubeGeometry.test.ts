import { describe, expect, it } from 'vitest'
import {
  IDENTITY_ORIENTATION,
  guideFaceForMove,
  highlightForMove,
  layerAtMove,
  orientedMove,
  rotateOrientation,
  rotationForMove,
} from './cubeGeometry'

const positions = Array.from({ length: 27 }, (_, index) => {
  const x = Math.floor(index / 9) - 1
  const y = Math.floor(index / 3) % 3 - 1
  const z = index % 3 - 1
  return [x, y, z] as [number, number, number]
}).filter(([x, y, z]) => x !== 0 || y !== 0 || z !== 0)

describe('slice moves', () => {
  it.each([
    ['M', 'L', 0],
    ['E', 'D', 1],
    ['S', 'F', 2],
  ] as const)('%s selects and rotates its central layer', (move, reference, axis) => {
    const layer = positions.filter(position => layerAtMove(move, position))
    expect(layer).toHaveLength(8)
    expect(layer.every(position => position[axis] === 0)).toBe(true)
    expect(rotationForMove(move)).toEqual(rotationForMove(reference))
    expect(guideFaceForMove(move)).toBe(reference)
  })

  it('maps slice notation through every whole-cube orientation and back', () => {
    const moves = ['M', "M'", 'M2', 'E', "E'", 'E2', 'S', "S'", 'S2']
    const orientations = ['x', "x'", 'y', "y'", 'z', "z'"].map(move => rotateOrientation(IDENTITY_ORIENTATION, move))
    for (const orientation of orientations) {
      for (const move of moves) {
        const canonical = orientedMove(move, orientation, true)
        expect(orientedMove(canonical, orientation, false)).toBe(move)
      }
    }
  })

  it('sizes layer highlights for face, wide, and slice turns but not whole rotations', () => {
    expect(highlightForMove('R')).toEqual({ position: [1, 0, 0], size: [1.08, 3.08, 3.08] })
    expect(highlightForMove('r')).toEqual({ position: [0.5, 0, 0], size: [2.08, 3.08, 3.08] })
    expect(highlightForMove('M')).toEqual({ position: [0, 0, 0], size: [1.08, 3.08, 3.08] })
    expect(highlightForMove('x')).toBeNull()
  })

  it.each(['x', 'y', 'z', "x'", 'y2', "z'"])('%s selects the whole cube for animation and scrubbing', move => {
    expect(positions.every(position => layerAtMove(move, position))).toBe(true)
    expect(layerAtMove(move, [0, 0, 0])).toBe(true)
  })

  it('uses the whole-cube axis and maps rotations through view orientation', () => {
    expect(rotationForMove('x')).toEqual({ axis: 'x', angle: -Math.PI / 2 })
    expect(rotationForMove("y'")).toEqual({ axis: 'y', angle: Math.PI / 2 })
    expect(rotationForMove('z2')).toEqual({ axis: 'z', angle: -Math.PI })
    const orientations = ['x', "x'", 'y', "y'", 'z', "z'"].map(move => rotateOrientation(IDENTITY_ORIENTATION, move))
    for (const orientation of orientations) {
      for (const move of ['x', "x'", 'x2', 'y', "y'", 'z2']) {
        const canonical = orientedMove(move, orientation, true)
        expect(orientedMove(canonical, orientation, false)).toBe(move)
      }
    }
  })
})
