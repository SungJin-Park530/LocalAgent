import { createParser } from 'eventsource-parser'

export interface StreamEvent {
  type: string
  payload: Record<string, unknown>
}

export async function readSseStream(
  response: Response,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  if (!response.body) throw new Error('Streaming response has no body')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const parser = createParser({
    onEvent(event) {
      const parsed: unknown = JSON.parse(event.data)
      if (!parsed || typeof parsed !== 'object' || !('type' in parsed) || !('payload' in parsed)) {
        throw new Error('Invalid SSE event')
      }
      const { type, payload } = parsed as { type: unknown; payload: unknown }
      if (typeof type !== 'string' || !payload || typeof payload !== 'object' || Array.isArray(payload)) {
        throw new Error('Invalid SSE event')
      }
      onEvent({ type, payload: payload as Record<string, unknown> })
    },
  })
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      parser.feed(decoder.decode(value, { stream: true }))
    }
    parser.feed(decoder.decode())
  } catch (error) {
    await reader.cancel().catch(() => {})
    throw error
  } finally {
    reader.releaseLock()
  }
}