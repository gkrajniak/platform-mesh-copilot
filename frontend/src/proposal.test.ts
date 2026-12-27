import { describe, expect, it } from 'vitest'
import { canApply, contentConfigurationName, pendingProposal, proposalReducer } from './proposal'

const proposal = pendingProposal({
  node: { label: 'Docs', path_segment: 'docs', url: 'https://example.com/', icon: null, order: 900 },
  contentConfiguration: { metadata: { name: 'copilot-docs' } },
  operation: 'create',
})

describe('proposalReducer', () => {
  it('goes from pending through applying to applied', () => {
    const applying = proposalReducer(proposal, { type: 'applying' })
    expect(applying.status).toBe('applying')
    expect(proposalReducer(applying, { type: 'applied', ready: true }).status).toBe('applied')
    expect(proposalReducer(applying, { type: 'applied', ready: false }).status).toBe('not-ready')
  })

  it('keeps the error and lets the user try again', () => {
    const failed = proposalReducer(proposalReducer(proposal, { type: 'applying' }), {
      type: 'failed',
      detail: 'forbidden',
    })

    expect(failed).toMatchObject({ status: 'failed', detail: 'forbidden' })
    expect(canApply(failed)).toBe(true)
    expect(proposalReducer(failed, { type: 'applying' })).toMatchObject({ status: 'applying', detail: null })
  })

  it('cannot be applied twice or after it was cancelled', () => {
    const applying = proposalReducer(proposal, { type: 'applying' })
    expect(proposalReducer(applying, { type: 'applying' })).toBe(applying)
    expect(proposalReducer(applying, { type: 'cancelled' })).toBe(applying)

    const cancelled = proposalReducer(proposal, { type: 'cancelled' })
    expect(cancelled.status).toBe('cancelled')
    expect(canApply(cancelled)).toBe(false)
    expect(proposalReducer(cancelled, { type: 'applying' })).toBe(cancelled)
  })

  it('ignores a result that arrives when nothing is being applied', () => {
    expect(proposalReducer(proposal, { type: 'applied', ready: true })).toBe(proposal)
    expect(proposalReducer(proposal, { type: 'failed', detail: 'late' })).toBe(proposal)
  })
})

describe('contentConfigurationName', () => {
  it('uses the name of the proposed object', () => {
    expect(contentConfigurationName(proposal)).toBe('copilot-docs')
  })
})
