import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowDown, ArrowUp, ChevronDown, FileImage, FilePlus2, FolderOpen, Folders, GripVertical,
  Info, LoaderCircle, Music, ScanSearch, Trash2, Video, X,
} from 'lucide-react'
import { errorText } from './bridge'

export type Api = (method: string, payload?: any) => Promise<any>
export type Format = 'image' | 'video' | 'audio'
export type FileListState = { paths: string[]; selected: number[]; index: number }
export const emptyFiles: FileListState = { paths: [], selected: [], index: 0 }
export const fileName = (path: string) => path.split(/[\\/]/).pop() || path
export const directory = (path: string) => path.slice(0, Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\')) + 1)
export const unquote = (s: string) => s.trim().replace(/^"(.*)"$/, '$1')
const subtitles = /\.(ass|ssa|srt|vtt|sup|idx|sub|mks)$/i

type SourceProps = {
  api: Api
  notify: (msg: string, failure?: boolean) => void
  active: boolean
  format: Format
  files: FileListState
  update: (state: FileListState) => void
  scanning: boolean
  setScanning: (v: boolean) => void
  merge: boolean
  onSubtitles?: (paths: string[]) => void
  statuses?: Record<string, string>
}

const height = 36
export function EditorFiles(p: SourceProps) {
  const { api, active, format, files, update, merge, scanning, setScanning, notify } = p
  const { paths, selected, index } = files
  const [input, setInput] = useState('')
  const [folders, showFolders] = useState(false)
  const [scroll, setScroll] = useState(0)
  const [error, showError] = useState('')
  const list = useRef<HTMLDivElement>(null)
  const anchor = useRef(0)
  const scanId = useRef(0)
  const selectedSet = useMemo(() => new Set(selected), [selected])
  const sourceName = { video: '视频', image: '图片', audio: '音频' }[format]
  const Icon = { video: Video, image: FileImage, audio: Music }[format]
  const total = paths.length
  const start = Math.max(0, Math.floor(scroll / height) - 4)

  async function scan(items: string[]) {
    if (scanning || !items.length) return
    showError('')
    const id = ++scanId.current
    setScanning(true)
    try {
      const found: string[] = await api('scan', { mode: format, paths: items })
      if (id !== scanId.current) return
      const seen = new Set(paths.map((x) => x.toLowerCase()))
      const combined = [...paths]
      for (const path of found) {
        const key = path.toLowerCase()
        if (!seen.has(key)) {
          combined.push(path)
          seen.add(key)
        }
      }
      if (combined.length === total) {
        return showError(found.length ? '列表已包含这些文件。' : '没有找到匹配的' + sourceName + '文件，请检查路径和格式。')
      }
      update({ paths: combined, selected: total ? selected : [0], index: total ? index : 0 })
      if (combined.length - total > 1) notify('已添加 ' + (combined.length - total) + ' 个文件')
      requestAnimationFrame(() => list.current?.focus({ preventScroll: true }))
    } catch (e) {
      if (id === scanId.current) showError(errorText(e))
    } finally {
      if (id === scanId.current) setScanning(false)
    }
  }

  async function pick(folder = false) {
    try {
      const files: string[] = await api('pick', folder ? { kind: 'folder' } : { kind: 'files', filter: format === 'image' ? 'images' : format })
      if (!files?.length) return
      if (folder) setInput(files[0])
      await scan(files)
    } catch (e) { showError(errorText(e)) }
  }
  const drop = useRef<(items: string[]) => void>(() => {})
  drop.current = (items) => {
    if (scanning) return
    if (p.onSubtitles) {
      const subs = items.filter((v) => subtitles.test(v))
      if (subs.length) p.onSubtitles(subs)
      items = items.filter((v) => !subtitles.test(v))
    }
    if (items.length) scan(items)
  }
  useEffect(() => {
    if (!active) return
    const receive = (e: Event) => {
      const items = (e as CustomEvent<string[]>).detail
      if (Array.isArray(items) && items.length) drop.current(items)
    }
    window.addEventListener('files-dropped', receive)
    return () => window.removeEventListener('files-dropped', receive)
  }, [active])

  function reveal(i: number) {
    const el = list.current
    if (!el) return
    el.focus({ preventScroll: true })
    if (i * height < el.scrollTop) el.scrollTop = i * height
    if (height * (i + 1) > el.scrollTop + el.clientHeight) el.scrollTop = height * (i + 1) - el.clientHeight
  }
  function select(i: number, range = false, toggle = false) {
    if (i < 0 || i >= total) return
    let next: number[]
    if (range) {
      const origin = Math.min(anchor.current, total - 1)
      const first = Math.min(origin, i)
      next = Array.from({ length: Math.abs(origin - i) + 1 }, (_, n) => first + n)
    } else {
      anchor.current = i
      next = !toggle ? [i] : selectedSet.has(i) ? selected.filter((n) => n !== i) : [...selected, i]
    }
    update({ ...files, selected: next, index: i })
    reveal(i)
  }
  function selectAll() {
    update({ ...files, selected: paths.map((_, i) => i) })
    list.current?.focus({ preventScroll: true })
  }
  function remove() {
    if (scanning || !selected.length) return
    const kept = paths.filter((_, i) => !selectedSet.has(i))
    const i = Math.min(kept.length - 1, selected.reduce((min, n) => Math.min(min, n), total))
    anchor.current = Math.max(0, i)
    update(i < 0 ? emptyFiles : { paths: kept, selected: [i], index: i })
    if (i < 0) setScroll(0)
    else requestAnimationFrame(() => reveal(i))
  }
  function reorder(from: number, to: number) {
    if (scanning || !merge || from === to || !paths[from] || !paths[to]) return
    const next = [...paths]
    next.splice(to, 0, ...next.splice(from, 1))
    update({ paths: next, selected: [to], index: to })
    anchor.current = to
    reveal(to)
  }
  const directoryRow = (
    <div className="ed-inline ed-folders">
      <input aria-label="输入目录" placeholder="输入目录，按回车扫描所有子目录" value={input} disabled={scanning}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={(e) => {
          if (!e.nativeEvent.isComposing && e.key === 'Enter' && unquote(input)) {
            e.preventDefault()
            scan([unquote(input)])
          }
        }} />
      <button type="button" disabled={scanning} onClick={() => pick(true)}><FolderOpen size={16} />浏览</button>
      <button type="button" disabled={scanning || !unquote(input)} onClick={() => scan([unquote(input)])}>
        <ScanSearch size={16} />扫描目录
      </button>
    </div>
  )
  return (
    <div className="ed-files">
      <div className={'ed-toolbar' + (!total ? ' ed-drop' : '')}>
        {total ? (
          <div className="ed-inline">
            <span className="ed-count">{total} 个文件{selected.length ? ' · 已选 ' + selected.length : ''}</span>
            <button type="button" className="ghost" onClick={selectAll}>全选</button>
            <button type="button" className="ghost" onClick={remove} disabled={!selected.length || scanning}>
              <Trash2 size={14} />移除
            </button>
            {merge && <>
              <button type="button" className="ghost icon" title="上移" aria-label="上移"
                disabled={scanning || selected.length !== 1 || !selected[0]} onClick={() => reorder(selected[0], selected[0] - 1)}>
                <ArrowUp />
              </button>
              <button type="button" className="ghost icon" title="下移" aria-label="下移"
                disabled={scanning || selected.length !== 1 || selected[0] >= total - 1} onClick={() => reorder(selected[0], selected[0] + 1)}>
                <ArrowDown />
              </button>
            </>}
          </div>
        ) : (
          <div className="ed-inline">
            <Icon className="ed-drop-icon" size={26} strokeWidth={1.65} />
            <div>
              <strong>拖入{sourceName}或文件夹</strong>
              <small>{p.onSubtitles ? '可一起拖入外挂字幕' : '自动筛选所有子目录中的' + sourceName}</small>
            </div>
          </div>
        )}
        <div className="ed-inline">
          {scanning ? (
            <button type="button" onClick={async () => {
              ++scanId.current
              try { await api('cancel_scan') } catch (e) { showError(errorText(e)) } finally { setScanning(false) }
            }}><LoaderCircle className="mp-spin" size={16} />停止扫描</button>
          ) : <>
            <button type="button" onClick={() => pick()}><FilePlus2 size={16} />添加文件</button>
            <button type="button" aria-expanded={folders} onClick={() => showFolders(!folders)}>
              <Folders size={16} />输入目录<ChevronDown size={14} />
            </button>
          </>}
        </div>
      </div>
      {folders && directoryRow}
      {error && <div className="mp-error" role="alert">{error}
        <button type="button" className="ghost icon" aria-label="关闭提示" onClick={() => showError('')}><X /></button>
      </div>}
      {total > 0 && <div ref={list} tabIndex={0} role="listbox" aria-label="待处理文件" aria-multiselectable="true"
        className="ed-tree" title="Ctrl+A 全选 · Shift 连选 · Delete 移除" style={{ height: Math.min(4, total) * height + 2 }}
        onScroll={(e) => setScroll(e.currentTarget.scrollTop)}
        onKeyDown={(e) => {
          if (e.ctrlKey && e.key.toLowerCase() === 'a') { e.preventDefault(); selectAll() }
          if (e.key === 'Delete') { e.preventDefault(); remove() }
          const keys: Record<string, number> = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: total - 1 }
          if (Object.hasOwn(keys, e.key)) {
            e.preventDefault()
            if (e.altKey) reorder(index, keys[e.key])
            else select(keys[e.key], e.shiftKey)
          }
        }}>
        <div style={{ position: 'relative', height: total * height }}>
          {paths.slice(start, start + 18).map((path, j) => {
            const i = start + j
            const status = p.statuses?.[path]
            return <div key={path} role="option" aria-selected={selectedSet.has(i)} aria-posinset={i + 1} aria-setsize={total}
              className="ed-item" title={path} style={{ top: i * height, height }}
              onClick={(e) => select(i, e.shiftKey, e.ctrlKey)}
              draggable={merge && !scanning}
              onDragStart={(e) => e.dataTransfer.setData('application/x-editor-row', String(i))}
              onDragOver={(e) => { if (merge) e.preventDefault() }}
              onDrop={(e) => {
                const source = e.dataTransfer.getData('application/x-editor-row')
                if (source) { e.preventDefault(); reorder(Number(source), i) }
              }}>
              {merge ? <GripVertical size={15} /> : <Icon size={15} />}
              <span className="ed-index">{i + 1}</span><span className="ed-name">{fileName(path)}</span>
              {status ? <small>{status}</small> : <small className="ed-dir"><bdi dir="ltr">{directory(path)}</bdi></small>}
            </div>
          })}
        </div>
      </div>}
    </div>
  )
}

