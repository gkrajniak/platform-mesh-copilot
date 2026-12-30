import { type SavedChat, chatTitle, searchChats } from './chat-history'

interface ChatHistoryProps {
  chats: SavedChat[]
  currentChatId: string | null
  query: string
  onQueryChange: (query: string) => void
  onOpen: (chat: SavedChat) => void
}

const UPDATED_FORMAT = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

function questionCount(chat: SavedChat): string {
  return chat.turns.length === 1 ? '1 question' : `${chat.turns.length} questions`
}

export function ChatHistory({ chats, currentChatId, query, onQueryChange, onOpen }: ChatHistoryProps) {
  const found = searchChats(chats, query)

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-2 p-2" aria-label="Chats">
      <label htmlFor="chat-search" className="sr-only">
        Search your questions
      </label>
      <input
        id="chat-search"
        type="search"
        value={query}
        onChange={(event) => onQueryChange(event.target.value)}
        placeholder="Search your questions…"
        className="w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
      />
      {chats.length === 0 ? (
        <p className="px-2 text-sm text-slate-500">No saved chats yet. Your chats are kept in this browser.</p>
      ) : found.length === 0 ? (
        <p className="px-2 text-sm text-slate-500">No question matches “{query.trim()}”.</p>
      ) : (
        <ul className="-mx-2 flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto px-2">
          {found.map((chat) => (
            <li key={chat.id}>
              <button
                type="button"
                onClick={() => onOpen(chat)}
                title={chatTitle(chat)}
                aria-current={chat.id === currentChatId ? 'true' : undefined}
                className="flex w-full flex-col rounded-lg px-2 py-1.5 text-left hover:bg-slate-100 aria-[current=true]:bg-slate-200"
              >
                <span className="truncate text-sm text-slate-900">{chatTitle(chat)}</span>
                <span className="text-xs text-slate-500">
                  {UPDATED_FORMAT.format(chat.updatedAt)} · {questionCount(chat)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
