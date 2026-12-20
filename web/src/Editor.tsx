import { cloneElement, isValidElement, useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeftRight, AudioLines, Bookmark, Captions, Check, ChevronDown, Download, FileOutput,
  Folder, FolderOpen, Gauge, Images, LoaderCircle, Merge, Minimize2, Music, Plus, Scissors,
  Trash2, Volume2, X,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { errorText } from './bridge'
import { EditorFiles, MediaInfo, emptyFiles, directory, unquote } from './EditorFiles'
import type { Api, FileListState, Format } from './EditorFiles'
import { EditorControls, defaultsFor, loadPreset, requestOptions, validate } from './EditorControls'
import type { Options, Tool } from './EditorControls'
import SubtitlePanel from './SubtitlePanel'
import './Editor.css'

type Props = {
  api: Api
  page: string
  settings: Record<string, any>
  notify: (s: string, failure?: boolean) => void
  collage: ReactNode
  onPresets: (items: Preset[]) => Promise<boolean>
}
type Preset = { page: string; id: string; name: string; tool: Tool; options: Options }
type ToolItem = [Tool, string, LucideIcon]
const groups: Record<Format, ToolItem[]> = {
  image: [
    ['collage', '拼图', Images],
    ['image', '转换、裁剪与水印', ArrowLeftRight],
  ],
  audio: [
    ['audio', '格式转换', ArrowLeftRight],
    ['extract', '提取音轨', Music],
    ['trim', '截取', Scissors],
    ['merge', '合并', Merge],
    ['speed', '变速', Gauge],
    ['volume', '音量', Volume2],
  ],
  video: [
    ['video', '格式转换', ArrowLeftRight],
    ['subtitle', '字幕处理', Captions],
    ['speed', '变速', Gauge],
    ['trim', '裁剪', Scissors],
    ['merge', '合并', Merge],
    ['compress', '压缩', Minimize2],
  ],
}
const commands: Record<string, string> = {
  audio: '开始转换', image: '导出图片', video: '开始转换', speed: '开始变速',
  trim: '开始裁剪', merge: '合并文件', compress: '开始压缩', volume: '导出音频',
  extract: '提取音轨', burn: '压制字幕', dual: '双轨压制', separate: '分别压制', soft: '封装字幕',
}

function useProbe(api: Api, path: string | undefined) {
  const [resolved, resolve] = useState<{ key: string; data?: any; error?: string }>()
  useEffect(() => {
    if (!path) return
    let live = true
    const id = window.setTimeout(() => {
      api('probe', { path })
        .then((data) => { if (live) resolve({ key: path, data }) })
        .catch((e) => { if (live) resolve({ key: path, error: errorText(e) }) })
    }, 130)
    return () => { live = false; clearTimeout(id) }
  }, [api, path])
  return resolved?.key === path ? resolved : undefined
}

function Presets({ settings, page, onPresets, notify, tool, options, load, close }: Props & {
  tool: Tool
  options: Options
  load: (preset: Preset) => void
  close: () => void
}) {
  const presets: Preset[] = settings.editPresets || []
  const own = presets.filter((item) => item.page === page && item.tool === tool)
  const [name, setName] = useState('')
  const [confirm, ask] = useState('')
  const [saving, setSaving] = useState(false)
  const label = name.trim()
  const exists = own.find((item) => item.name === label)
  async function write(items: Preset[], message: string) {
    if (saving) return
    setSaving(true)
    try {
      if (await onPresets(items)) {
        notify(message)
        ask('')
        setName('')
      }
    } catch (e) { notify(errorText(e), true) } finally { setSaving(false) }
  }
  function save() {
    if (!label) return
    const safe = requestOptions(options)
    for (const key of ['subMap', 'externalFiles', 'subs', 'subFolder']) delete safe[key]
    const id = exists?.id || crypto.randomUUID()
    const next: Preset = { page, id, tool, name: label, options: safe }
    write(exists ? presets.map((item) => item.id === id ? next : item) : [...presets, next], '已保存预设「' + label + '」')
  }
  return <div className="ed-presets">
    <div className="ed-toolbar">
      <strong>当前工具的预设</strong>
      <button type="button" className="icon ghost" aria-label="关闭预设" onClick={close}><X /></button>
    </div>
    {!!own.length && <div className="ed-inline">
      {own.map((item) => <div className="ed-preset-item" key={item.id}>
        <button type="button" disabled={saving} title={'应用「' + item.name + '」'} onClick={() => load(item)}>
          <span>{item.name}</span>
        </button>
        <button type="button" aria-label={'删除「' + item.name + '」'} title="删除预设"
          disabled={saving} onClick={() => confirm === item.id ?
            write(presets.filter((v) => v.id !== item.id), '预设已删除') : ask(item.id)}>
          {confirm === item.id ? '确认删除' : <Trash2 size={13} />}
        </button>
        {confirm === item.id && <button type="button" aria-label="取消删除" onClick={() => ask('')}><X size={13} /></button>}
      </div>)}
    </div>}
    <div className="ed-inline ed-folders">
      <input value={name} placeholder="预设名称" aria-label="预设名称" maxLength={40} onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) save() }} />
      <button type="button" onClick={save} disabled={!label || saving}>
        {exists ? <Check size={16} /> : <Plus size={16} />}{exists ? '覆盖同名预设' : '保存当前参数'}
      </button>
    </div>
    <small>保留处理参数{tool === 'subtitle' ? '和字幕匹配规则' : ''}，不保存源文件列表和输出目录。</small>
  </div>
}

