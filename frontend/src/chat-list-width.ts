import { type KeyboardEvent, type PointerEvent, type RefObject, useState } from 'react'

export const CHAT_LIST_WIDTH_KEY = 'pm-copilot.chat-list-width'

export function readChatListWidth(stored: string | null): number | null {
  const width = Number(stored)
  return stored !== null && Number.isFinite(width) && width > 0 ? width : null
}

function remInPixels(): number {
  return parseFloat(getComputedStyle(document.documentElement).fontSize)
}

export function useChatListWidth(panel: RefObject<HTMLElement | null>) {
  const [width, setWidth] = useState(() =>
    readChatListWidth(globalThis.localStorage?.getItem(CHAT_LIST_WIDTH_KEY) ?? null),
  )

  function resizeTo(next: number) {
    setWidth(next)
    localStorage.setItem(CHAT_LIST_WIDTH_KEY, String(next))
  }

  function renderedWidth(): number {
    return panel.current?.getBoundingClientRect().width ?? 0
  }

  function onPointerDown(event: PointerEvent<HTMLElement>) {
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  function onPointerMove(event: PointerEvent<HTMLElement>) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId) || !panel.current) {
      return
    }
    resizeTo(event.clientX - panel.current.getBoundingClientRect().left)
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (step === undefined) {
      return
    }
    event.preventDefault()
    resizeTo(renderedWidth() + step * remInPixels())
  }

  return { width, handle: { onPointerDown, onPointerMove, onKeyDown } }
}
