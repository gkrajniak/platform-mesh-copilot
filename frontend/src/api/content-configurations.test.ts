import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApplyRequestError, applyNavigationNode } from './content-configurations'

const node = { label: 'Docs', path_segment: 'docs', url: 'https://example.com/', icon: null, order: 900 }
const portal = { token: 'id-token', account: { kcpPath: 'root:orgs:sub:a1' } }

describe('applyNavigationNode', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('posts the approved node with the thread and the portal headers', async () => {
    const fetchMock = vi.fn(
      async (_url: string, _init: RequestInit) =>
        Response.json({ name: 'copilot-docs', ready: true, conditions: [] }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const applied = await applyNavigationNode(node, 'thread-1', portal)

    expect(applied).toEqual({ name: 'copilot-docs', ready: true })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/agent/content-configurations')
    expect(init.method).toBe('POST')
    expect(init.headers).toMatchObject({
      Authorization: 'Bearer id-token',
      'X-PM-Kcp-Path': 'root:orgs:sub:a1',
    })
    expect(JSON.parse(init.body as string)).toEqual({ thread_id: 'thread-1', node })
  })

  it('reports the detail the backend gives', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'already exists' }, { status: 400 })))

    const error = await applyNavigationNode(node, null, portal).catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApplyRequestError)
    expect(error).toMatchObject({ status: 400, message: 'already exists' })
  })

  it('names the status when the backend gives no detail', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('gateway down', { status: 502 })))

    await expect(applyNavigationNode(node, null, portal)).rejects.toThrow(
      'The backend answered with status 502',
    )
  })
})
