import type { AnswerState } from './answer'
import type { Turn } from './conversation'

export const CHAT_HISTORY_KEY = 'pm-copilot.chats'
export const CHAT_LIST_HIDDEN_KEY = 'pm-copilot.chat-list-hidden'

export interface SavedChat {
  id: string
  updatedAt: number
  turns: Turn[]
}

type ChatStorage = Pick<Storage, 'getItem' | 'setItem'>

const FINISHED: ReadonlySet<AnswerState['status']> = new Set(['done', 'stopped', 'error'])

function isSavedChat(value: unknown): value is SavedChat {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const chat = value as Partial<SavedChat>
  return (
    typeof chat.id === 'string' &&
    typeof chat.updatedAt === 'number' &&
    Array.isArray(chat.turns) &&
    chat.turns.every((turn) => typeof turn?.question === 'string' && typeof turn?.answer === 'object')
  )
}

function newestFirst(chats: SavedChat[]): SavedChat[] {
  return [...chats].sort((a, b) => b.updatedAt - a.updatedAt)
}

export function loadChats(storage: ChatStorage | undefined): SavedChat[] {
  const stored = storage?.getItem(CHAT_HISTORY_KEY)
  if (!stored) {
    return []
  }
  try {
    const parsed: unknown = JSON.parse(stored)
    return Array.isArray(parsed) ? newestFirst(parsed.filter(isSavedChat)) : []
  } catch {
    return []
  }
}

export function storeChats(storage: ChatStorage | undefined, chats: SavedChat[]): SavedChat[] {
  let kept = newestFirst(chats)
  while (storage && kept.length > 0) {
    try {
      storage.setItem(CHAT_HISTORY_KEY, JSON.stringify(kept))
      return kept
    } catch {
      kept = kept.slice(0, -1)
    }
  }
  return kept
}

function savedAnswer(answer: AnswerState): AnswerState {
  const status = FINISHED.has(answer.status) ? answer.status : 'stopped'
  const proposal =
    answer.proposal && ['pending', 'applying', 'failed'].includes(answer.proposal.status)
      ? { ...answer.proposal, status: 'expired' as const, detail: null }
      : answer.proposal
  return { ...answer, status, proposal }
}

export function savedTurns(turns: Turn[]): Turn[] {
  return turns.map((turn) => ({ ...turn, answer: savedAnswer(turn.answer) }))
}

export function saveChat(chats: SavedChat[], id: string, turns: Turn[], now: number): SavedChat[] {
  const chat = { id, updatedAt: now, turns: savedTurns(turns) }
  return newestFirst([chat, ...chats.filter((saved) => saved.id !== id)])
}

export function newChatId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
}

export function chatTitle(chat: SavedChat): string {
  return chat.turns[0]?.question ?? ''
}

export function searchChats(chats: SavedChat[], query: string): SavedChat[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) {
    return chats
  }
  return chats.filter((chat) => {
    const prompts = chat.turns.map((turn) => turn.question.toLowerCase()).join('\n')
    return words.every((word) => prompts.includes(word))
  })
}
