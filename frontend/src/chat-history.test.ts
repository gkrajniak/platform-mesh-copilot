import { describe, expect, it } from 'vitest'
import { initialAnswer } from './answer'
import {
  CHAT_HISTORY_KEY,
  chatTitle,
  loadChats,
  newChatId,
  type SavedChat,
  saveChat,
  searchChats,
  storeChats,
} from './chat-history'
import type { Turn } from './conversation'
import { pendingProposal } from './proposal'

function turn(id: number, question: string, answer: Partial<Turn['answer']> = {}): Turn {
  return {
    id,
    question,
    modelName: null,
    answer: { ...initialAnswer, status: 'done', text: `About ${question}`, ...answer },
  }
}

function chat(id: string, updatedAt: number, ...questions: string[]): SavedChat {
  return { id, updatedAt, turns: questions.map((question, index) => turn(index + 1, question)) }
}

class MemoryStorage {
  items = new Map<string, string>()
  capacity = Number.POSITIVE_INFINITY

  getItem(key: string): string | null {
    return this.items.get(key) ?? null
  }

  setItem(key: string, value: string): void {
    if (value.length > this.capacity) {
      throw new DOMException('full', 'QuotaExceededError')
    }
    this.items.set(key, value)
  }
}

const PROPOSAL = pendingProposal({
  node: { label: 'Docs', path_segment: 'docs', url: 'https://example.com/', icon: null, order: 900 },
  contentConfiguration: { kind: 'ContentConfiguration', metadata: { name: 'copilot-docs' } },
  operation: 'create',
})

describe('chat history', () => {
  it('stores chats and loads them newest first', () => {
    const storage = new MemoryStorage()

    storeChats(storage, [chat('old', 1, 'First'), chat('new', 2, 'Second')])

    expect(loadChats(storage).map((saved) => saved.id)).toEqual(['new', 'old'])
  })

  it('ignores missing, broken and foreign stored values', () => {
    const storage = new MemoryStorage()
    expect(loadChats(storage)).toEqual([])
    expect(loadChats(undefined)).toEqual([])

    storage.setItem(CHAT_HISTORY_KEY, '{not json')
    expect(loadChats(storage)).toEqual([])

    storage.setItem(CHAT_HISTORY_KEY, JSON.stringify([{ id: 1 }, chat('ok', 1, 'Kept')]))
    expect(loadChats(storage).map((saved) => saved.id)).toEqual(['ok'])
  })

  it('drops the oldest chats until the rest fits into the storage', () => {
    const storage = new MemoryStorage()
    const chats = [chat('a', 3, 'Newest'), chat('b', 2, 'Middle'), chat('c', 1, 'Oldest')]
    storage.capacity = JSON.stringify(chats.slice(0, 2)).length

    const kept = storeChats(storage, chats)

    expect(kept.map((saved) => saved.id)).toEqual(['a', 'b'])
    expect(loadChats(storage).map((saved) => saved.id)).toEqual(['a', 'b'])
  })

  it('replaces a saved chat and moves it to the top', () => {
    const chats = [chat('a', 2, 'A'), chat('b', 1, 'B')]

    const saved = saveChat(chats, 'b', [turn(1, 'B'), turn(2, 'B again')], 3)

    expect(saved.map((entry) => entry.id)).toEqual(['b', 'a'])
    expect(saved[0].turns.map((entry) => entry.question)).toEqual(['B', 'B again'])
    expect(saved[0].updatedAt).toBe(3)
  })

  it('saves an unfinished answer as stopped', () => {
    const [saved] = saveChat([], 'a', [turn(1, 'Q', { status: 'streaming' })], 1)

    expect(saved.turns[0].answer.status).toBe('stopped')
  })

  it('saves an approval card that was not applied as expired', () => {
    const turns = [
      turn(1, 'Pending', { proposal: PROPOSAL }),
      turn(2, 'Failed', { proposal: { ...PROPOSAL, status: 'failed', detail: 'boom' } }),
      turn(3, 'Applied', { proposal: { ...PROPOSAL, status: 'applied' } }),
    ]

    const [saved] = saveChat([], 'a', turns, 1)

    expect(saved.turns.map((entry) => entry.answer.proposal?.status)).toEqual([
      'expired',
      'expired',
      'applied',
    ])
  })

  it('names a chat after its first question', () => {
    expect(chatTitle(chat('a', 1, 'How do I build it?', 'And test it?'))).toBe('How do I build it?')
  })

  it('searches only the questions, every word in any order and case', () => {
    const chats = [
      chat('spinner', 2, 'My node shows a SPINNER', 'how to turn off the loading indicator'),
      chat('build', 1, 'How do I build the portal?'),
    ]

    expect(searchChats(chats, 'spinner').map((found) => found.id)).toEqual(['spinner'])
    expect(searchChats(chats, 'indicator node').map((found) => found.id)).toEqual(['spinner'])
    expect(searchChats(chats, 'About')).toEqual([])
    expect(searchChats(chats, '  ')).toEqual(chats)
  })

  it('creates a new id for every chat', () => {
    expect(newChatId()).not.toBe(newChatId())
  })
})