function Workspace(props: Props & { type: Format }) {
  const { type, page, settings, api, notify } = props
  const active = page === type + 'Edit'
  const defaults = settings.convert || {}
  const available = groups[type]
  const initial = available.find(([key]) => key === defaults.mode && !(type === 'audio' && key === 'speed'))
  const [tool, selectTool] = useState<Tool>(initial?.[0] || available[0][0])
  const [byTool, setOptions] = useState<Partial<Record<Tool, Options>>>({})
  const [sources, setSources] = useState<Partial<Record<Format, FileListState>>>({})
  const [presets, showPresets] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, showError] = useState('')
  const [output, setOutput] = useState<string>()
  const [encoders, setEncoders] = useState<string[]>()
  const controls = useRef<HTMLFormElement>(null)
  const last = useRef({ mode: defaults.mode, target: defaults.target, quality: defaults.quality })
  const outputPath = output ?? defaults.output ?? ''
  const format: Format = tool === 'extract' ? 'video' : type
  const files = sources[format] || emptyFiles
  const { paths, index } = files
  const current: string | undefined = paths[index] || paths[0]
  const info = useProbe(api, active && format !== 'image' ? current : undefined)
  const updating = scanning || busy
  const o = byTool[tool] || defaultsFor(type, tool, defaults)
  const isCollage = tool === 'collage'
  const isSubtitle = tool === 'subtitle'
  const patch = useCallback((delta: Options) => {
    setOptions((all) => ({ ...all, [tool]: { ...(all[tool] || defaultsFor(type, tool, defaults)), ...delta } }))
    showError('')
  }, [type, tool, defaults])
  useEffect(() => setOutput(undefined), [defaults.output])
  useEffect(() => {
    const prev = last.current
    last.current = { mode: defaults.mode, target: defaults.target, quality: defaults.quality }
    if (defaults.mode !== prev.mode && initial && !updating) selectTool(initial[0])
    if (defaults.target !== prev.target || defaults.quality !== prev.quality) {
      setOptions((all) => Object.fromEntries(Object.entries(all).map(([key, item]) => {
        const fresh = defaultsFor(type, key as Tool, defaults)
        return [key, { ...item,
          ...(type === 'video' && defaults.target !== prev.target && !item.keepSubs && item.subAction !== 'soft' && { target: fresh.target }),
          ...(defaults.quality !== prev.quality && fresh.quality && { quality: fresh.quality }),
        }]
      })))
    }
  }, [defaults.mode, defaults.target, defaults.quality])
  useEffect(() => {
    if (!active || type !== 'video' || encoders) return
    let live = true
    const id = window.setTimeout(() => {
      api('encoders').then((result) => { if (live) setEncoders(result) }).catch(() => { if (live) setEncoders(['cpu']) })
    }, 500)
    return () => { live = false; clearTimeout(id) }
  }, [active, type, api, encoders])

  function update(files: FileListState) {
    setSources((old) => ({ ...old, [format]: files }))
    showError('')
    if (type === 'video' && files.paths.length < paths.length) {
      setOptions((old) => {
        const previous = old.subtitle
        if (!previous?.subMap) return old
        const subMap = Object.fromEntries(files.paths.filter((path) => previous.subMap[path]).map((path) => [path, previous.subMap[path]]))
        return { ...old, subtitle: { ...previous, subMap } }
      })
    }
  }
  function apply(item: Preset) {
    const next = loadPreset(type, tool, defaults, item.options)
    if (!next) return notify('无法应用这个预设，请检查预设格式。', true)
    if (isSubtitle) {
      next.externalFiles = o.externalFiles
      next.subFolder = o.subFolder
      next.subRevision = crypto.randomUUID()
    }
    setOptions((all) => ({ ...all, [tool]: next }))
    showPresets(false)
    showError('')
    notify('已应用预设「' + item.name + '」')
  }
  const statuses: Record<string, string> = {}
  if (isSubtitle) for (const path of paths) {
    const chosen = o.subMap?.[path]
    const ready = o.subAction === 'dual' ? chosen?.length === 2 : !!chosen?.length
    statuses[path] = ready ? (chosen.length > 1 ? '已选 ' + chosen.length + ' 轨' : chosen[0].label || '已选字幕') : '待选择'
  }
  const destination = unquote(outputPath)
  const openPath = destination || (current && directory(tool === 'merge' ? paths[0] : current))
  async function submit() {
    if (updating) return
    if (!paths.length) return showError('请先添加文件或扫描目录。')
    if (tool === 'merge' && paths.length < 2) return showError('合并至少需要两个文件。')
    if (!controls.current?.reportValidity()) return
    const reason = validate(tool, requestOptions(o), info?.data)
    if (reason) return showError(reason)
    setBusy(true)
    showError('')
    try {
      const result = await api('submit', { kind: 'edit', paths, output: destination, options: requestOptions(o) })
      notify('已加入任务中心 · ' + result.count + ' 个任务')
    } catch (e) { showError(errorText(e)) } finally { setBusy(false) }
  }
  const count = paths.length
  const command = isSubtitle && o.subAction === 'extract' ? '提取字幕' : commands[isSubtitle ? o.subAction : tool]
  const hint = tool === 'merge' ? '拖动文件或按 Alt + ↑ / ↓ 排序，将按顺序合并。'
    : count ? 'Ctrl+A 全选 · Delete 移除 · 将处理整个列表' : '原文件将保留，重名时自动编号。'
  return <section hidden={!active} className="mp-card ed-work card glass">
    <div className="ed-toolbar ed-nav">
      <div className="ed-tabs" role="group" aria-label="编辑工具">
        {available.map(([key, label, Icon]) => (
          <button key={key} type="button" aria-pressed={tool === key} disabled={updating}
            onClick={() => { selectTool(key); showPresets(false); showError('') }}>
            <Icon size={16} strokeWidth={1.8} />{label}
          </button>
        ))}
      </div>
      {!isCollage && <button type="button" className="ghost" aria-expanded={presets}
        onClick={() => showPresets(!presets)} disabled={updating}>
        <Bookmark size={15} />预设<ChevronDown size={14} />
      </button>}
    </div>
    {type === 'image' && <div hidden={!isCollage} className="ed-collage">
      {isValidElement<{ page: string }>(props.collage) ? cloneElement(props.collage, { page: active && isCollage ? 'collage' : '' }) : props.collage}
    </div>}
    {!isCollage && <>
      {presets && <Presets {...props} options={o} tool={tool} load={apply} close={() => showPresets(false)} />}
      <div className="ed-inputs">
        <EditorFiles key={format} api={api} notify={notify} active={active} format={format} files={files}
          update={update} scanning={scanning} setScanning={setScanning} merge={tool === 'merge'}
          statuses={isSubtitle ? statuses : undefined}
          onSubtitles={isSubtitle ? (extra) => {
            const externalFiles = [...new Set([...(o.externalFiles || []), ...extra])]
            patch({ externalFiles })
            notify('已添加 ' + extra.length + ' 个外挂字幕文件')
          } : undefined} />
        {current && format !== 'image' && <MediaInfo path={current} media={info?.data} error={info?.error || ''} />}
      </div>
      {isSubtitle && <SubtitlePanel api={api} paths={paths} current={current} options={o} patch={patch} notify={notify} />}
      <form key={tool} ref={controls} className="ed-controls" onSubmit={(e) => { e.preventDefault(); submit() }}>
        <EditorControls type={type} tool={tool} o={o} patch={patch} media={info?.data} encoders={encoders} />
      </form>
      <div className="ed-destination">
        <div className="mp-label">输出目录</div>
        <div className="mp-row">
          <div className="mp-path">
            <Folder size={16} />
            <input aria-label="输出目录" value={outputPath} onChange={(e) => setOutput(e.target.value)}
              placeholder={tool === 'merge' ? '留空保存到第一个文件所在目录' : '留空保存到各源文件所在目录'} title={outputPath} />
          </div>
          <button type="button" onClick={async () => {
            try {
              const [folder] = await api('pick', { kind: 'folder' })
              if (folder) setOutput(folder)
            } catch (e) { showError(errorText(e)) }
          }}>浏览</button>
          <button type="button" className="icon" title="打开输出目录" aria-label="打开输出目录" disabled={!openPath}
            onClick={() => api('open', { path: openPath }).catch((e) => showError(errorText(e)))}><FolderOpen /></button>
        </div>
        <label className="ed-suffix">
          <span className="mp-label">文件名后缀</span>
          <input maxLength={80} placeholder="自动" value={o.suffix || ''} title="留空沿用自动命名。自定义后缀示例 _CHS"
            onChange={(e) => patch({ suffix: e.target.value })} />
        </label>
      </div>
      {error && <div className="mp-error" role="alert">{error}
        <button type="button" className="ghost icon" aria-label="关闭提示" onClick={() => showError('')}><X /></button>
      </div>}
      <div className="mp-actions">
        <small>{hint}</small>
        <button type="button" className="primary" onClick={submit} disabled={updating || !count}>
          {busy ? <LoaderCircle size={16} className="mp-spin" /> : tool === 'extract' ? <AudioLines size={17} /> :
            tool === 'image' ? <Download size={17} /> : <FileOutput size={17} />}
          {command || '开始处理'}{count ? ' · ' + count : ''}
        </button>
      </div>
    </>}
  </section>
}

function Opened(props: Props & { type: Format }) {
  const active = props.page === props.type + 'Edit'
  const [visited, visit] = useState(active)
  useEffect(() => { if (active) visit(true) }, [active])
  return visited || active ? <Workspace {...props} /> : null
}

export default function Editor(props: Props) {
  return <>{(['image', 'audio', 'video'] as const).map((type) => <Opened key={type} {...props} type={type} />)}</>
}
