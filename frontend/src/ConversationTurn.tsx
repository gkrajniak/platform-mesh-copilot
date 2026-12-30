import { useEffect, useState } from 'react'
import { AnswerText } from './AnswerText'
import { ApprovalCard } from './ApprovalCard'
import { describeToolCall, shortHeading, sourceKey } from './answer'
import { copyToClipboard, type CopyResult } from './clipboard'
import type { Turn } from './conversation'

const COPY_FEEDBACK_MS = 2000
const COPY_LABELS: Record<CopyResult, string> = {
  copied: 'Copied',
  blocked: 'Copy blocked by the page',
}

interface ConversationTurnProps {
  turn: Turn
  onApply?: () => void
  onCancel?: () => void
}

function ignore() {}

function useCopyFeedback(): [CopyResult | null, (text: string) => Promise<void>] {
  const [result, setResult] = useState<CopyResult | null>(null)

  useEffect(() => {
    if (!result) {
      return
    }
    const timer = setTimeout(() => setResult(null), COPY_FEEDBACK_MS)
    return () => clearTimeout(timer)
  }, [result])

  async function copy(text: string) {
    setResult(await copyToClipboard(text))
  }

  return [result, copy]
}

export function ConversationTurn({ turn, onApply = ignore, onCancel = ignore }: ConversationTurnProps) {
  const { question, modelName, answer } = turn
  const [answerCopy, copyAnswer] = useCopyFeedback()
  const [promptCopy, copyPrompt] = useCopyFeedback()

  return (
    <article className="flex flex-col gap-3">
      <div className="flex flex-col items-end gap-1">
        <p className="rounded-lg bg-slate-100 px-4 py-2 whitespace-pre-wrap text-slate-900">
          {question}
        </p>
        <button
          type="button"
          onClick={() => void copyPrompt(question)}
          className="rounded-lg px-2 py-0.5 text-xs text-slate-500 hover:bg-slate-100"
        >
          {promptCopy ? COPY_LABELS[promptCopy] : 'Copy prompt'}
        </button>
      </div>

      {answer.toolCalls.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm text-slate-500">
          {answer.toolCalls.map((call, index) => (
            <li key={index}>{describeToolCall(call)}</li>
          ))}
        </ul>
      )}

      {answer.status === 'streaming' && !answer.text && (
        <p className="text-slate-500">Thinking…</p>
      )}

      {answer.text && (
        <div className="flex flex-col gap-2">
          <AnswerText markdown={answer.text} />
          <div className="flex items-center justify-end gap-3 text-sm text-slate-500">
            {modelName && <span className="mr-auto text-xs text-slate-400">{modelName}</span>}
            {answer.status === 'stopped' && <span>Stopped</span>}
            {answer.status !== 'streaming' && (
              <button
                type="button"
                onClick={() => void copyAnswer(answer.text)}
                className="rounded-lg border border-slate-300 px-3 py-1 hover:bg-slate-100"
              >
                {answerCopy ? COPY_LABELS[answerCopy] : 'Copy answer'}
              </button>
            )}
          </div>
        </div>
      )}

      {answer.proposal && (
        <ApprovalCard proposal={answer.proposal} onApply={onApply} onCancel={onCancel} />
      )}

      {answer.error && (
        <p role="alert" className="rounded-lg bg-red-50 px-4 py-2 text-red-800">
          {answer.error}
        </p>
      )}

      {answer.sources.length > 0 && (
        <details className="group rounded-lg border border-slate-200">
          <summary className="flex cursor-pointer list-none items-center gap-2 p-3 text-sm font-semibold uppercase tracking-wide text-slate-500 select-none">
            <span className="transition-transform group-open:rotate-90">›</span>
            Sources ({answer.sources.length})
          </summary>
          <ul className="flex flex-col gap-1 border-t border-slate-200 p-3 text-sm text-slate-700">
            {answer.sources.map((source) => (
              <li key={sourceKey(source)}>
                <span className="font-medium">
                  {source.organization}/{source.repository}
                </span>{' '}
                › {shortHeading(source)}{' '}
                <span className="text-slate-400">({source.distance.toFixed(3)})</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  )
}
