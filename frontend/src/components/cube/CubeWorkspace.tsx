import { useEffect, useRef, useState } from 'react'
import { Box, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Pause, Play, RotateCcw, Shuffle, Sparkles } from 'lucide-react'
import { cubeApi } from '../../api/cube'
import type { CubeSolution, CubeSolveOrientation, CubeSolverMethod, CubeState } from '../../api/cube'
import type { MessageFeedback } from '../../types'
import { MessageActionBar } from '../chat/MessageActionBar'
import { MarkdownRenderer } from '../common/MarkdownRenderer'
import { SystemIndicator } from '../layout/SystemIndicator'
import { CubeViewer } from './CubeViewer'
import type { CubeAnimation } from './CubeViewer'
import { COLORS, FACES, IDENTITY_ORIENTATION, inverseMove, orientedMove, orientedState, rotateOrientation, SOLVED_STATE } from './cubeGeometry'
import type { Face } from './cubeGeometry'
import { sectionLabel, solutionSections } from './solutionSections'
import { TimelineTrack } from './TimelineTrack'
import { scrubPosition } from './scrubProgress'

const ROTATION_LAYOUT = [null, 'U', 'B', 'L', 'F', 'R', null, 'D', null]
const SLICE_LAYOUT = [{ move: 'M', face: 'L' }, { move: 'E', face: 'D' }, { move: 'S', face: 'F' }] as const
const SOLVER_METHODS: { value: CubeSolverMethod; label: string; disabled: boolean }[] = [
  { value: 'shortest', label: '최단거리 (AI)', disabled: false },
  { value: 'cfop', label: 'CFOP', disabled: false },
  { value: 'roux', label: 'Roux (준비 중)', disabled: true },
]

type Playback = { initial: CubeState; result: CubeSolution }
type PendingAnimation = { id: number; state: CubeState; step: number | null; orientation?: number[] }

