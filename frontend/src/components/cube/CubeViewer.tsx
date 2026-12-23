import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { OrbitControls, RoundedBox } from '@react-three/drei'
import { BackSide, BoxGeometry, ConeGeometry, DoubleSide, EdgesGeometry, Quaternion, Shape, TorusGeometry, Vector3 } from 'three'
import type { Group } from 'three'
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib'
import { LockKeyhole, ScanEye, UnlockKeyhole } from 'lucide-react'
import { COLORS, FACES, FACE_NORMALS, faceAt, guideFaceForMove, highlightForMove, layerAtMove, rotationForMove, stickerIndex, stickerPosition } from './cubeGeometry'
import type { Face, Position } from './cubeGeometry'
import { CAMERA_POSITION, resetCameraView } from './cameraView'
import { VisualOptionsPanel } from './VisualOptionsPanel'
import { readVisualOptions, VISUAL_OPTIONS_KEY } from './visualOptions'
import type { VisualOptions } from './visualOptions'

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
const ALL_POSITIONS: Position[] = [...POSITIONS, [0, 0, 0]]

function movePositions(move: string): Position[] {
  if (move[0] === 'x' || move[0] === 'y' || move[0] === 'z') return ALL_POSITIONS
  return POSITIONS.filter(position => layerAtMove(move, position))
}

export interface CubeAnimation { move: string; duration: number; id: number }
export interface CubeScrub { move: string; fraction: number }

const GUIDE_ARC = Math.PI * 1.5
const GUIDE_BODY = new TorusGeometry(0.92, 0.045, 10, 48, GUIDE_ARC)
const GUIDE_TIP = new ConeGeometry(0.14, 0.33, 16)
const PROJECTION_STICKER = new Shape()
PROJECTION_STICKER.moveTo(-0.335, -0.39)
PROJECTION_STICKER.lineTo(0.335, -0.39)
PROJECTION_STICKER.quadraticCurveTo(0.39, -0.39, 0.39, -0.335)
PROJECTION_STICKER.lineTo(0.39, 0.335)
PROJECTION_STICKER.quadraticCurveTo(0.39, 0.39, 0.335, 0.39)
PROJECTION_STICKER.lineTo(-0.335, 0.39)
PROJECTION_STICKER.quadraticCurveTo(-0.39, 0.39, -0.39, 0.335)
PROJECTION_STICKER.lineTo(-0.39, -0.335)
PROJECTION_STICKER.quadraticCurveTo(-0.39, -0.39, -0.335, -0.39)

function faceQuaternion(face: Face): Quaternion {
  return new Quaternion().setFromUnitVectors(new Vector3(0, 0, 1), new Vector3(...FACE_NORMALS[face]))
}

function ArrowPart({ geometry, outline, color }: { geometry: TorusGeometry | ConeGeometry; outline: boolean; color: string }) {
  return <>
    {outline && <mesh geometry={geometry} renderOrder={9}>
      <shaderMaterial side={BackSide} transparent depthWrite={false} depthTest toneMapped={false}
        vertexShader={'void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position + normal * 0.035, 1.0); }'}
        fragmentShader={'void main() { gl_FragColor = vec4(0.055, 0.065, 0.07, 1.0); }'} />
    </mesh>}
    <mesh geometry={geometry} renderOrder={10}>
      <meshBasicMaterial color={color} transparent opacity={0.85} depthWrite={false} depthTest toneMapped={false} side={DoubleSide} />
    </mesh>
  </>
}

function RotationGuide({ face, move, distance, options }: { face: Face; move: string; distance: number; options: VisualOptions }) {
  const clockwise = !move.endsWith("'")
  const start = clockwise ? -Math.PI * 1.25 : -Math.PI * 0.25
  const arc = GUIDE_ARC
  const tipAngle = clockwise ? start : start + arc
  const radius = 0.92
  const normal = FACE_NORMALS[face]
  return <group position={normal.map(value => value * distance) as Position} quaternion={faceQuaternion(face)}>
    <group rotation={[0, 0, start]}><ArrowPart geometry={GUIDE_BODY} outline={options.outline} color={options.arrowColor} /></group>
    <group position={[radius * Math.cos(tipAngle), radius * Math.sin(tipAngle), 0]} rotation={[0, 0, tipAngle + (clockwise ? Math.PI : 0)]}><ArrowPart geometry={GUIDE_TIP} outline={options.outline} color={options.arrowColor} /></group>
  </group>
}

