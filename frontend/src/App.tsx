import { lazy, Suspense, useState } from 'react'
import { ChatWorkspace } from './components/chat/ChatWorkspace'
import { CodingWorkspace } from './components/coding/CodingWorkspace'
import { NavigationRail } from './components/layout/NavigationRail'
import type { Mode } from './components/layout/NavigationRail'
import { ImageWorkspace } from './components/image/ImageWorkspace'
import { useOllamaHealth } from './hooks/useOllamaHealth'
import { useSystemMetricsStream } from './hooks/useSystemMetricsStream'
import { useAiRuntime } from './hooks/useAiRuntime'
import { SystemContext } from './hooks/systemContext'
import { SystemDashboard } from './components/dashboard/SystemDashboard'
import { ToolsWorkspace } from './components/tools/ToolsWorkspace'

const CubeWorkspace = lazy(() => import('./components/cube/CubeWorkspace').then(module => ({ default: module.CubeWorkspace })))

export default function App() {
  const [mode, setMode] = useState<Mode>('chat')
  const [visitedCode, setVisitedCode] = useState(false)
  const [visitedTools, setVisitedTools] = useState(false)
  const [visitedImage, setVisitedImage] = useState(false)
  const health = useOllamaHealth(10000)
  const stream = useSystemMetricsStream()
  const ai = useAiRuntime()

  function changeMode(next: Mode) {
    if (next === 'code') setVisitedCode(true)
    if (next === 'tools') setVisitedTools(true)
    if (next === 'image') setVisitedImage(true)
    setMode(next)
  }

  return <SystemContext.Provider value={{ stream, ai, openDashboard: () => changeMode('dashboard') }}><div data-ui="app-shell" className="flex h-dvh min-h-[420px] overflow-hidden bg-canvas">
    <NavigationRail mode={mode} onModeChange={changeMode} />
    <div className="min-w-0 flex-1 overflow-hidden">
      {mode === 'dashboard' && <SystemDashboard />}
      <div hidden={mode !== 'chat'} className="h-full"><ChatWorkspace health={health} /></div>
      {visitedTools && <div hidden={mode !== 'tools'} className="h-full"><ToolsWorkspace /></div>}
      {visitedCode && <div hidden={mode !== 'code'} className="h-full"><CodingWorkspace health={health} /></div>}
      {visitedImage && <div hidden={mode !== 'image'} className="h-full"><ImageWorkspace /></div>}
      {mode === 'cube' && <Suspense fallback={<div className="p-6 text-sm text-slate-500">큐브를 불러오는 중...</div>}><CubeWorkspace /></Suspense>}
    </div>
  </div></SystemContext.Provider>
}