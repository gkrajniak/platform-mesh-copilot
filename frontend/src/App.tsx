import { type FormEvent, useEffect, useReducer, useRef, useState } from 'react'
import { askStream } from './api/ask'
import { applyNavigationNode } from './api/content-configurations'
import {
  chooseModel,
  describeModel,
  fetchModels,
  type ModelCatalog,
  SELECTED_MODEL_KEY,
} from './api/models'
import { EXAMPLE_QUESTIONS } from './answer'
import { ChatHistory } from './ChatHistory'
import { useChatListWidth } from './chat-list-width'
import {
  CHAT_LIST_HIDDEN_KEY,
  loadChats,
  newChatId,
  type SavedChat,
  saveChat,
  storeChats,
} from './chat-history'
import {
  conversationReducer,
  initialConversation,
  isStreaming,
  threadOf,
  type Turn,
} from './conversation'
import { ConversationTurn } from './ConversationTurn'
import {
  DEFAULT_FONT_SCALE,
  FONT_SCALE_KEY,
  isLargestFontScale,
  isSmallestFontScale,
  readFontScale,
  stepFontScale,
} from './font-scale'
import { usePortalContext } from './portal/usePortalContext'
import { canApply, type ProposalAction } from './proposal'

interface PendingAnswer {
  turnId: number
  controller: AbortController
}

interface AppProps {
  embedded?: boolean
}

