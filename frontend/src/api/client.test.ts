import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './client'
import { chatApi } from './chat'
import { codingApi } from './coding'
import { systemApi } from './system'

afterEach(() => vi.unstubAllGlobals())

describe('REST clients', () => {
  it('encodes path and query arguments and sends JSON bodies', async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response('{}', { status: 200 })))
    vi.stubGlobal('fetch', fetchMock)
    await codingApi.getFile('id /', 'dir/a & b.py')
    await codingApi.updateTask('id /', 'task/#', { title: 'Updated' })
    await chatApi.createRoom({ name: 'Room' })
    await systemApi.pickFolder()
    expect(fetchMock.mock.calls[0][0]).toBe('/api/coding/workspaces/id%20%2F/file?path=dir%2Fa%20%26%20b.py')
    expect(fetchMock.mock.calls[1][0]).toBe('/api/coding/workspaces/id%20%2F/tasks/task%2F%23')
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: 'PATCH', body: '{"title":"Updated"}' })
    expect(fetchMock.mock.calls[2][0]).toBe('/api/chat/rooms')
    expect(fetchMock.mock.calls[3][0]).toBe('/api/system/pick-folder')
  })

  it('exposes HTTP status and backend error details', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"detail":"Workspace is busy"}', { status: 409 })))
    try {
      await codingApi.undo('workspace')
      throw new Error('Expected request to fail')
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError)
      expect(error).toMatchObject({ status: 409, message: 'Workspace is busy' })
    }
  })
})