function RotationLayerHighlight({ move, color }: { move: string; color: string }) {
  const highlight = highlightForMove(move)
  const sizeKey = highlight?.size.join(',') ?? ''
  const geometry = useMemo(() => highlight ? new BoxGeometry(...highlight.size) : null, [sizeKey])
  const edges = useMemo(() => geometry ? new EdgesGeometry(geometry) : null, [geometry])
  useEffect(() => () => { geometry?.dispose(); edges?.dispose() }, [geometry, edges])
  if (!highlight || !geometry || !edges) return null
  return <group position={highlight.position}>
    <mesh geometry={geometry} renderOrder={8}>
      <meshBasicMaterial color={color} transparent opacity={0.16} depthWrite={false} depthTest={false} side={DoubleSide} />
    </mesh>
    <lineSegments geometry={edges} renderOrder={9}>
      <lineBasicMaterial color={color} transparent opacity={0.7} depthWrite={false} depthTest={false} />
    </lineSegments>
  </group>
}

function ProjectionPlane({ face, state, move, options }: { face: Face; state: number[]; move: string | null; options: VisualOptions }) {
  const group = useRef<Group>(null)
  const normal = new Vector3(...FACE_NORMALS[face])
  const quaternion = faceQuaternion(face)
  const inverse = quaternion.clone().invert()
  useFrame(({ camera }) => {
    if (group.current) group.current.visible = camera.position.dot(normal) < -0.001
  })
  return <group ref={group} visible={false}>
    <group position={FACE_NORMALS[face].map(value => value * options.projectionDistance) as Position} quaternion={quaternion}>
      <RoundedBox args={[2.97, 2.97, 0.06]} radius={0.025} smoothness={3} renderOrder={1}>
        <meshBasicMaterial color="#161a1c" transparent={false} depthWrite depthTest toneMapped={false} />
      </RoundedBox>
      {Array.from({ length: 9 }, (_, index) => {
        const position = stickerPosition(face, Math.floor(index / 3), index % 3)
        const local = new Vector3(...position).applyQuaternion(inverse)
        return <mesh key={index} position={[local.x, local.y, -0.031]} renderOrder={1}>
          <shapeGeometry args={[PROJECTION_STICKER]} />
          <meshBasicMaterial color={COLORS[state[FACES.indexOf(face) * 9 + index]]} transparent={false} depthWrite depthTest toneMapped={false} side={DoubleSide} />
        </mesh>
      })}
    </group>
    {options.arrows && move && guideFaceForMove(move) === face && <RotationGuide face={face} move={move} distance={options.projectionDistance - 0.26} options={options} />}
  </group>
}

export function ProceduralCubie({ position, state }: { position: Position; state: number[] }) {
  return <group position={position}>
    <RoundedBox args={[0.97, 0.97, 0.97]} radius={0.075} smoothness={3}>
      <meshStandardMaterial color="#161a1c" roughness={0.43} transparent={false} depthWrite depthTest />
    </RoundedBox>
    {FACES.filter(face => faceAt(face, position)).map(face => <RoundedBox key={face} args={[0.78, 0.78, 0.025]} radius={0.055} smoothness={3} position={FACE_TRANSFORMS[face].position} rotation={FACE_TRANSFORMS[face].rotation}>
      <meshStandardMaterial color={COLORS[state[stickerIndex(face, position)]]} roughness={0.35} transparent={false} depthWrite depthTest />
    </RoundedBox>)}
  </group>
}

