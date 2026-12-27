import { describe, expect, it, vi } from 'vitest'
import { copyToClipboard } from './clipboard'

describe('copyToClipboard', () => {
  it('reports a successful copy', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)

    await expect(copyToClipboard('Run npm', { writeText })).resolves.toBe('copied')
    expect(writeText).toHaveBeenCalledWith('Run npm')
  })

  it('reports a copy the permissions policy blocks instead of throwing', async () => {
    const writeText = vi
      .fn()
      .mockRejectedValue(new DOMException('The Clipboard API has been blocked', 'NotAllowedError'))

    await expect(copyToClipboard('Run npm', { writeText })).resolves.toBe('blocked')
  })

  it('reports a missing clipboard as blocked', async () => {
    await expect(copyToClipboard('Run npm', undefined)).resolves.toBe('blocked')
  })
})
