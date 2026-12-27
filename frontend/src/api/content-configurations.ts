import type { PortalContext } from '../portal/messages'
import { API_BASE_URL, portalHeaders } from './ask'

export interface NavigationNode {
  label: string
  path_segment: string
  url: string
  icon: string | null
  order: number
  loading_indicator?: boolean | null
}

export type ProposalOperation = 'create' | 'update'

export interface Proposal {
  node: NavigationNode
  contentConfiguration: Record<string, unknown>
  operation: ProposalOperation
}

export interface AppliedContentConfiguration {
  name: string
  ready: boolean
}

export class ApplyRequestError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.status = status
  }
}

export async function applyNavigationNode(
  node: NavigationNode,
  threadId: string | null,
  portal: PortalContext | null,
): Promise<AppliedContentConfiguration> {
  const response = await fetch(`${API_BASE_URL}/agent/content-configurations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...portalHeaders(portal) },
    body: JSON.stringify({ thread_id: threadId, node }),
  })
  if (!response.ok) {
    throw new ApplyRequestError(response.status, await errorDetail(response))
  }
  const body = (await response.json()) as { name: string; ready: boolean }
  return { name: body.name, ready: body.ready }
}

async function errorDetail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') {
      return body.detail
    }
  } catch {
    return `The backend answered with status ${response.status}`
  }
  return `The backend answered with status ${response.status}`
}
