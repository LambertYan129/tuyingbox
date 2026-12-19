import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowDown,
  ArrowDownUp,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Check,
  ChevronDown,
  ClipboardPaste,
  Download,
  FileImage,
  FilePlus2,
  FileText,
  Folder,
  FolderOpen,
  Images,
  Link2,
  LoaderCircle,
  Music,
  Plus,
  ScanSearch,
  SlidersHorizontal,
  Trash2,
  Video,
  X,
} from 'lucide-react'
import './MediaPages.css'

type Api = (method: string, payload?: any) => Promise<any>
type Props = {
  page: string
  api: Api
  settings: Record<string, any>
  notify: (message: string) => void
}
type Request = Record<string, any>
const fileName = (path: string) => path.split(/[\\/]/).pop() || path
const dirname = (path: string) => path.slice(0, Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\')) + 1)
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))
const valueOf = (input: string) => input.trim().replace(/^"(.*)"$/, '$1')
const seconds = (n: number) => Number(n.toFixed(2)) + ' 秒'

/** Keep each tool's work in progress when navigating to the queue or settings. */
export function MediaPages(props: Props) {
  return (
    <div className="mp-root" hidden={!['images', 'videos', 'collage', 'convert', 'pdf'].includes(props.page)}>
      <div hidden={props.page !== 'images'}>
        <Downloads {...props} images />
      </div>
      <div hidden={props.page !== 'videos'}>
        <Downloads {...props} />
      </div>
      <div hidden={props.page !== 'collage'}>
        <Collage {...props} />
      </div>
      <div hidden={props.page !== 'convert'}>
        <Converter {...props} />
      </div>
      <div hidden={props.page !== 'pdf'}>
        <Pdf {...props} />
      </div>
    </div>
  )
}

function useActions({ api, notify }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(payload: Request) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await api('submit', payload)
      notify('已加入任务中心 · ' + result.count + ' 个任务')
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }
  async function pick(kind: string, filter = ''): Promise<string[]> {
    try {
      return (await api('pick', { kind, filter })) || []
    } catch (err) {
      setError(message(err))
      return []
    }
  }
  async function open(path: string) {
    try {
      await api('open', { path: valueOf(path) })
    } catch (err) {
      setError(message(err))
    }
  }
  return { busy, error, setError, submit, pick, open }
}
type Actions = ReturnType<typeof useActions>

function useDrop(enabled: boolean, callback: (paths: string[]) => void) {
  const listener = useRef(callback)
  listener.current = callback
  useEffect(() => {
    if (!enabled) return
    const drop = (event: Event) => {
      const paths = (event as CustomEvent<string[]>).detail
      if (Array.isArray(paths) && paths.length) listener.current(paths)
    }
    window.addEventListener('files-dropped', drop)
    return () => window.removeEventListener('files-dropped', drop)
  }, [enabled])
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="mp-field">
      <span>{label}</span>
      {children}
    </label>
  )
}

type Option = string | [string, string]
function Choice({
  label,
  value,
  options,
  change,
  disabled,
}: {
  label: string
  value: string
  options: Option[]
  change: (v: string) => void
  disabled?: boolean
}) {
  return (
    <Field label={label}>
      <select value={value} disabled={disabled} onChange={(e) => change(e.target.value)}>
        {options.map((o) =>
          typeof o === 'string' ? (
            <option key={o}>{o}</option>
          ) : (
            <option key={o[0]} value={o[0]}>
              {o[1]}
            </option>
          ),
        )}
      </select>
    </Field>
  )
}

function Toggle({ label, checked, change }: { label: string; checked: boolean; change: (v: boolean) => void }) {
  return (
    <label className="mp-check">
      <input type="checkbox" checked={checked} onChange={(e) => change(e.target.checked)} />
      {label}
    </label>
  )
}

function Destination({
  actions,
  value,
  change,
  hint,
  openPath,
  file = false,
  download = false,
}: {
  actions: Actions
  value: string
  change: (v: string) => void
  hint: string
  openPath?: string
  file?: boolean
  download?: boolean
}) {
  const path = file ? dirname(value) : value || openPath
  const label = file ? '保存为' : download ? '下载目录' : '输出目录'
  return (
    <div className="mp-destination">
      <span className="mp-label">{label}</span>
      <div className="mp-row">
        <div className="mp-path">
          <Folder size={17} />
          <input
            aria-label={label}
            placeholder={hint}
            title={value || hint}
            value={value}
            onChange={(e) => change(e.target.value)}
          />
        </div>
        <button
          onClick={async () => {
            const [chosen] = file ? await actions.pick('save', 'png') : await actions.pick('folder')
            if (chosen) change(chosen)
          }}
        >
          浏览
        </button>
        <button
          className="icon"
          title="打开目录"
          aria-label="打开目录"
          disabled={!path}
          onClick={() => path && actions.open(path)}
        >
          <FolderOpen size={17} />
        </button>
      </div>
    </div>
  )
}

function ActionRow({
  actions,
  label,
  icon,
  onClick,
  disabled,
  children,
}: {
  actions: Actions
  label: string
  icon: ReactNode
  onClick: () => void
  disabled?: boolean
  children?: ReactNode
}) {
  return (
    <>
      {actions.error && (
        <div role="alert" className="mp-error">
          {actions.error}
          <button className="ghost icon" aria-label="关闭提示" onClick={() => actions.setError('')}>
            <X size={15} />
          </button>
        </div>
      )}
      <div className="mp-actions">
        <div className="mp-muted">{children}</div>
        <button className="primary" onClick={onClick} disabled={actions.busy || disabled}>
          {actions.busy ? <LoaderCircle className="mp-spin" size={17} /> : icon}
          {label}
        </button>
      </div>
    </>
  )
}