export function CubeWorkspace() {
  const [state, setState] = useState<CubeState>(SOLVED_STATE)
  const [orientation, setOrientation] = useState(IDENTITY_ORIENTATION)
  const [cameraLocked, setCameraLocked] = useState(false)
  const [wideMoves, setWideMoves] = useState(false)
  const [hoverMove, setHoverMove] = useState<string | null>(null)
  const [depth, setDepth] = useState(8)
  const [method, setMethod] = useState<CubeSolverMethod>('shortest')
  const [solveOrientation, setSolveOrientation] = useState<CubeSolveOrientation>('yellow_top')
  const [explainOpen, setExplainOpen] = useState(false)
  const [solution, setSolution] = useState<Playback | null>(null)
  const [scrambleMoves, setScrambleMoves] = useState<string[] | null>(null)
  const [step, setStep] = useState(0)
  const [scrubProgress, setScrubProgress] = useState<number | null>(null)
  const [speed, setSpeed] = useState(1)
  const [playing, setPlaying] = useState(false)
  const [animation, setAnimation] = useState<CubeAnimation | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [question, setQuestion] = useState('')
  const [explanation, setExplanation] = useState('')
  const [feedback, setFeedback] = useState<MessageFeedback>(null)
  const pending = useRef<PendingAnimation | null>(null)
  const sequence = useRef(0)
  const scrubValue = useRef(0)
  const snapFrame = useRef<number | null>(null)
  const locked = Boolean(busy || animation || playing || scrubProgress !== null)
  const total = solution?.result.moves.length ?? 0
  const position = scrubPosition(scrubProgress ?? step, total)
  const baseIndex = position.base
  const scrubState = solution && scrubProgress !== null ? (baseIndex === 0 ? solution.initial : solution.result.step_states[baseIndex - 1]) : state
  const displayState = orientedState(scrubState, orientation)
  const fraction = position.fraction
  const scrub = solution && baseIndex < total && fraction > 0 ? { move: orientedMove(solution.result.moves[baseIndex], orientation, false), fraction } : null

  useEffect(() => () => { if (snapFrame.current !== null) cancelAnimationFrame(snapFrame.current) }, [])

  useEffect(() => {
    function handleTimelineKeyDown(event: KeyboardEvent) {
      if (!solution || event.altKey || event.ctrlKey || event.metaKey) return
      const target = event.target
      if (target instanceof HTMLElement && (target.isContentEditable || target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"])'))) return

      if (event.code === 'Space' || event.key === ' ') {
        event.preventDefault()
        if (busy || scrubProgress !== null || (!playing && (animation || step === total))) return
        setPlaying(!playing)
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault()
        if (locked) return
        advance(step + (event.key === 'ArrowLeft' ? -1 : 1))
      }
    }

    window.addEventListener('keydown', handleTimelineKeyDown)
    return () => window.removeEventListener('keydown', handleTimelineKeyDown)
  }, [solution, busy, scrubProgress, playing, animation, step, total, locked, orientation, speed])

  function clearSolution() {
    setSolution(null)
    setStep(0)
    setScrubProgress(null)
    setPlaying(false)
    setExplanation('')
    setFeedback(null)
    setNotice('')
  }

  function startAnimation(move: string, nextState: CubeState, nextStep: number | null) {
    const id = ++sequence.current
    pending.current = { id, state: nextState, step: nextStep }
    setAnimation({ id, move: orientedMove(move, orientation, false), duration: 0.42 / speed })
  }

  function finishAnimation(id: number) {
    const current = pending.current
    if (!current || current.id !== id) return
    pending.current = null
    setState(current.state)
    if (current.step !== null) setStep(current.step)
    if (current.orientation) setOrientation(current.orientation)
    setAnimation(null)
  }

  function rotateWholeCube(move: string) {
    const id = ++sequence.current
    pending.current = { id, state: [...state], step: null, orientation: rotateOrientation(orientation, move) }
    setHoverMove(null)
    setAnimation({ id, move, duration: 0.42 / speed })
  }

  function seek(next: number) {
    if (!solution || animation || busy) return
    setPlaying(false)
    setScrubProgress(null)
    setStep(next)
    setState(next === 0 ? solution.initial : solution.result.step_states[next - 1])
  }

  function beginScrub() {
    if (!solution || busy || (animation && pending.current?.step === null)) return
    if (snapFrame.current !== null) cancelAnimationFrame(snapFrame.current)
    snapFrame.current = null
    setPlaying(false)
    pending.current = null
    setAnimation(null)
    scrubValue.current = scrubProgress ?? step
    setScrubProgress(scrubValue.current)
  }

  function updateScrub(value: number) {
    scrubValue.current = scrubPosition(value, total).value
    setScrubProgress(scrubValue.current)
  }

  function finishScrub() {
    if (!solution || scrubProgress === null || snapFrame.current !== null) return
    const from = scrubValue.current
    const target = scrubPosition(from, total).nearest
    const start = performance.now()
    function animate(now: number) {
      const progress = Math.min((now - start) / 140, 1)
      const eased = 1 - (1 - progress) ** 3
      setScrubProgress(from + (target - from) * eased)
      if (progress < 1) { snapFrame.current = requestAnimationFrame(animate); return }
      snapFrame.current = null
      setState(target === 0 ? solution!.initial : solution!.result.step_states[target - 1])
      setStep(target)
      setScrubProgress(null)
    }
    snapFrame.current = requestAnimationFrame(animate)
  }

  function advance(next: number) {
    if (!solution || animation || busy || next < 0 || next > total || next === step) return
    const forward = next > step
    const move = forward ? solution.result.moves[step] : inverseMove(solution.result.moves[step - 1])
    const nextState = next === 0 ? solution.initial : solution.result.step_states[next - 1]
    startAnimation(move, nextState, next)
  }

  useEffect(() => {
    if (!playing || animation || busy || !solution) return
    if (step >= solution.result.moves.length) {
      const timer = window.setTimeout(() => setPlaying(false), 0)
      return () => window.clearTimeout(timer)
    }
    const timer = window.setTimeout(() => {
      startAnimation(solution.result.moves[step], solution.result.step_states[step], step + 1)
    }, 60 / speed)
    return () => window.clearTimeout(timer)
  }, [playing, animation, busy, solution, step, speed])

  async function scramble() {
    setBusy('scramble'); setError('')
    try {
      const result = await cubeApi.scramble(depth)
      clearSolution(); setState(result.state)
      setScrambleMoves(result.scramble_moves.map(move => orientedMove(move, orientation, false)))
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy('') }
  }

  async function turn(move: string) {
    setBusy('turn'); setError('')
    try {
      const canonicalMove = orientedMove(move, orientation, true)
      const result = await cubeApi.applyMoves(state, [canonicalMove])
      clearSolution()
      startAnimation(canonicalMove, result.state, null)
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy('') }
  }

  async function solve() {
    setBusy('solve'); setError(''); setNotice(''); setPlaying(false)
    try {
      const result = await cubeApi.solve(state, method, solveOrientation)
      setExplanation(''); setFeedback(null)
      if (!result.solved) { setSolution(null); setStep(0); setNotice(`탐색 제한 내 해법을 찾지 못했습니다. (${result.nodes_expanded.toLocaleString()}개 노드)`); return }
      setSolution({ initial: [...state], result }); setStep(0)
      setNotice(result.steps ? `${result.steps}수 · ${result.nodes_expanded.toLocaleString()}개 노드 · ${(result.elapsed_ms / 1000).toFixed(2)}초` : '이미 완성된 상태입니다.')
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy('') }
  }

  async function explain() {
    if (!solution) return
    const rotated = orientation.some((value, index) => value !== index)
    const mapping = FACES.map(face => `${face}=${orientedMove(face, orientation, false)}`).join(', ')
    const context = rotated ? `기본 방향에서 화면 방향으로의 면 표기는 ${mapping}입니다. 해설에서는 화면 방향 면 표기를 사용하세요.\n` : ''
    const prompt = context + question.trim()
    if (prompt.length > 2000) { setError('화면 방향 정보와 함께 전달할 수 있도록 추가 질문을 조금 줄여 주세요.'); return }
    setBusy('explain'); setError('')
    try {
      const result = await cubeApi.explain(solution.initial, solution.result.moves, prompt)
      setExplanation(result.explanation); setFeedback(null)
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setBusy('') }
  }

  return <main data-ui="cube-workspace" className="cube-workspace">
    <header data-ui="cube-header" className="cube-header"><div className="cube-title"><Box size={18} /><h1>큐브</h1><span>RUBIK'S CUBE</span></div><SystemIndicator /></header>
    {error && <div data-ui="cube-error" role="alert" className="cube-error"><span>{error}</span><button type="button" onClick={() => setError('')}>닫기</button></div>}
    <div data-ui="cube-layout" className="cube-layout" data-explain-open={explainOpen}>
      <section data-ui="cube-stage" className="cube-stage" aria-label="3D 큐브">
        <div className="cube-stage-main"><div className="cube-stage-label"><span>INTERACTIVE CUBE</span><strong>3 × 3 × 3</strong></div><CubeViewer state={displayState} animation={animation} scrub={scrub} onAnimationComplete={finishAnimation} cameraLocked={cameraLocked} onCameraLockChange={locked => { setCameraLocked(locked); if (locked) setWideMoves(false) }} hoverMove={hoverMove} /><div className="cube-stage-bottom"><span className="cube-status-dot" />{scrubState.every((color, index) => color === SOLVED_STATE[index]) && !scrub ? '완성된 큐브' : '큐브 상태'}</div></div>
        <div data-ui="cube-playback" className="cube-playback">
          <div className="cube-playback-buttons">
            <button type="button" title="처음으로" aria-label="처음으로" disabled={!solution || locked || step === 0} onClick={() => seek(0)}><ChevronsLeft size={17} /></button>
            <button type="button" title="이전 수" aria-label="이전 수" disabled={!solution || locked || step === 0} onClick={() => advance(step - 1)}><ChevronLeft size={17} /></button>
            <button data-ui="cube-play-toggle" type="button" title={playing ? '일시정지' : '재생'} aria-label={playing ? '일시정지' : '재생'} disabled={!solution || !!busy || scrubProgress !== null || (!playing && (!!animation || step === total))} onClick={() => setPlaying(!playing)} className="cube-play-button">{playing ? <Pause size={17} /> : <Play size={17} />}</button>
            <button type="button" title="다음 수" aria-label="다음 수" disabled={!solution || locked || step === total} onClick={() => advance(step + 1)}><ChevronRight size={17} /></button>
            <button type="button" title="끝으로" aria-label="끝으로" disabled={!solution || locked || step === total} onClick={() => seek(total)}><ChevronsRight size={17} /></button>
          </div>
          <TimelineTrack moves={solution?.result.moves.map(move => orientedMove(move, orientation, false)) ?? []} sections={solution ? solutionSections(solution.result) : []} progress={scrubProgress ?? step}>
            <input data-ui="cube-progress" type="range" min={0} max={total} step={0.01} value={scrubProgress ?? step} disabled={!solution || !!busy || total === 0 || (!!animation && pending.current?.step === null)} onPointerDown={event => { event.currentTarget.setPointerCapture(event.pointerId); beginScrub() }} onPointerUp={finishScrub} onPointerCancel={finishScrub} onBlur={finishScrub} onChange={event => updateScrub(Number(event.target.value))} onKeyDown={event => { if (['ArrowLeft', 'ArrowDown', 'ArrowRight', 'ArrowUp', 'Home', 'End'].includes(event.key)) { event.preventDefault(); const next = event.key === 'Home' ? 0 : event.key === 'End' ? total : Math.max(0, Math.min(total, step + (event.key === 'ArrowLeft' || event.key === 'ArrowDown' ? -1 : 1))); beginScrub(); updateScrub(next) } }} onKeyUp={finishScrub} aria-label="풀이 단계" />
          </TimelineTrack>
          <span data-ui="cube-step-count" className="cube-step-count">{baseIndex} / {total}</span>
          <select data-ui="cube-playback-speed-select" className="cube-speed" aria-label="재생 속도" value={speed} onChange={event => setSpeed(Number(event.target.value))}>{[[0.25, '0.25x'], [0.5, '0.5x'], [0.75, '0.75x'], [1, '1.0x'], [1.25, '1.25x'], [1.5, '1.5x'], [2, '2.0x']].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
        </div>
      </section>
      <aside data-ui="cube-controls-panel" className="cube-controls-panel">
        <section data-ui="cube-state-controls" className="cube-panel-section"><div className="cube-section-heading"><div><span>01 / CUBE STATE</span><h2>큐브 상태</h2></div></div>
          <div className="cube-scramble-row"><label htmlFor="cube-depth">섞기 깊이</label><select id="cube-depth" data-ui="cube-depth" value={depth} disabled={locked} onChange={event => setDepth(Number(event.target.value))}>{Array.from({ length: 9 }, (_, index) => index + 4).map(value => <option key={value} value={value}>{value}</option>)}</select><button data-ui="cube-scramble-btn" type="button" className="cube-secondary-button" disabled={locked} onClick={() => void scramble()}><Shuffle size={15} />{busy === 'scramble' ? '섞는 중' : '섞기'}</button><button data-ui="cube-reset-btn" type="button" className="cube-icon-button" title="초기화" aria-label="초기화" disabled={locked} onClick={() => { clearSolution(); setScrambleMoves(null); setError(''); setState([...SOLVED_STATE]); setOrientation(IDENTITY_ORIENTATION) }}><RotateCcw size={16} /></button></div>
          {scrambleMoves && <div data-ui="cube-scramble-display" className="cube-scramble-display"><span>SCRAMBLE</span><code>{scrambleMoves.join(' ')}</code></div>}
          <div className="cube-control-label">면 회전 <span>시계 / 반시계</span></div>
          <button data-ui="cube-wide-move-toggle" type="button" role="switch" aria-checked={wideMoves} disabled={locked || cameraLocked} onClick={() => setWideMoves(value => !value)} className="cube-wide-toggle"><span>와이드 무브</span><span className="cube-wide-switch" aria-hidden="true"><span /></span></button>
          <div data-ui="cube-rotation-controls" className="cube-rotation-grid">{ROTATION_LAYOUT.map((face, index) => face ? <div key={face} className="cube-rotation-pair" style={cameraLocked ? undefined : { borderBottom: `3px solid ${COLORS[displayState[FACES.indexOf(face as Face) * 9 + 4]]}` }}>{[face, `${face}'`].map(baseMove => { const move = wideMoves ? baseMove.toLowerCase() : baseMove; return <button data-ui="cube-move-btn" key={move} type="button" disabled={locked} onMouseEnter={() => setHoverMove(move)} onMouseLeave={() => setHoverMove(null)} onFocus={() => setHoverMove(move)} onBlur={() => setHoverMove(null)} onClick={() => { setHoverMove(null); void turn(move) }}>{move}</button> })}</div> : <div key={`empty-${index}`} aria-hidden="true" />)}</div>
          <div className="cube-control-label">슬라이스 회전</div><div data-ui="cube-slice-rotation-controls" className="cube-rotation-grid">{SLICE_LAYOUT.map(({ move, face }) => <div key={move} className="cube-rotation-pair" style={{ borderBottom: `3px solid ${COLORS[displayState[FACES.indexOf(face) * 9 + 4]]}` }}>{[move, `${move}'`].map(sliceMove => <button data-ui="cube-slice-move-btn" key={sliceMove} type="button" disabled={locked} onMouseEnter={() => setHoverMove(sliceMove)} onMouseLeave={() => setHoverMove(null)} onFocus={() => setHoverMove(sliceMove)} onBlur={() => setHoverMove(null)} onClick={() => { setHoverMove(null); void turn(sliceMove) }}>{sliceMove}</button>)}</div>)}</div>
          <div className="cube-control-label">전체 회전</div><div data-ui="cube-whole-rotation-controls" className="cube-rotation-grid">{['x', 'y', 'z'].map(axis => <div key={axis} className="cube-rotation-pair">{[axis, `${axis}'`].map(move => <button data-ui="cube-whole-rotation-btn" key={move} type="button" disabled={locked} onClick={() => rotateWholeCube(move)}>{move}</button>)}</div>)}</div>
        </section>
        <section data-ui="cube-solution-panel" className="cube-panel-section"><div className="cube-section-heading"><div><span>02 / AI SOLVER</span><h2>풀이 수순</h2></div>{solution && <span className="cube-meta">{total} MOVES</span>}</div>
          <div data-ui="cube-solve-options" className="cube-solve-options">
            <div><label className="cube-method-label" htmlFor="cube-solver-method">풀이법</label><select id="cube-solver-method" data-ui="cube-solver-method-select" className="cube-method-select" value={method} disabled={locked} onChange={event => setMethod(event.target.value as CubeSolverMethod)}>{SOLVER_METHODS.map(option => <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>)}</select></div>
            <div><label className="cube-method-label" htmlFor="cube-solve-orientation">솔빙 기준 방향</label><select id="cube-solve-orientation" data-ui="cube-solve-orientation" className="cube-method-select" value={solveOrientation} disabled={locked || method !== 'cfop'} onChange={event => setSolveOrientation(event.target.value as CubeSolveOrientation)}><option value="yellow_top">옐로 탑 (표준 CFOP)</option><option value="white_top">화이트 탑 (현재 유지)</option><option value="color_neutral">색상 중립</option></select></div>
          </div>
          <button data-ui="cube-solve-btn" type="button" className="cube-primary-button" disabled={locked} onClick={() => void solve()}><Sparkles size={16} />{busy === 'solve' ? '풀이 계산 중...' : 'AI 풀이 실행'}</button>
          {notice && <p className="cube-notice" role="status">{notice}</p>}
          <div data-ui="cube-timeline" className="cube-timeline">{solution && solutionSections(solution.result).map(section => <section data-ui="cube-timeline-section" key={section.id} className="cube-timeline-section"><h3>{sectionLabel(section)}</h3><div className="cube-timeline-moves">{section.moves.map((move, index) => { const moveStep = section.start + index + 1; const visibleMove = orientedMove(move, orientation, false); return <button key={moveStep} type="button" disabled={locked} aria-label={`${moveStep}번째 수 ${visibleMove}`} aria-current={step === moveStep ? 'step' : undefined} onClick={() => seek(moveStep)}><span>{String(moveStep).padStart(2, '0')}</span><strong>{visibleMove}</strong></button> })}</div></section>)}</div>
        </section>
      </aside>
      <aside data-ui="cube-llm-explain-panel" className="cube-llm-panel">
        <button data-ui="cube-llm-panel-toggle" type="button" className="cube-llm-toggle" aria-expanded={explainOpen} aria-controls="cube-llm-content" onClick={() => setExplainOpen(open => !open)}>{explainOpen ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}<span>{explainOpen ? 'AI 해설 접기' : 'AI 해설 펼치기'}</span></button>
        <section id="cube-llm-content" data-ui="cube-explanation-panel" className="cube-panel-section cube-explanation-panel" hidden={!explainOpen}><div className="cube-section-heading"><div><span>03 / LOCAL COACH</span><h2>단계별 해설</h2></div></div>
          <textarea data-ui="cube-explain-question" value={question} onChange={event => setQuestion(event.target.value)} maxLength={2000} disabled={locked} placeholder="추가 질문 (선택)" aria-label="해설 추가 질문" rows={2} />
          <button data-ui="cube-explain-btn" type="button" className="cube-secondary-button cube-explain-button" disabled={!solution || locked} onClick={() => void explain()}><Sparkles size={15} />{busy === 'explain' ? '해설 생성 중...' : '해법 해설 생성'}</button>
          {explanation && <div data-ui="cube-explanation-result" className="cube-explanation-result"><MarkdownRenderer content={explanation} /><MessageActionBar messageId="cube-explanation" role="assistant" content={explanation} feedback={feedback} onFeedbackChange={setFeedback} onRegenerate={() => void explain()} disabled={locked} /></div>}
        </section>
      </aside>
    </div>
  </main>
}