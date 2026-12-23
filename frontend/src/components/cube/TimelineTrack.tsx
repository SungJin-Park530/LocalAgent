import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { CubeSolutionSection } from '../../api/cube'
import { sectionLabel } from './solutionSections'

export function TimelineTrack({ moves, sections, progress, children }: { moves: string[]; sections: Array<CubeSolutionSection & { start: number }>; progress: number; children: ReactNode }) {
  const container = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const element = container.current
    if (!element) return
    const update = () => setWidth(element.clientWidth)
    update()
    const observer = new ResizeObserver(update)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const total = moves.length
  const current = Math.min(Math.floor(progress), total - 1)
  const stride = Math.max(1, Math.ceil(total * 38 / Math.max(width - 20, 1)))
  return <div ref={container} data-ui="cube-progress-track" className="cube-progress-track">
    {total > 0 && <div className="cube-track-annotations" aria-hidden="true">
      {sections.length > 1 && sections.filter(section => section.moves.length > 0).map((section, index) => <div key={section.id} data-ui="cube-track-section" className={`cube-track-section cube-track-section-${index % 2}`} style={{ left: `${section.start / total * 100}%`, width: `${section.moves.length / total * 100}%` }}><span>{sectionLabel(section)}</span></div>)}
      {moves.map((move, index) => <div key={index} className={`cube-track-marker ${index === current ? 'active' : ''}`} style={{ left: `${index / total * 100}%` }}><span style={{ left: `${width > 0 ? (width - 16) / total / 2 : 0}px` }}>{index === current || (stride === 1 || (index % stride === 0 && Math.abs(index - current) >= stride)) ? move : ''}</span></div>)}
      <div className="cube-track-marker cube-track-end" />
    </div>}
    {children}
  </div>
}