function RotatingLayer({ animation, state, onComplete }: { animation: CubeAnimation; state: number[]; onComplete: (id: number) => void }) {
  const group = useRef<Group>(null)
  const elapsed = useRef(0)
  const completed = useRef(false)
  const move = animation.move
  const { axis, angle } = rotationForMove(animation.move)
  useFrame((_, delta) => {
    if (!group.current || completed.current) return
    elapsed.current += delta
    const progress = Math.min(elapsed.current / animation.duration, 1)
    group.current.rotation[axis] = angle * (progress * progress * (3 - 2 * progress))
    if (progress === 1) { completed.current = true; onComplete(animation.id) }
  })
  return <group ref={group}>{movePositions(move).map(position => <ProceduralCubie key={position.join(',')} position={position} state={state} />)}</group>
}

function ScrubLayer({ scrub, state }: { scrub: CubeScrub; state: number[] }) {
  const move = scrub.move
  const { axis, angle } = rotationForMove(scrub.move)
  const rotation: Position = [0, 0, 0]
  rotation[axis === 'x' ? 0 : axis === 'y' ? 1 : 2] = angle * scrub.fraction
  return <group rotation={rotation}>{movePositions(move).map(position => <ProceduralCubie key={position.join(',')} position={position} state={state} />)}</group>
}

export function CubeViewer({ state, animation, scrub = null, onAnimationComplete, cameraLocked, onCameraLockChange, hoverMove }: { state: number[]; animation: CubeAnimation | null; scrub?: CubeScrub | null; onAnimationComplete: (id: number) => void; cameraLocked: boolean; onCameraLockChange: (value: boolean) => void; hoverMove: string | null }) {
  const activeMove = scrub?.move ?? animation?.move
  const controls = useRef<OrbitControlsImpl>(null)
  const [options, setOptions] = useState(readVisualOptions)
  useEffect(() => {
    try { localStorage.setItem(VISUAL_OPTIONS_KEY, JSON.stringify(options)) } catch {}
  }, [options])
  return <div data-ui="cube-viewer" className="cube-viewer">
    <div data-ui="cube-viewer-controls" className="cube-viewer-controls">
      <VisualOptionsPanel options={options} onChange={setOptions} />
      <button data-ui="cube-camera-lock-btn" type="button" className="cube-camera-reset" title={cameraLocked ? '카메라 잠금 해제' : '카메라 잠금'} aria-label="카메라 잠금" aria-pressed={cameraLocked} onClick={() => onCameraLockChange(!cameraLocked)}>{cameraLocked ? <LockKeyhole size={16} /> : <UnlockKeyhole size={16} />}</button>
      <button data-ui="cube-camera-reset-btn" type="button" className="cube-camera-reset" title="시점 초기화" aria-label="시점 초기화" onClick={() => { if (controls.current) resetCameraView(controls.current) }}><ScanEye size={16} /></button>
    </div>
    <Canvas camera={{ position: CAMERA_POSITION, fov: 36 }} dpr={[1, 2]}>
      <ambientLight intensity={1.6} />
      <directionalLight position={[5, 8, 6]} intensity={2.2} />
      <directionalLight position={[-5, -2, -4]} intensity={0.7} />
      {POSITIONS.filter(position => !activeMove || !layerAtMove(activeMove, position)).map(position => <ProceduralCubie key={position.join(',')} position={position} state={state} />)}
      {scrub ? <ScrubLayer scrub={scrub} state={state} /> : animation && <RotatingLayer key={animation.id} animation={animation} state={state} onComplete={onAnimationComplete} />}
      {options.projections && FACES.map(face => <ProjectionPlane key={face} face={face} state={state} move={hoverMove} options={options} />)}
      {hoverMove && <RotationLayerHighlight move={hoverMove} color={options.arrowColor} />}
      {options.arrows && hoverMove && guideFaceForMove(hoverMove) && <RotationGuide face={guideFaceForMove(hoverMove)!} move={hoverMove} distance={1.70} options={options} />}
      <OrbitControls ref={controls} makeDefault enableDamping enabled={!cameraLocked} minDistance={4.5} maxDistance={14} />
    </Canvas>
  </div>
}