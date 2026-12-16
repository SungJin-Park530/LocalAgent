import { useRef } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { OrbitControls, RoundedBox } from '@react-three/drei'
import type { Group } from 'three'
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib'
import { ScanEye } from 'lucide-react'
import { COLORS, FACES, faceAt, rotationForMove, stickerIndex } from './cubeGeometry'
import type { Face, Position } from './cubeGeometry'
import { CAMERA_POSITION, resetCameraView } from './cameraView'

const FACE_TRANSFORMS: Record<Face, { position: Position; rotation: Position }> = {
  U: { position: [0, 0.486, 0], rotation: [-Math.PI / 2, 0, 0] },
  R: { position: [0.486, 0, 0], rotation: [0, Math.PI / 2, 0] },
  F: { position: [0, 0, 0.486], rotation: [0, 0, 0] },
  D: { position: [0, -0.486, 0], rotation: [Math.PI / 2, 0, 0] },
  L: { position: [-0.486, 0, 0], rotation: [0, -Math.PI / 2, 0] },
  B: { position: [0, 0, -0.486], rotation: [0, Math.PI, 0] },
}

const POSITIONS: Position[] = []
for (let x = -1; x <= 1; x++) for (let y = -1; y <= 1; y++) for (let z = -1; z <= 1; z++) {
  if (x !== 0 || y !== 0 || z !== 0) POSITIONS.push([x, y, z])
}

export interface CubeAnimation { move: string; duration: number; id: number }

export function ProceduralCubie({ position, state }: { position: Position; state: number[] }) {
  return <group position={position}>
    <RoundedBox args={[0.97, 0.97, 0.97]} radius={0.075} smoothness={3}>
      <meshStandardMaterial color="#161a1c" roughness={0.43} />
    </RoundedBox>
    {FACES.filter(face => faceAt(face, position)).map(face => <RoundedBox key={face} args={[0.78, 0.78, 0.025]} radius={0.055} smoothness={3} position={FACE_TRANSFORMS[face].position} rotation={FACE_TRANSFORMS[face].rotation}>
      <meshStandardMaterial color={COLORS[state[stickerIndex(face, position)]]} roughness={0.35} />
    </RoundedBox>)}
  </group>
}

function RotatingLayer({ animation, state, onComplete }: { animation: CubeAnimation; state: number[]; onComplete: (id: number) => void }) {
  const group = useRef<Group>(null)
  const elapsed = useRef(0)
  const completed = useRef(false)
  const face = animation.move[0] as Face
  const { axis, angle } = rotationForMove(animation.move)
  useFrame((_, delta) => {
    if (!group.current || completed.current) return
    elapsed.current += delta
    const progress = Math.min(elapsed.current / animation.duration, 1)
    group.current.rotation[axis] = angle * (progress * progress * (3 - 2 * progress))
    if (progress === 1) { completed.current = true; onComplete(animation.id) }
  })
  return <group ref={group}>{POSITIONS.filter(position => faceAt(face, position)).map(position => <ProceduralCubie key={position.join(',')} position={position} state={state} />)}</group>
}

export function CubeViewer({ state, animation, onAnimationComplete }: { state: number[]; animation: CubeAnimation | null; onAnimationComplete: (id: number) => void }) {
  const activeFace = animation?.move[0] as Face | undefined
  const controls = useRef<OrbitControlsImpl>(null)
  return <div data-ui="cube-viewer" className="cube-viewer">
    <button data-ui="cube-camera-reset-btn" type="button" className="cube-camera-reset" title="시점 초기화" aria-label="시점 초기화" onClick={() => { if (controls.current) resetCameraView(controls.current) }}><ScanEye size={16} /></button>
    <Canvas camera={{ position: CAMERA_POSITION, fov: 36 }} dpr={[1, 2]}>
      <ambientLight intensity={1.6} />
      <directionalLight position={[5, 8, 6]} intensity={2.2} />
      <directionalLight position={[-5, -2, -4]} intensity={0.7} />
      {POSITIONS.filter(position => !activeFace || !faceAt(activeFace, position)).map(position => <ProceduralCubie key={position.join(',')} position={position} state={state} />)}
      {animation && <RotatingLayer key={animation.id} animation={animation} state={state} onComplete={onAnimationComplete} />}
      <OrbitControls ref={controls} makeDefault enableDamping minDistance={4.5} maxDistance={14} />
    </Canvas>
  </div>
}