function App({ embedded = false }: AppProps) {
  const { context: portal, notifyContentChanged } = usePortalContext(embedded)
  const [question, setQuestion] = useState('')
  const [conversation, dispatch] = useReducer(conversationReducer, initialConversation)
  const pending = useRef<PendingAnswer | null>(null)
  const lastTurnId = useRef(0)
  const threadEnd = useRef<HTMLDivElement>(null)
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null)
  const [model, setModel] = useState<string | null>(null)
  const [fontScale, setFontScale] = useState(() =>
    embedded ? readFontScale(globalThis.localStorage?.getItem(FONT_SCALE_KEY) ?? null) : DEFAULT_FONT_SCALE,
  )

  const [chats, setChats] = useState(() => loadChats(globalThis.localStorage))
  const [chatListHidden, setChatListHidden] = useState(
    () => globalThis.localStorage?.getItem(CHAT_LIST_HIDDEN_KEY) === 'true',
  )
  const [chatListOverlay, setChatListOverlay] = useState(false)
  const chatList = useRef<HTMLElement>(null)
  const { width: chatListWidth, handle: chatListHandle } = useChatListWidth(chatList)
  const [chatQuery, setChatQuery] = useState('')
  const savedTurns = useRef<Turn[]>(initialConversation.turns)

  const streaming = isStreaming(conversation)
  const turnCount = conversation.turns.length
  const gutter = embedded ? 'px-2' : 'px-4'
  const buttonSize = embedded ? 'px-3 py-2 text-sm' : 'px-4 py-2'
  const secondaryButton = `rounded-lg border border-slate-300 font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:text-slate-400 ${buttonSize}`

  useEffect(() => {
    const controller = new AbortController()
    fetchModels(controller.signal)
      .then((loaded) => {
        setCatalog(loaded)
        setModel(chooseModel(loaded, localStorage.getItem(SELECTED_MODEL_KEY)))
      })
      .catch(() => setCatalog(null))
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (embedded) {
      document.documentElement.style.fontSize = `${fontScale * 100}%`
    }
  }, [embedded, fontScale])

  function changeFontScale(direction: 1 | -1) {
    const next = stepFontScale(fontScale, direction)
    setFontScale(next)
    localStorage.setItem(FONT_SCALE_KEY, String(next))
  }

  function selectModel(id: string) {
    setModel(id)
    localStorage.setItem(SELECTED_MODEL_KEY, id)
  }

  useEffect(() => {
    if (turnCount > 0) {
      threadEnd.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
    }
  }, [turnCount])

  function stop() {
    const current = pending.current
    if (!current) {
      return
    }
    current.controller.abort()
    dispatch({ type: 'answer', turnId: current.turnId, action: { type: 'stopped' } })
  }

  useEffect(() => {
    const { chatId, turns } = conversation
    if (streaming || chatId === null || turns.length === 0 || turns === savedTurns.current) {
      return
    }
    savedTurns.current = turns
    setChats((saved) => storeChats(globalThis.localStorage, saveChat(saved, chatId, turns, Date.now())))
  }, [conversation, streaming])

  function startNewConversation() {
    pending.current?.controller.abort()
    pending.current = null
    dispatch({ type: 'reset' })
    setQuestion('')
    setChatListOverlay(false)
  }

  function toggleChatList() {
    setChatListHidden((hidden) => {
      localStorage.setItem(CHAT_LIST_HIDDEN_KEY, String(!hidden))
      return !hidden
    })
  }

  function openChat(chat: SavedChat) {
    pending.current?.controller.abort()
    pending.current = null
    savedTurns.current = chat.turns
    lastTurnId.current = Math.max(lastTurnId.current, ...chat.turns.map((turn) => turn.id))
    dispatch({ type: 'load', chatId: chat.id, turns: chat.turns })
    setChatListOverlay(false)
  }

  function updateProposal(turnId: number, action: ProposalAction) {
    dispatch({ type: 'answer', turnId, action: { type: 'proposal_update', action } })
  }

  async function applyProposal(turn: Turn) {
    const proposal = turn.answer.proposal
    if (!proposal || !canApply(proposal)) {
      return
    }
    updateProposal(turn.id, { type: 'applying' })
    try {
      const applied = await applyNavigationNode(proposal.node, turn.answer.threadId, portal)
      updateProposal(turn.id, { type: 'applied', ready: applied.ready })
      if (applied.ready) {
        notifyContentChanged()
      }
    } catch (error) {
      updateProposal(turn.id, {
        type: 'failed',
        detail: error instanceof Error ? error.message : String(error),
      })
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    await ask(question.trim())
  }

  async function ask(text: string) {
    if (!text || streaming) {
      return
    }
    const threadId = threadOf(conversation.turns)
    const turnId = ++lastTurnId.current
    const controller = new AbortController()
    pending.current = { turnId, controller }
    const modelName = catalog?.models.find((option) => option.id === model)?.name
    dispatch({ type: 'ask', turnId, question: text, modelName, chatId: conversation.chatId ?? newChatId() })
    setQuestion('')
    try {
      for await (const askEvent of askStream(text, threadId, model, controller.signal, portal)) {
        dispatch({ type: 'answer', turnId, action: askEvent })
      }
      dispatch({ type: 'answer', turnId, action: { type: 'ended' } })
    } catch (error) {
      if (!controller.signal.aborted) {
        dispatch({
          type: 'answer',
          turnId,
          action: { type: 'failed', detail: error instanceof Error ? error.message : String(error) },
        })
      }
    } finally {
      if (pending.current?.controller === controller) {
        pending.current = null
      }
    }
  }

  return (
    <div className="@container relative flex h-dvh">
      {chatListOverlay && (
        <button
          type="button"
          aria-label="Close the chat list"
          onClick={() => setChatListOverlay(false)}
          className="absolute inset-0 z-10 bg-slate-900/20 @min-[40rem]:hidden"
        />
      )}
      <aside
        ref={chatList}
        aria-label="Chat list"
        style={chatListWidth === null ? undefined : { width: chatListWidth }}
        className={`absolute inset-y-0 left-0 z-20 w-64 max-w-[calc(100cqw-24rem)] min-w-64 shrink-0 flex-col border-r border-slate-200 bg-white shadow-lg @min-[40rem]:relative @min-[40rem]:z-auto @min-[40rem]:shadow-none ${chatListOverlay ? 'flex' : 'hidden'} ${chatListHidden ? '@min-[40rem]:hidden' : '@min-[40rem]:flex'}`}
      >
        <ChatHistory
          chats={chats}
          currentChatId={conversation.chatId}
          query={chatQuery}
          onQueryChange={setChatQuery}
          onOpen={openChat}
        />
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize the chat list"
          tabIndex={0}
          {...chatListHandle}
          className="absolute inset-y-0 -right-1 w-2 cursor-col-resize touch-none hover:bg-slate-300/60 focus:bg-slate-300/60 focus:outline-none"
        />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-slate-200">
          <div className={`flex items-center gap-2 ${gutter} ${embedded ? 'py-2' : 'py-4'}`}>
            <button
              type="button"
              title="Show or hide the chats"
              aria-label="Chats"
              aria-expanded={chatListOverlay}
              onClick={() => setChatListOverlay((open) => !open)}
              className={`shrink-0 @min-[40rem]:hidden ${secondaryButton}`}
            >
              ☰
            </button>
            <button
              type="button"
              title="Show or hide the chats"
              aria-label="Chats"
              aria-expanded={!chatListHidden}
              onClick={toggleChatList}
              className={`hidden shrink-0 @min-[40rem]:block ${secondaryButton}`}
            >
              ☰
            </button>
            {!embedded && (
              <div className="flex flex-col gap-1">
                <h1 className="text-3xl font-semibold text-slate-900">Platform Mesh Copilot</h1>
                <p className="text-slate-600">
                  Ask questions about the OpenMFP and Platform Mesh libraries.
                </p>
              </div>
            )}
            {embedded && (
              <div role="group" aria-label="Text size" className="flex gap-1">
                <button
                  type="button"
                  title="Smaller text"
                  aria-label="Smaller text"
                  onClick={() => changeFontScale(-1)}
                  disabled={isSmallestFontScale(fontScale)}
                  className={secondaryButton}
                >
                  A−
                </button>
                <button
                  type="button"
                  title="Larger text"
                  aria-label="Larger text"
                  onClick={() => changeFontScale(1)}
                  disabled={isLargestFontScale(fontScale)}
                  className={secondaryButton}
                >
                  A+
                </button>
              </div>
            )}
            {turnCount > 0 && (
              <button
                type="button"
                onClick={startNewConversation}
                className={`ml-auto shrink-0 ${secondaryButton}`}
              >
                New conversation
              </button>
            )}
          </div>
        </header>

        <main className="flex-1 overflow-y-auto">
          <div className={`flex flex-col ${embedded ? 'gap-6 py-4' : 'gap-10 py-6'} ${gutter}`}>
            {turnCount === 0 ? (
              <section className="flex flex-col gap-2">
                <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                  Try one of these
                </h2>
                <div className="flex flex-wrap gap-2">
                  {EXAMPLE_QUESTIONS.map((example) => (
                    <button
                      key={example}
                      type="button"
                      onClick={() => void ask(example)}
                      className="rounded-full border border-slate-300 px-3 py-1 text-left text-sm text-slate-700 hover:bg-slate-100"
                    >
                      {example}
                    </button>
                  ))}
                </div>
              </section>
            ) : (
              conversation.turns.map((turn) => (
                <ConversationTurn
                  key={turn.id}
                  turn={turn}
                  onApply={() => void applyProposal(turn)}
                  onCancel={() => updateProposal(turn.id, { type: 'cancelled' })}
                />
              ))
            )}
            <div ref={threadEnd} />
          </div>
        </main>

        <footer className="border-t border-slate-200">
          <form onSubmit={submit} className={`flex flex-col gap-3 py-4 ${gutter}`}>
            <label htmlFor="question" className="sr-only">
              Question
            </label>
            <textarea
              id="question"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
              rows={embedded ? 2 : 3}
              placeholder={
                turnCount > 0
                  ? 'Ask a follow-up question…'
                  : 'How do I configure authentication for the portal server?'
              }
              className="w-full resize-y rounded-lg border border-slate-300 p-3 text-slate-900 shadow-sm focus:border-slate-500 focus:outline-none"
            />
            <div className="flex items-center justify-end gap-2">
              {catalog && model && (
                <>
                  <label htmlFor="model" className="sr-only">
                    Model
                  </label>
                  <select
                    id="model"
                    value={model}
                    onChange={(event) => selectModel(event.target.value)}
                    disabled={streaming}
                    className="mr-auto rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-700 disabled:cursor-not-allowed disabled:text-slate-400"
                  >
                    {catalog.models.map((option) => (
                      <option key={option.id} value={option.id}>
                        {describeModel(option)}
                      </option>
                    ))}
                  </select>
                </>
              )}
              {streaming && (
                <button
                  type="button"
                  onClick={stop}
                  className={secondaryButton}
                >
                  Stop
                </button>
              )}
              <button
                type="submit"
                disabled={!question.trim() || streaming}
                className={`rounded-lg bg-slate-900 font-medium text-white disabled:cursor-not-allowed disabled:bg-slate-400 ${buttonSize}`}
              >
                Send
              </button>
            </div>
          </form>
        </footer>
      </div>
    </div>
  )
}

export default App
