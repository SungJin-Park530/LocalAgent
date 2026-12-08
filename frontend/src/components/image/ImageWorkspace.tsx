import { Image } from 'lucide-react'

export function ImageWorkspace() {
  return <main data-ui="image-workspace-shell" className="flex h-full flex-col bg-canvas">
    <header className="flex h-14 shrink-0 items-center border-b border-line bg-white px-6">
      <h1 className="text-sm font-semibold text-slate-800">이미지</h1>
    </header>
    <div className="flex flex-1 flex-col items-center justify-center gap-3 text-slate-400">
      <Image size={32} aria-hidden="true" />
      <p className="text-sm">이미지 워크스페이스</p>
    </div>
  </main>
}