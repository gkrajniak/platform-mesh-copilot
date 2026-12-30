import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ChatHistory } from './ChatHistory'
import { initialAnswer } from './answer'
import type { SavedChat } from './chat-history'

const CHATS: SavedChat[] = [
  {
    id: 'spinner',
    updatedAt: Date.UTC(2026, 11, 30, 12),
    turns: [
      { id: 1, question: 'Why does my node show a spinner?', modelName: null, answer: initialAnswer },
      { id: 2, question: 'How do I turn it off?', modelName: null, answer: initialAnswer },
    ],
  },
  {
    id: 'build',
    updatedAt: Date.UTC(2026, 11, 29, 12),
    turns: [{ id: 1, question: 'How do I build it?', modelName: null, answer: initialAnswer }],
  },
]

function render(chats: SavedChat[], query = '', currentChatId: string | null = null): string {
  return renderToStaticMarkup(
    <ChatHistory
      chats={chats}
      currentChatId={currentChatId}
      query={query}
      onQueryChange={() => {}}
      onOpen={() => {}}
    />,
  )
}

describe('ChatHistory', () => {
  it('lists the chats with their first question and question count', () => {
    const html = render(CHATS)

    expect(html).toContain('Search your questions')
    expect(html).toContain('Why does my node show a spinner?')
    expect(html).toContain('2 questions')
    expect(html).toContain('1 question<')
    expect(html).not.toContain('How do I turn it off?')
  })

  it('shows only the chats whose questions match the search', () => {
    const html = render(CHATS, 'turn off')

    expect(html).toContain('Why does my node show a spinner?')
    expect(html).not.toContain('How do I build it?')
  })

  it('marks the open chat', () => {
    expect(render(CHATS, '', 'build')).toContain('aria-current="true"')
  })

  it('explains an empty history and a search without results', () => {
    expect(render([])).toContain('No saved chats yet')
    expect(render(CHATS, 'kubernetes')).toContain('No question matches “kubernetes”')
  })
})
