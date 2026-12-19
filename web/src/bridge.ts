const host = (window as any).chrome?.webview
const pending = new Map<number, { resolve: (result: any) => void; reject: (error: Error) => void }>()
let serial = 0
export const api = (method: string, payload: any = {}): Promise<any> =>
  new Promise((resolve, reject) => {
    if (!host) return reject(new Error('请在 Windows 中运行图影盒.exe。'))
    const id = ++serial
    pending.set(id, { resolve, reject })
    host.postMessage({ method, payload, id })
  })
host?.addEventListener('message', ({ data }: any) => {
  if (data.event) {
    const name = data.event === 'drop' ? 'files-dropped' : 'box-' + data.event
    window.dispatchEvent(new CustomEvent(name, { detail: data.value }))
  } else {
    const promise = pending.get(data.id)
    if (data.error) promise?.reject(new Error(data.error))
    else promise?.resolve(data.value)
    pending.delete(data.id)
  }
})
window.addEventListener('dragover', (e) => {
  if (e.dataTransfer?.types.includes('Files')) e.preventDefault()
})
window.addEventListener('drop', (e) => {
  if (!e.dataTransfer?.files.length) return
  e.preventDefault()
  host?.postMessageWithAdditionalObjects({ method: 'drop' }, Array.from(e.dataTransfer.files))
})
export const sites: Record<string, string> = {
  youtube: 'YouTube',
  twitter: 'X / Twitter',
  instagram: 'Instagram',
  bilibili: '哔哩哔哩',
  douyin: '抖音',
  tiktok: 'TikTok',
}
export const active = (t: any) => ['running', 'waiting', 'paused', 'stopping'].includes(t.status)
export const size = (n: number) => (n ? (n / 1048576).toFixed(1) + ' MiB' : '0 B')
export const errorText = (e: any) => e?.message || String(e)
