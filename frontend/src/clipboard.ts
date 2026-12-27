export type CopyResult = 'copied' | 'blocked'

export async function copyToClipboard(
  text: string,
  clipboard: Pick<Clipboard, 'writeText'> | undefined = navigator.clipboard,
): Promise<CopyResult> {
  if (!clipboard) {
    return 'blocked'
  }
  try {
    await clipboard.writeText(text)
    return 'copied'
  } catch {
    return 'blocked'
  }
}
