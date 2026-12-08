import { useState } from 'react'
import { ChatWorkspace } from './components/chat/ChatWorkspace'
import { CodingWorkspace } from './components/coding/CodingWorkspace'
import { NavigationRail } from './components/layout/NavigationRail'
import type { Mode } from './components/layout/NavigationRail'
import { ImageWorkspace } from './components/image/ImageWorkspace'
import { useOllamaHealth } from './hooks/useOllamaHealth'

export default function App() {
  const [mode, setMode] = useState<Mode>('chat')
  const [visitedCode, setVisitedCode] = useState(false)
  const [visitedImage, setVisitedImage] = useState(false)
  const health = useOllamaHealth(10000)

  function changeMode(next: Mode) {
    if (next === 'code') setVisitedCode(true)
    if (next === 'image') setVisitedImage(true)
    setMode(next)
  }

  return <div data-ui="app-shell" className="flex h-dvh min-h-[420px] overflow-hidden bg-canvas">
    <NavigationRail mode={mode} onModeChange={changeMode} health={health} />
    <div className="min-w-0 flex-1 overflow-hidden">
      <div hidden={mode !== 'chat'} className="h-full"><ChatWorkspace health={health} /></div>
      {visitedCode && <div hidden={mode !== 'code'} className="h-full"><CodingWorkspace health={health} /></div>}
      {visitedImage && <div hidden={mode !== 'image'} className="h-full"><ImageWorkspace /></div>}
    </div>
  </div>
}