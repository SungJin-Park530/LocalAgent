import { createContext, useContext } from 'react'
import type { useAiRuntime } from './useAiRuntime'
import type { useSystemMetricsStream } from './useSystemMetricsStream'

export interface SystemContextValue {
  stream: ReturnType<typeof useSystemMetricsStream>
  ai: ReturnType<typeof useAiRuntime>
  openDashboard: () => void
}

export const SystemContext = createContext<SystemContextValue | null>(null)
export const useSystem = () => useContext(SystemContext)