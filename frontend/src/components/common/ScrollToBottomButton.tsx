import { useEffect, useState } from 'react'
import type { RefObject } from 'react'
import { ArrowDown } from 'lucide-react'

interface ScrollToBottomButtonProps {
  containerRef: RefObject<HTMLDivElement | null>
  contentRef: RefObject<HTMLDivElement | null>
}

export function ScrollToBottomButton({ containerRef, contentRef }: ScrollToBottomButtonProps) {
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    const container = containerRef.current
    const content = contentRef.current
    if (!container) return

    const updateVisibility = () => {
      const scrollableHeight = container.scrollHeight - container.clientHeight
      setVisible(scrollableHeight >= 240 && scrollableHeight - container.scrollTop >= 240)
    }
    updateVisibility()
    container.addEventListener('scroll', updateVisibility, { passive: true })
    const observer = new ResizeObserver(updateVisibility)
    observer.observe(container)
    if (content) observer.observe(content)
    return () => {
      container.removeEventListener('scroll', updateVisibility)
      observer.disconnect()
    }
  }, [containerRef, contentRef])

  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const scrollableHeight = container.scrollHeight - container.clientHeight
    setVisible(scrollableHeight >= 240 && scrollableHeight - container.scrollTop >= 240)
  })

  return <button type="button" data-ui="scroll-to-bottom-btn" aria-label="맨 아래로 스크롤" title="맨 아래로 스크롤" tabIndex={visible ? 0 : -1} aria-hidden={!visible} onClick={() => containerRef.current?.scrollTo({ top: containerRef.current.scrollHeight, behavior: 'smooth' })} className={`absolute bottom-full right-4 z-10 mb-3 flex h-10 w-10 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-700 shadow-md transition-all duration-200 hover:bg-slate-50 sm:right-6 ${visible ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-2 opacity-0'}`}><ArrowDown size={18} aria-hidden="true" /></button>
}