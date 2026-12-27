import { useCallback, useEffect, useRef, useState } from 'react'
import { PORTAL_MESSAGE, type PortalContext, portalOrigin, readPortalContext } from './messages'
import { PORTAL_ORIGINS } from './origins'

export interface PortalConnection {
  context: PortalContext | null
  notifyContentChanged: () => void
}

export function usePortalContext(embedded: boolean): PortalConnection {
  const [context, setContext] = useState<PortalContext | null>(null)
  const origin = useRef<string | null>(null)

  useEffect(() => {
    if (!embedded || window.parent === window) {
      return
    }
    const onMessage = (event: MessageEvent) => {
      const next = readPortalContext(event, window.parent, PORTAL_ORIGINS)
      if (next) {
        origin.current = event.origin
        setContext(next)
      }
    }
    window.addEventListener('message', onMessage)
    const target = portalOrigin(
      Array.from(window.location.ancestorOrigins ?? []),
      document.referrer,
      PORTAL_ORIGINS,
    )
    if (target) {
      window.parent.postMessage({ type: PORTAL_MESSAGE.ready }, target)
    }
    return () => {
      window.removeEventListener('message', onMessage)
    }
  }, [embedded])

  const notifyContentChanged = useCallback(() => {
    if (origin.current) {
      window.parent.postMessage({ type: PORTAL_MESSAGE.contentChanged }, origin.current)
    }
  }, [])

  return { context, notifyContentChanged }
}