export function seconds(n: number) {
  if (!Number.isFinite(n) || n <= 0) return '—'
  const t = Math.round(n * 1000)
  const pair = (x: number) => String(x).padStart(2, '0')
  const tail = String(t % 1000).padStart(3, '0').replace(/0+$/, '')
  return [Math.floor(t / 3600000), Math.floor(t / 60000) % 60, Math.floor(t / 1000) % 60].map(pair).join(':') + (tail ? '.' + tail : '')
}
export function duration(media: any): number {
  return Number(media?.format?.duration || media?.streams?.find((s: any) => Number(s.duration) > 0)?.duration || 0)
}
export function trackName(s: any, i: number) {
  return [i + 1, s.tags?.language, s.tags?.title, s.codec_name?.toUpperCase(), s.channel_layout || (s.channels && s.channels + ' 声道')].filter(Boolean).join(' · ')
}
export function MediaInfo({ media, path, error }: { media: any; path: string; error: string }) {
  const [open, setOpen] = useState(false)
  if (!media) return <small className="ed-meta">{error || '正在读取媒体信息…'}</small>
  const streams: any[] = media.streams || []
  const video = streams.find((x) => x.codec_type === 'video' && !x.disposition?.attached_pic)
  const audio = streams.filter((x) => x.codec_type === 'audio')
  const subs = streams.filter((x) => x.codec_type === 'subtitle')
  const files = streams.filter((x) => x.codec_type === 'attachment' || x.disposition?.attached_pic)
  const [num, den] = String(video?.avg_frame_rate || video?.r_frame_rate || '').split('/').map(Number)
  const bitrate = Number(media.format?.bit_rate)
  const size = Number(media.format?.size)
  const transfer = video?.color_transfer
  const labels = [
    seconds(duration(media)),
    video && video.width + ' × ' + video.height,
    video?.codec_name?.toUpperCase(),
    audio.length + ' 条音轨',
    !!subs.length && subs.length + ' 条字幕',
  ]
  const details = [
    video?.profile,
    num && den && Number((num / den).toFixed(3)) + ' fps',
    bitrate && Math.round(bitrate / 1000) + ' kbps',
    size && (size / 1048576).toFixed(1) + ' MiB',
    video?.pix_fmt,
    video?.bits_per_raw_sample && video.bits_per_raw_sample + ' bit',
    video?.color_primaries,
    transfer === 'smpte2084' ? 'HDR (PQ)' : transfer === 'arib-std-b67' ? 'HDR (HLG)' : transfer,
  ].filter(Boolean)
  const group = (title: string, tracks: any[], name: (s: any, i: number) => string) => !!tracks.length && (
    <div><strong>{title}</strong>{tracks.map((s, i) => <div key={i}>{name(s, i)}</div>)}</div>
  )
  return <div className="ed-info">
    <div className="ed-toolbar">
      <small className="ed-meta">{labels.filter(Boolean).join(' · ')}</small>
      <button type="button" className="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Info size={15} />媒体信息<ChevronDown size={14} />
      </button>
    </div>
    {open && <div className="ed-stats">
      <strong>{fileName(path)}</strong>
      {!!details.length && <span>{details.join(' · ')}</span>}
      {group('音轨', audio, trackName)}
      {group('字幕', subs, trackName)}
      {group('附件与封面', files, (s) => s.tags?.filename || s.tags?.title || s.codec_name)}
      {group('章节', media.chapters || [], (s, i) => (+s.start_time === 0 ? '00:00:00' : seconds(+s.start_time)) + '　' + (s.tags?.title || '章节 ' + (i + 1)))}
    </div>}
  </div>
}
