import { describe, expect, it } from 'vitest'
import { readChatListWidth } from './chat-list-width'

describe('readChatListWidth', () => {
  it('reads a stored width in pixels', () => {
    expect(readChatListWidth('320')).toBe(320)
    expect(readChatListWidth('320.5')).toBe(320.5)
  })

  it('ignores a missing or broken width', () => {
    expect(readChatListWidth(null)).toBeNull()
    expect(readChatListWidth('')).toBeNull()
    expect(readChatListWidth('wide')).toBeNull()
    expect(readChatListWidth('-5')).toBeNull()
    expect(readChatListWidth('Infinity')).toBeNull()
  })
})
