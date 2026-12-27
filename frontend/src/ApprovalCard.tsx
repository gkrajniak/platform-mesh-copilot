import { canApply, contentConfigurationName, type ProposalState } from './proposal'

interface ApprovalCardProps {
  proposal: ProposalState
  onApply: () => void
  onCancel: () => void
}

const STATUS_TEXT: Record<ProposalState['status'], string | null> = {
  pending: null,
  applying: 'Creating it and waiting until it is Ready…',
  applied: 'Created and Ready. The portal navigation was refreshed.',
  'not-ready': 'Created, but not Ready after 30 seconds. Ask the copilot about it later.',
  cancelled: 'Cancelled. Nothing was created.',
  failed: null,
}

export function ApprovalCard({ proposal, onApply, onCancel }: ApprovalCardProps) {
  const { node, status, detail } = proposal
  const statusText = STATUS_TEXT[status]

  return (
    <section
      aria-label="Proposed change"
      className="flex flex-col gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-slate-900"
    >
      <div className="flex flex-col gap-1">
        <h3 className="font-semibold">Add the navigation node “{node.label}”</h3>
        <p className="text-sm text-slate-700">
          ContentConfiguration <code>{contentConfigurationName(proposal)}</code> opens{' '}
          <a href={node.url} target="_blank" rel="noreferrer" className="underline">
            {node.url}
          </a>
          . The dry run passed; nothing is created until you apply it.
        </p>
      </div>

      <details className="rounded border border-amber-200 bg-white">
        <summary className="cursor-pointer p-2 text-sm text-slate-600 select-none">
          ContentConfiguration
        </summary>
        <pre className="overflow-x-auto border-t border-amber-200 p-2 text-xs">
          {JSON.stringify(proposal.contentConfiguration, null, 2)}
        </pre>
      </details>

      {statusText && <p className="text-sm text-slate-700">{statusText}</p>}
      {status === 'failed' && detail && (
        <p role="alert" className="rounded bg-red-50 px-3 py-2 text-sm text-red-800">
          {detail}
        </p>
      )}

      {canApply(proposal) && (
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm hover:bg-slate-100"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onApply}
            className="rounded-lg bg-slate-900 px-3 py-1 text-sm font-medium text-white hover:bg-slate-700"
          >
            Apply
          </button>
        </div>
      )}
    </section>
  )
}
