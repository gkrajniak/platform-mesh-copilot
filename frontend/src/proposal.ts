import type { Proposal } from './api/content-configurations'

export type ProposalStatus =
  | 'pending'
  | 'applying'
  | 'applied'
  | 'not-ready'
  | 'cancelled'
  | 'failed'
  | 'expired'

export interface ProposalState extends Proposal {
  status: ProposalStatus
  detail: string | null
}

export type ProposalAction =
  | { type: 'applying' }
  | { type: 'applied'; ready: boolean }
  | { type: 'failed'; detail: string }
  | { type: 'cancelled' }

export function pendingProposal(proposal: Proposal): ProposalState {
  return { ...proposal, status: 'pending', detail: null }
}

export function proposalReducer(state: ProposalState, action: ProposalAction): ProposalState {
  switch (action.type) {
    case 'applying':
      return canApply(state) ? { ...state, status: 'applying', detail: null } : state
    case 'applied':
      return state.status === 'applying'
        ? { ...state, status: action.ready ? 'applied' : 'not-ready' }
        : state
    case 'failed':
      return state.status === 'applying' ? { ...state, status: 'failed', detail: action.detail } : state
    case 'cancelled':
      return canApply(state) ? { ...state, status: 'cancelled' } : state
  }
}

export function canApply(state: ProposalState): boolean {
  return state.status === 'pending' || state.status === 'failed'
}

export function contentConfigurationName(state: ProposalState): string {
  const metadata = state.contentConfiguration.metadata as { name?: unknown } | undefined
  return typeof metadata?.name === 'string' ? metadata.name : state.node.path_segment
}