const sources = {
  twitter: ['X / Twitter', '账号或帖子链接', '@用户名、账号主页或帖子链接'],
  instagram: ['Instagram', '帖子、Reel 或限时动态（Stories）链接', '粘贴 Instagram 分享链接'],
  douyin: ['抖音', '抖音图文链接', '粘贴作品链接或完整分享文案'],
}
type Source = keyof typeof sources
function storyLink(line: string) {
  const match = line.match(
    /(?:^|[\s"'])(?:https?:\/\/)?(?:[\w-]+\.)*instagram\.com\/stories\/([\w.]+)(?:\/(\d+))?\/?(?:\?([^\s#]*))?(?=[\s#"'，。]|$)/i,
  )
  if (!match || match[1].toLowerCase() === 'highlights') return
  const id = match[2] || new URLSearchParams(match[3]).get('story_media_id')
  return id && /^\d+$/.test(id) ? 'single' : 'account'
}
const videoSites = {
  youtube: 'YouTube',
  twitter: 'X / Twitter',
  bilibili: '哔哩哔哩',
  douyin: '抖音',
  instagram: 'Instagram',
  tiktok: 'TikTok',
}
type VideoSite = keyof typeof videoSites
function Brand({ site }: { site: VideoSite }) {
  return (
    <span className={'mp-brand mp-' + site} aria-hidden="true">
      {site === 'youtube' ? (
        <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor">
          <path d="M7 5L20 12L7 19Z" />
        </svg>
      ) : site === 'bilibili' ? (
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth="2.1"
          strokeLinecap="round"
          fill="none"
        >
          <rect x="2" y="6" width="20" height="15" rx="4" />
          <path d="M6 2L10 6 M18 2 L14 6 M8 12V15 M16 12V15" />
        </svg>
      ) : site === 'twitter' ? (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
          <path
            d="M2 2h6.2L14 9.7 20.4 2h2.1l-7.6 9 7.9 11h-6.2l-6.2-8.5L3.2 22H1l8.4-9.8zM5 3.5l12.4 17h2.4L7.4 3.5z"
            fillRule="evenodd"
          />
        </svg>
      ) : site === 'instagram' ? (
        <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
          <rect x="3" y="3" width="18" height="18" rx="5" />
          <circle cx="12" cy="12" r="4" />
          <circle cx="17.5" cy="6.5" r=".5" />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
          <path d="M14 2h3a5 5 0 0 0 5 5v3a9 9 0 0 1-5-1.6V16a6.9 6.9 0 1 1-7-6.9v3.5a3.4 3.4 0 1 0 3.5 3.4V2z" />
        </svg>
      )}
    </span>
  )
}

const videoDefaults = {
  quality: 'best',
  format: 'auto',
  codec: 'auto',
  audio: 'video',
  subtitles: 'none',
  languages: 'zh.*,en.*',
  thumbnail: false,
  playlist: false,
}
function Downloads(props: Props & { images?: boolean }) {
  const { api, settings, images } = props
  const actions = useActions(props)
  const [site, setSite] = useState<Source>('twitter')
  const [values, setValues] = useState({ twitter: '', instagram: '', douyin: '', video: '' })
  const [since, setSince] = useState('')
  const [limit, setLimit] = useState('50')
  const [destination, setDestination] = useState<string | null>(null)
  const fallback = (images ? settings.imageOutput : settings.videoOutput) || settings.output || ''
  const output = destination ?? fallback
  const [overrides, setOverrides] = useState<Request>({})
  const video = { ...videoDefaults, ...settings.video, ...overrides }
  // A change to saved defaults should also affect an already open tool.
  useEffect(() => setDestination(null), [fallback])
  useEffect(() => setOverrides({}), [JSON.stringify(settings.video)])
  const patch = (field: string) => (value: string | boolean) => setOverrides((old) => ({ ...old, [field]: value }))
  const [expanded, setExpanded] = useState(false)
  const address = images ? site : 'video'
  const raw = values[address]
  const input = (v: string) => {
    setValues((old) => ({ ...old, [address]: v }))
    actions.setError('')
  }
  async function paste() {
    try {
      const text = String((await api('clipboard')) || '').trim()
      if (!text) return actions.setError('剪贴板中没有文字。')
      input(!images && raw.trim() ? raw.trim() + '\n' + text : text)
    } catch {
      actions.setError('无法读取剪贴板，请在输入框内按 Ctrl+V 粘贴。')
    }
  }
  function start() {
    if (!raw.trim()) return actions.setError('请先填写' + (images ? sources[site][1] : '视频链接') + '。')
    if (images && site === 'twitter' && limit && !/^[1-9]\d*$/.test(limit))
      return actions.setError('最多图片数应为正整数。')
    if (images && site === 'twitter' && since && !/^\d{4}-\d{2}-\d{2}$/.test(since))
      return actions.setError('起始日期请按 YYYY-MM-DD 填写。')
    actions.submit({
      kind: images ? 'images' : 'videos',
      raw: raw.trim(),
      options: images ? { site, since, limit: limit || '50' } : video,
      output: valueOf(output) || fallback,
    })
  }
  const count = raw.split(/\r?\n/).filter((line) => !!line.trim()).length
  const audioOnly = video.audio !== 'video'
  const stories = !images || site === 'instagram' ? raw.split(/\r?\n/).map(storyLink).filter(Boolean) : []
  return (
    <section className="mp-card card glass">
      {images && (
        <div className="mp-field">
          <span>图片来源</span>
          <div className="mp-sources">
            {(Object.keys(sources) as Source[]).map((s) => (
              <button
                key={s}
                aria-pressed={site === s}
                onClick={() => {
                  setSite(s)
                  actions.setError('')
                }}
              >
                <Brand site={s} />
                {sources[s][0]}
                {s === site && <Check size={15} />}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="mp-field">
        <div className="mp-between">
          <span className="mp-label">{images ? sources[site][1] : '视频链接'}</span>
          <div className="mp-inline">
            {raw && (
              <button className="ghost" onClick={() => input('')}>
                清空
              </button>
            )}
            <button className="ghost" onClick={paste}>
              <ClipboardPaste size={15} />
              粘贴
            </button>
          </div>
        </div>
        {images ? (
          <div className="mp-path">
            <Link2 size={17} />
            <input
              value={raw}
              aria-label={sources[site][1]}
              placeholder={sources[site][2]}
              onChange={(e) => input(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing) start()
              }}
            />
          </div>
        ) : (
          <>
            <textarea
              rows={4}
              spellCheck={false}
              value={raw}
              aria-label="视频链接"
              placeholder="粘贴视频链接，每行一个"
              onChange={(e) => input(e.target.value)}
            />
            <div className="mp-between mp-muted">
              <div className="mp-services" aria-label="支持的视频网站">
                {(Object.keys(videoSites) as VideoSite[]).map((key) => (
                  <span key={key}>
                    <Brand site={key} />
                    {videoSites[key]}
                  </span>
                ))}
              </div>
              {count > 0 && <span>{count} 个链接</span>}
            </div>
          </>
        )}
        {stories.length > 0 && (
          <div className="mp-story" role="status">
            <Brand site="instagram" />
            <div>
              <b>已识别 Instagram 限时动态{stories.length > 1 ? ' · ' + stories.length + ' 条' : ''}</b>
              <span>
                {stories.includes('account')
                  ? '链接未指定动态编号。只下载一条时，请粘贴含编号的完整链接。'
                  : images
                    ? '下载时自动识别图片或视频。'
                    : audioOnly
                      ? '仅从视频动态提取音频。'
                      : '这里只保存视频。若动态是图片，请改用「下载图片」。'}
                {!settings.cookies?.instagram && ' 可在「Cookies 设置」中登录 Instagram。'}
              </span>
            </div>
          </div>
        )}
      </div>
      {images && site === 'twitter' && (
        <div className="mp-grid">
          <Field label="起始日期（可选）">
            <input placeholder="YYYY-MM-DD" value={since} onChange={(e) => setSince(e.target.value)} />
          </Field>
          <Field label="最多图片数">
            <input
              type="number"
              min={1}
              placeholder="50"
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
            />
          </Field>
        </div>
      )}
      {!images && (
        <div className="mp-options">
          <div className="mp-grid">
            {!audioOnly && (
              <>
                <Choice
                  label="清晰度"
                  value={video.quality}
                  change={patch('quality')}
                  options={[
                    ['best', '最佳画质'],
                    ['2160', '4K · 2160p'],
                    ['1440', '2K · 1440p'],
                    ['1080', '1080p'],
                    ['720', '720p'],
                    ['480', '480p'],
                  ]}
                />
                <Choice
                  label="视频格式"
                  value={video.format}
                  change={patch('format')}
                  options={[
                    ['auto', '自动'],
                    ['mp4', 'MP4'],
                    ['mkv', 'MKV'],
                    ['webm', 'WebM'],
                  ]}
                />
              </>
            )}
            <Choice
              label="下载内容"
              value={video.audio}
              change={patch('audio')}
              options={[
                ['video', '视频和音频'],
                ['original', '仅原始音频'],
                ['mp3', '仅 MP3'],
                ['flac', '仅 FLAC'],
                ['wav', '仅 WAV'],
              ]}
            />
          </div>
          <div className="mp-between">
            <Toggle label="下载完整播放列表" checked={video.playlist} change={patch('playlist')} />
            <button className="ghost" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
              <SlidersHorizontal size={15} />
              更多选项
              <ChevronDown className={expanded ? 'mp-up' : ''} size={15} />
            </button>
          </div>
          {expanded && (
            <div className="mp-grid">
              {!audioOnly && (
                <Choice
                  label="视频编码偏好"
                  value={video.codec}
                  change={patch('codec')}
                  options={[
                    ['auto', '自动'],
                    ['h264', 'H.264'],
                    ['h265', 'H.265'],
                    ['av1', 'AV1'],
                  ]}
                />
              )}
              <Choice
                label="字幕"
                value={video.subtitles}
                change={patch('subtitles')}
                options={[
                  ['none', '不下载'],
                  ['manual', '原始字幕'],
                  ['auto', '自动生成'],
                  ['both', '两者都下载'],
                ]}
              />
              {video.subtitles !== 'none' && (
                <Field label="语言代码（逗号分隔）">
                  <input value={video.languages} onChange={(e) => patch('languages')(e.target.value)} />
                </Field>
              )}
              <Toggle label="保存封面" checked={video.thumbnail} change={patch('thumbnail')} />
            </div>
          )}
        </div>
      )}
      <Destination
        actions={actions}
        value={output}
        change={(v) => setDestination(v)}
        hint={fallback || '使用默认下载目录'}
        download
      />
      <ActionRow
        actions={actions}
        icon={<Download size={18} />}
        onClick={start}
        label={
          images ? (site === 'instagram' ? '下载图片和视频' : '下载图片') : audioOnly ? '下载音频' : '下载视频'
        }
      >
        {!images
          ? '可用画质和格式取决于视频来源。'
          : site === 'instagram'
            ? '自动识别并保存图片和视频。'
            : site === 'twitter'
              ? '按发布时间从新到旧下载。'
              : '每篇图文单独保存到作品目录。'}
      </ActionRow>
    </section>
  )
}

type Preview = { url: string; width: number; height: number }
type Photo = { id: number; path: string }
function Thumbnail({ path, api }: { path: string; api: Api }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    let active = true
    api('thumbnail', { path })
      .then((data) => {
        if (active) setUrl(data)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [path])
  return url ? <img className="mp-thumb" src={url} alt="" draggable={false} /> : <FileImage size={20} />
}
function Collage(props: Props) {
  const { api } = props
  const actions = useActions(props)
  const serial = useRef(0)
  const [photos, setPhotos] = useState<Photo[]>([])
  const [index, setIndex] = useState(0)
  const [horizontal, setHorizontal] = useState(false)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [previewError, setPreviewError] = useState('')
  const [output, setOutput] = useState('')
  const selected = useRef<HTMLButtonElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  function add(paths: string[]) {
    const images = paths.filter((p) => /\.(jpe?g|png|webp|gif|bmp|tiff?|avif|ico)$/i.test(p))
    if (!images.length) return actions.setError('请选择或拖入图片文件。')
    const added = images.map((path) => ({ path, id: ++serial.current }))
    setPhotos((old) => [...old, ...added])
    setIndex(photos.length)
    actions.setError('')
  }
  useDrop(props.page === 'collage', add)
  useEffect(() => {
    selected.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [index, horizontal])
  useEffect(() => {
    setPreview(null)
    setPreviewError('')
    if (!photos.length) return
    let active = true
    const timer = window.setTimeout(() => {
      api('preview', { paths: photos.map((p) => p.path), horizontal })
        .then((result) => {
          if (active) setPreview(result)
        })
        .catch((err) => {
          if (active) setPreviewError(message(err))
        })
    }, 160)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [photos, horizontal])
  function move(from: number, to: number) {
    const next = photos.slice()
    const [photo] = next.splice(from, 1)
    if (to >= 0) next.splice(to, 0, photo)
    setPhotos(next)
    setIndex(to < 0 ? Math.max(0, Math.min(from, next.length - 1)) : to)
  }
  async function save() {
    if (!photos.length) return actions.setError('请先添加图片。')
    const target = valueOf(output) || (await actions.pick('save', 'png'))[0]
    if (!target) return
    setOutput(target)
    await actions.submit({ kind: 'collage', paths: photos.map((p) => p.path), horizontal, output: target })
  }
  const tooBig = !!preview && preview.width * preview.height > 80000000
  const caption = preview ? preview.width + ' × ' + preview.height + ' px' : ''
  return (
    <section className="mp-card card glass">
      <div className="mp-between">
        <div className="mp-segment">
          <button aria-pressed={!horizontal} onClick={() => setHorizontal(false)}>
            <ArrowDown size={15} />
            竖向拼图
          </button>
          <button aria-pressed={horizontal} onClick={() => setHorizontal(true)}>
            <ArrowRight size={15} />
            横向拼图
          </button>
        </div>
        <button
          onClick={async () => {
            const paths = await actions.pick('files', 'images')
            if (paths.length) add(paths)
          }}
        >
          <Plus size={16} />
          添加图片
        </button>
      </div>
      <div className={'mp-studio' + (horizontal ? ' mp-horizontal' : '')}>
        {!!photos.length && (
          <div className="mp-order">
            <div className="mp-strip">
              {photos.map((photo, i) => (
                <button
                  key={photo.id}
                  ref={index === i ? selected : null}
                  aria-pressed={i === index}
                  onClick={() => setIndex(i)}
                  title={photo.path}
                  draggable
                  onDragStart={(event) => event.dataTransfer.setData('application/x-tuying-order', String(i))}
                  onDragOver={(event) => event.preventDefault()}
                  onDrop={(event) => {
                    event.preventDefault()
                    const data = event.dataTransfer.getData('application/x-tuying-order')
                    if (data && photos[Number(data)]) move(Number(data), i)
                  }}
                >
                  <small>{i + 1}</small>
                  <Thumbnail path={photo.path} api={api} />
                  <span>{fileName(photo.path)}</span>
                </button>
              ))}
            </div>
            <div className="mp-inline">
              <button
                className="icon"
                title={horizontal ? '左移' : '上移'}
                disabled={index === 0}
                onClick={() => move(index, index - 1)}
              >
                {horizontal ? <ArrowLeft size={16} /> : <ArrowUp size={16} />}
              </button>
              <button
                className="icon"
                title={horizontal ? '右移' : '下移'}
                disabled={index >= photos.length - 1}
                onClick={() => move(index, index + 1)}
              >
                {horizontal ? <ArrowRight size={16} /> : <ArrowDown size={16} />}
              </button>
              <button className="icon" title="移除所选" onClick={() => move(index, -1)}>
                <Trash2 size={16} />
              </button>
              <button
                className="ghost"
                onClick={() => {
                  setPhotos([])
                  setIndex(0)
                }}
              >
                清空
              </button>
            </div>
          </div>
        )}
        <button
          className="mp-preview"
          title={preview ? '点击查看大图' : '添加图片'}
          onClick={async () => {
            if (preview) return dialog.current?.showModal()
            const paths = await actions.pick('files', 'images')
            if (paths.length) add(paths)
          }}
        >
          {preview ? (
            <>
              <img src={preview.url} alt="拼图预览" />
              <span>{caption}</span>
            </>
          ) : !photos.length ? (
            <>
              <Images size={32} />
              <strong>添加或拖入图片</strong>
              <small>按第一张图片的{horizontal ? '高度' : '宽度'}等比拼接</small>
            </>
          ) : (
            previewError || (
              <>
                <LoaderCircle size={24} className="mp-spin" />
                正在生成预览
              </>
            )
          )}
        </button>
      </div>
      <dialog className="mp-dialog" ref={dialog} onClick={() => dialog.current?.close()}>
        {preview && <img src={preview.url} alt="拼图大图" />}
        <button className="icon" aria-label="关闭大图">
          <X size={18} />
        </button>
      </dialog>
      <Destination
        actions={actions}
        value={output}
        change={setOutput}
        file
        hint="留空时，保存前选择 PNG 文件位置"
      />
      <ActionRow
        actions={actions}
        icon={<FileImage size={17} />}
        label="保存拼图"
        disabled={tooBig}
        onClick={save}
      >
        {tooBig
          ? '成品超过 8000 万像素，请减少图片数量。'
          : photos.length
            ? photos.length + ' 张图片 · 拖动排序，点击预览可查看大图。'
            : '支持 JPG、PNG、WebP 等图片格式。'}
      </ActionRow>
    </section>
  )
}

function Pdf(props: Props) {
  const actions = useActions(props)
  const [source, setSource] = useState('')
  const [output, setOutput] = useState('')
  const [pages, setPages] = useState('')
  const [dpiOverride, setDpi] = useState('')
  const dpi = dpiOverride || String(props.settings.pdfDpi || 600)
  useEffect(() => setDpi(''), [props.settings.pdfDpi])
  useDrop(props.page === 'pdf', (paths) => {
    if (paths.length === 1 && /\.pdf$/i.test(paths[0])) {
      setSource(paths[0])
      actions.setError('')
    } else actions.setError('每次请拖入一份 PDF 文件。')
  })
  async function choose() {
    const [file] = await actions.pick('file', 'pdf')
    if (file) setSource(file)
  }
  function start() {
    if (!/\.pdf$/i.test(valueOf(source))) return actions.setError('请先选择 PDF 文件。')
    actions.submit({ kind: 'pdf', source: valueOf(source), output: valueOf(output), pages, dpi: Number(dpi) })
  }
  const inferred = source ? valueOf(source).replace(/\.pdf$/i, '_PNG') : ''
  return (
    <section className="mp-card card glass">
      <div className="mp-field">
        <span>PDF 文件</span>
        <div className="mp-row">
          <div className="mp-path">
            <FileText size={17} />
            <input
              aria-label="PDF 文件"
              value={source}
              placeholder="拖入一份 PDF，或输入文件路径"
              onChange={(e) => setSource(e.target.value)}
            />
          </div>
          <button onClick={choose}>选择 PDF</button>
        </div>
      </div>
      <div className="mp-grid">
        <Choice
          label="渲染精度"
          options={['150', '300', '450', '600', '900', '1200'].map((v) => [v, v + ' DPI'])}
          value={dpi}
          change={setDpi}
        />
        <Field label="导出页码">
          <input value={pages} onChange={(e) => setPages(e.target.value)} placeholder="例如 1-3,5，留空导出全部" />
        </Field>
      </div>
      <div className="mp-resolution">
        <FileImage size={28} />
        <div>
          以 A4 页面为例，每张约 {Math.round((Number(dpi) * 210) / 25.4)} ×{' '}
          {Math.round((Number(dpi) * 297) / 25.4)} px
          <div className="mp-muted">
            {Number(dpi) > 600
              ? '高精度渲染占用较多内存，单页上限为 1.5 亿像素。'
              : '直接渲染 PDF 原始内容。600 DPI 适合放大查看小字和表格。'}
          </div>
        </div>
      </div>
      <Destination
        actions={actions}
        value={output}
        change={setOutput}
        openPath={inferred}
        hint={inferred || '在 PDF 同目录新建「文件名_PNG」文件夹'}
      />
      <ActionRow actions={actions} icon={<Download size={17} />} label="导出 PNG" onClick={start}>
        每页单独保存，按原页码排序。
      </ActionRow>
    </section>
  )
}

const modes = {
  video: '视频格式转换',
  speed: '视频变速',
  subtitle: '压制 ASS 字幕',
  extract: '提取视频音频',
  audio: '音频格式转换',
  image: '图片格式转换',
}
type Mode = keyof typeof modes
const formats = {
  video: ['MP4', 'MKV', 'MOV', 'WebM'],
  audio: ['MP3', 'M4A', 'FLAC', 'WAV', 'AAC', 'OGG', 'Opus'],
  image: ['PNG', 'JPG', 'WebP', 'AVIF', 'GIF', 'GIF（低画质）', 'ICO', 'PDF'],
}
const sourceType = (mode: Mode) => (mode === 'image' ? 'image' : mode === 'audio' ? 'audio' : 'video')
const outputs = (mode: Mode) => formats[mode === 'extract' ? 'audio' : sourceType(mode)]
function duration(text: string) {
  const parts = text.trim().split(':')
  if (
    parts.length > 3 ||
    parts.some(
      (v, i) =>
        !v.trim() ||
        !(Number(v) >= 0) ||
        (i > 0 && Number(v) >= 60) ||
        (i < parts.length - 1 && !Number.isInteger(Number(v))),
    )
  )
    return NaN
  return parts.reduce((sum, s) => sum * 60 + Number(s), 0)
}

function Converter(props: Props) {
  const { api, notify } = props
  const actions = useActions(props)
  const defaults = props.settings.convert || {}
  const [modeOverride, setMode] = useState<Mode>()
  const mode: Mode = modeOverride || (Object.hasOwn(modes, defaults.mode) ? defaults.mode : 'video')
  const [targetOverride, setTarget] = useState('')
  const target = targetOverride || (outputs(mode).includes(defaults.target) ? defaults.target : outputs(mode)[0])
  const [qualityOverride, setQuality] = useState('')
  const quality = qualityOverride || defaults.quality || '标准'
  const [outputOverride, setOutput] = useState<string>()
  const output = outputOverride ?? defaults.output ?? ''
  const [encoding, setEncoding] = useState('自动')
  const [subtitle, setSubtitle] = useState('')
  const [track, setTrack] = useState('0')
  const [byDuration, setByDuration] = useState(false)
  const [rate, setRate] = useState('1.5')
  const [length, setLength] = useState('')
  const [scale, setScale] = useState('1')
  const [rotation, setRotation] = useState('0')
  const [input, setInput] = useState('')
  const [scanning, setScanning] = useState(false)
  const [files, setFiles] = useState<Record<string, string[]>>({})
  const [selected, setSelected] = useState<number[]>([])
  const [media, setMedia] = useState<any>(null)
  const [scroll, setScroll] = useState(0)
  const tree = useRef<HTMLDivElement>(null)
  const anchor = useRef(0)
  const cursor = useRef(0)
  const activeScan = useRef(0)
  const category = sourceType(mode)
  const paths = files[category] || []
  const selectedSet = new Set(selected)
  const current = paths[selected[0] ?? 0]
  const isAudio = mode === 'audio' || mode === 'extract'
  const needsProbe = isAudio || mode === 'speed'
  const showQuality =
    mode !== 'image' &&
    !(mode === 'video' && encoding === '仅无损封装') &&
    !(isAudio && ['WAV', 'FLAC'].includes(target))
  const streams = media?.streams || []
  const tracks = streams.filter((s: any) => s.codec_type === 'audio')
  const original = Number(
    media?.format?.duration || streams.find((s: any) => Number(s.duration) > 0)?.duration || 0,
  )
  const requested = duration(length)
  const factor = byDuration ? original / requested : Number(rate)
  const speedError =
    byDuration && (!Number.isFinite(requested) || requested <= 0)
      ? '请输入有效的时长。'
      : (!byDuration || original > 0) && !(factor >= 0.25 && factor <= 4)
        ? '变速倍率必须在 0.25× 至 4× 之间。'
        : ''
  const explain = {
    speed:
      speedError ||
      (original > 0
        ? '保持音高 · ' +
          seconds(original) +
          ' → ' +
          seconds(original / factor) +
          ' · ' +
          Number(factor.toFixed(3)) +
          '×'
        : '变速范围 0.25× 至 4×，自动保持音高。'),
    subtitle: '字幕烧录到画面中。手动指定后，当前列表将共用此字幕。',
    video:
      encoding === '自动'
        ? '优先无损封装，无法封装时重新编码。'
        : encoding === '仅无损封装'
          ? '保留原始画质，编码与封装格式不兼容时会提示失败。'
          : '按所选质量重新编码。',
    extract: '按音轨序号提取，所有视频使用同一序号。',
    audio: '尽量保留原有标签和封面，批量处理时使用同一音轨序号。',
    image: '按比例缩放并旋转图片，原文件会保留。',
  }
  useEffect(() => {
    setMode(undefined)
    setTarget('')
  }, [defaults.mode, defaults.target])
  useEffect(() => setQuality(''), [defaults.quality])
  useEffect(() => setOutput(undefined), [defaults.output])
  useEffect(() => {
    setSelected([])
    anchor.current = 0
    cursor.current = 0
    setTrack('0')
    tree.current?.scrollTo(0, 0)
  }, [mode])
  useEffect(() => {
    setMedia(null)
    if (!current || !needsProbe) return
    let active = true
    const timer = window.setTimeout(() => {
      api('probe', { path: current })
        .then((info) => {
          if (!active) return
          setMedia(info)
          setTrack((old) =>
            Number(old) < (info.streams || []).filter((s: any) => s.codec_type === 'audio').length ? old : '0',
          )
        })
        .catch(() => {})
    }, 180)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [current, needsProbe])
  function submit(sources: string[]) {
    if (mode === 'speed' && speedError) return actions.setError(speedError)
    if (mode === 'subtitle' && subtitle.trim() && !/\.ass$/i.test(valueOf(subtitle)))
      return actions.setError('请选择 ASS 字幕文件。')
    actions.submit({
      kind: 'convert',
      paths: sources,
      output: valueOf(output),
      options: {
        mode,
        target,
        quality,
        encoding,
        track: Number(track),
        by_duration: byDuration,
        speed: byDuration ? length : rate,
        scale: Number(scale),
        rotation: Number(rotation),
        subtitle: (mode === 'subtitle' && valueOf(subtitle)) || null,
      },
    })
  }
  async function scan(sources: string[], immediate = false) {
    if (scanning || !sources.length) return
    actions.setError('')
    const token = ++activeScan.current
    setScanning(true)
    try {
      const result: string[] = await api('scan', { paths: sources, mode })
      if (token !== activeScan.current) return
      const seen = new Set(paths.map((path) => path.toLowerCase()))
      const combined = paths.slice()
      for (const path of result) {
        const key = path.toLowerCase()
        if (!seen.has(key)) {
          combined.push(path)
          seen.add(key)
        }
      }
      if (combined.length === paths.length)
        return actions.setError(
          result.length ? '所选文件已在列表中。' : '当前任务没有匹配的文件，请检查路径和文件类型。',
        )
      setFiles((old) => ({ ...old, [category]: combined }))
      if (!paths.length) setSelected([0])
      if (immediate) submit(combined)
      else {
        if (combined.length > paths.length + 1) notify('新增 ' + (combined.length - paths.length) + ' 个文件')
        window.requestAnimationFrame(() => tree.current?.focus({ preventScroll: true }))
      }
    } catch (err) {
      if (token === activeScan.current) actions.setError(message(err))
    } finally {
      if (token === activeScan.current) setScanning(false)
    }
  }
  useDrop(props.page === 'convert', (raw) => {
    const paths = raw.filter((path) => !/\.ass$/i.test(path))
    if (mode === 'subtitle') {
      const ass = raw.find((path) => /\.ass$/i.test(path))
      if (ass) setSubtitle(ass)
    }
    if (paths.length) scan(paths)
  })
  async function chooseFolder() {
    const [folder] = await actions.pick('folder')
    if (folder) {
      setInput(folder)
      scan([folder])
    }
  }
  function scanInput(immediate = false) {
    const folder = valueOf(input)
    if (!folder) return actions.setError('请输入目录或选择文件。')
    scan([folder], immediate)
  }
  function remove() {
    if (scanning || !selected.length) return
    const kept = paths.filter((_, i) => !selectedSet.has(i))
    setFiles((old) => ({ ...old, [category]: kept }))
    setSelected([])
    anchor.current = 0
    cursor.current = 0
    if (!kept.length) setInput('')
  }
  function select(index: number, shiftKey: boolean, ctrlKey: boolean) {
    cursor.current = index
    if (shiftKey) {
      const start = Math.min(index, anchor.current)
      setSelected(Array.from({ length: Math.abs(index - anchor.current) + 1 }, (_, i) => start + i))
    } else {
      anchor.current = index
      setSelected(
        !ctrlKey ? [index] : selectedSet.has(index) ? selected.filter((i) => i !== index) : [...selected, index],
      )
    }
  }
  const rowHeight = 34
  const first = Math.max(0, Math.floor(scroll / rowHeight) - 5)
  return (
    <section className="mp-card mp-convert card glass">
      <div className="mp-grid">
        <Choice
          label="任务类型"
          options={Object.entries(modes)}
          value={mode}
          disabled={scanning}
          change={(v) => {
            if (scanning) return
            const next = v as Mode
            setMode(next)
            setTarget(outputs(next)[0])
            actions.setError('')
          }}
        />
        <Choice label="输出格式" value={target} change={setTarget} options={outputs(mode)} />
        {mode === 'video' && (
          <Choice
            label="封装方式"
            value={encoding}
            change={setEncoding}
            options={['自动', '仅无损封装', '重新编码']}
          />
        )}
        {showQuality && (
          <Choice
            label="质量"
            value={quality}
            change={setQuality}
            options={['标准', '高画质 / 高音质', '小体积']}
          />
        )}
        {isAudio && (
          <Choice
            label="音轨"
            value={track}
            change={setTrack}
            options={
              tracks.length
                ? tracks.map((s: any, i: number) => [
                    String(i),
                    '第 ' + (i + 1) + ' 条 · ' + (s.tags?.title || s.tags?.language || s.codec_name || ''),
                  ])
                : [['0', '第 1 条']]
            }
          />
        )}
        {mode === 'image' && (
          <>
            <Choice
              label="等比缩放"
              value={scale}
              change={setScale}
              options={[
                ['1', '100%'],
                ['0.75', '75%'],
                ['0.25', '25%'],
              ]}
            />
            <Choice
              label="旋转"
              value={rotation}
              change={setRotation}
              options={[
                ['0', '不旋转'],
                ['90', '向左 90°'],
                ['-90', '向右 90°'],
              ]}
            />
          </>
        )}
      </div>
      {mode === 'speed' && (
        <div className="mp-grid">
          <Choice
            label="变速方式"
            value={byDuration ? '固定时长' : '固定倍率'}
            change={(v) => setByDuration(v === '固定时长')}
            options={['固定倍率', '固定时长']}
          />
          {byDuration ? (
            <Field label="目标时长">
              <input
                value={length}
                onChange={(e) => setLength(e.target.value)}
                placeholder="秒数、分:秒或时:分:秒"
              />
            </Field>
          ) : (
            <Field label="倍率">
              <input
                type="number"
                min={0.25}
                max={4}
                step={0.05}
                value={rate}
                onChange={(e) => setRate(e.target.value)}
              />
            </Field>
          )}
        </div>
      )}
      {mode === 'subtitle' && (
        <div className="mp-row">
          <input
            aria-label="ASS 字幕"
            placeholder="留空自动匹配每个视频旁的同名 .ass 文件"
            value={subtitle}
            onChange={(e) => setSubtitle(e.target.value)}
          />
          <button
            onClick={async () => {
              const [path] = await actions.pick('file', 'ass')
              if (path) setSubtitle(path)
            }}
          >
            选择 ASS 字幕
          </button>
        </div>
      )}
      <div className="mp-muted">{explain[mode]}</div>
      <div className="mp-row mp-scan">
        <button
          disabled={scanning}
          onClick={async () => scan(await actions.pick('files', category === 'image' ? 'images' : category))}
        >
          <FilePlus2 size={16} />
          添加文件
        </button>
        <input
          aria-label="输入目录"
          value={input}
          disabled={scanning}
          onChange={(e) => setInput(e.target.value)}
          placeholder="输入目录，按回车扫描子目录"
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.nativeEvent.isComposing) scanInput()
          }}
        />
        <button disabled={scanning} title="选择输入目录并扫描" onClick={chooseFolder}>
          浏览
        </button>
        {scanning ? (
          <button
            onClick={async () => {
              ++activeScan.current
              try {
                await api('cancel_scan')
              } catch (err) {
                actions.setError(message(err))
              } finally {
                setScanning(false)
              }
            }}
          >
            <LoaderCircle className="mp-spin" size={15} />
            停止扫描
          </button>
        ) : (
          <button onClick={() => scanInput()}>
            <ScanSearch size={16} />
            扫描目录
          </button>
        )}
      </div>
      <div className="mp-files">
        <div className="mp-between">
          <span>
            文件列表 · {paths.length}
            {selected.length ? '　已选 ' + selected.length : ''}
          </span>
          <div className="mp-inline">
            <button
              className="ghost"
              disabled={!paths.length}
              onClick={() => {
                setSelected(paths.map((_, i) => i))
                tree.current?.focus()
              }}
            >
              全选
            </button>
            <button className="ghost" onClick={remove} disabled={!selected.length || scanning}>
              <Trash2 size={14} />
              移除所选
            </button>
          </div>
        </div>
        <div
          className="mp-tree"
          ref={tree}
          role="listbox"
          aria-label="待转换文件"
          aria-multiselectable="true"
          tabIndex={0}
          onScroll={(e) => setScroll(e.currentTarget.scrollTop)}
          onKeyDown={(e) => {
            if (e.ctrlKey && e.key.toLowerCase() === 'a') {
              e.preventDefault()
              setSelected(paths.map((_, i) => i))
            }
            if (e.key === 'Delete') {
              e.preventDefault()
              remove()
            }
            if (paths.length && ['ArrowUp', 'ArrowDown'].includes(e.key)) {
              e.preventDefault()
              const next = Math.max(
                0,
                Math.min(
                  paths.length - 1,
                  (selected.length ? cursor.current : -1) + (e.key === 'ArrowDown' ? 1 : -1),
                ),
              )
              select(next, e.shiftKey, false)
              if (next * rowHeight < scroll) e.currentTarget.scrollTop = next * rowHeight
              else if ((next + 1) * rowHeight > scroll + e.currentTarget.clientHeight)
                e.currentTarget.scrollTop = (next + 1) * rowHeight - e.currentTarget.clientHeight
            }
          }}
        >
          {paths.length ? (
            <div style={{ height: rowHeight * paths.length, position: 'relative' }}>
              {paths.slice(first, first + 28).map((path, offset) => {
                const i = first + offset
                return (
                  <div
                    role="option"
                    aria-selected={selectedSet.has(i)}
                    className="mp-file"
                    key={path}
                    title={path}
                    style={{ top: i * rowHeight, height: rowHeight }}
                    onClick={(e) => {
                      tree.current?.focus({ preventScroll: true })
                      select(i, e.shiftKey, e.ctrlKey)
                    }}
                  >
                    {category === 'image' ? (
                      <FileImage size={15} />
                    ) : category === 'audio' ? (
                      <Music size={15} />
                    ) : (
                      <Video size={15} />
                    )}
                    <span>{fileName(path)}</span>
                    <small>
                      <bdi dir="ltr">{dirname(path)}</bdi>
                    </small>
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="mp-empty">
              <FolderOpen size={23} />
              {scanning ? '正在扫描目录…' : '拖入文件或文件夹，自动筛选匹配格式'}
            </div>
          )}
        </div>
      </div>
      <Destination
        actions={actions}
        value={output}
        change={setOutput}
        openPath={current && dirname(current)}
        hint="留空保存到各源文件所在目录"
      />
      <ActionRow
        actions={actions}
        disabled={scanning}
        icon={<ArrowDownUp size={17} />}
        label={paths.length ? '开始转换 · ' + paths.length : '开始转换'}
        onClick={() => (paths.length ? submit(paths) : scanInput(true))}
      >
        Ctrl+A 全选 · Delete 移除 · 转换时处理整个列表
      </ActionRow>
    </section>
  )
}
