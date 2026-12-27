import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ApprovalCard } from './ApprovalCard'
import { pendingProposal, type ProposalState } from './proposal'

const pending = pendingProposal({
  node: { label: 'Docs', path_segment: 'docs', url: 'https://example.com/', icon: null, order: 900 },
  contentConfiguration: { kind: 'ContentConfiguration', metadata: { name: 'copilot-docs' } },
})

function render(proposal: ProposalState): string {
  return renderToStaticMarkup(<ApprovalCard proposal={proposal} onApply={() => {}} onCancel={() => {}} />)
}

describe('ApprovalCard', () => {
  it('shows the proposed node, the object and the Apply and Cancel buttons', () => {
    const html = render(pending)

    expect(html).toContain('Add the navigation node “Docs”')
    expect(html).toContain('<code>copilot-docs</code>')
    expect(html).toContain('https://example.com/')
    expect(html).toContain('&quot;kind&quot;: &quot;ContentConfiguration&quot;')
    expect(html).toContain('>Apply</button>')
    expect(html).toContain('>Cancel</button>')
  })

  it('hides the buttons while applying and after it is done', () => {
    expect(render({ ...pending, status: 'applying' })).not.toContain('>Apply</button>')
    const applied = render({ ...pending, status: 'applied' })
    expect(applied).toContain('Created and Ready')
    expect(applied).not.toContain('>Apply</button>')
    expect(render({ ...pending, status: 'cancelled' })).toContain('Nothing was created')
  })

  it('shows the error and lets the user try again', () => {
    const html = render({ ...pending, status: 'failed', detail: 'forbidden' })

    expect(html).toContain('role="alert"')
    expect(html).toContain('forbidden')
    expect(html).toContain('>Apply</button>')
  })
})
