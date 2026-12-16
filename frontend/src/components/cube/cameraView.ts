import type { OrbitControls } from 'three-stdlib'
import type { Position } from './cubeGeometry'

export const CAMERA_POSITION: Position = [5.4, 4.5, 6.5]

export function resetCameraView(controls: OrbitControls) {
  const damping = controls.enableDamping
  controls.enableDamping = false
  try {
    controls.update()
    controls.target.set(0, 0, 0)
    controls.object.position.set(...CAMERA_POSITION)
    controls.update()
  } finally {
    controls.enableDamping = damping
  }
}