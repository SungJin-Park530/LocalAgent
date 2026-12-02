import { describe, expect, it } from 'vitest'
import { readSseStream } from './sse'

describe('readSseStream', () => {
  it('handles split UTF-8 bytes, CRLF and multiline SSE data', async () => {
    const bytes = new TextEncoder().encode('event: text\r\ndata: {"type":"text",\r\ndata: "payload":{"content":"안녕"}}\r\n\r\n')
    const stream = new ReadableStream({
      start(controller) {
        for (const byte of bytes) controller.enqueue(new Uint8Array([byte]))
        controller.close()
      },
    })
    const events: unknown[] = []
    await readSseStream(new Response(stream), event => events.push(event))
    expect(events).toEqual([{ type: 'text', payload: { content: '안녕' } }])
  })

  it('rejects malformed payloads', async () => {
    await expect(readSseStream(new Response('data: {"type":"text","payload":null}\n\n'), () => {})).rejects.toThrow('Invalid SSE event')
  })
})