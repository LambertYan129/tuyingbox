import type { ReactNode } from 'react'
import { duration, seconds, trackName } from './EditorFiles'
import type { Format } from './EditorFiles'

export type Options = Record<string, any>
export type Tool = 'collage' | 'image' | 'video' | 'subtitle' | 'extract' | 'audio' | 'speed' | 'trim' | 'merge' | 'compress' | 'volume'
type Patch = (change: Options) => void
type Props = {
  type: Format
  tool: Tool
  o: Options
  patch: Patch
  media: any
  encoders?: string[]
}

const targets = {
  video: ['MP4', 'MKV', 'MOV', 'WebM'],
  audio: ['MP3', 'M4A', 'FLAC', 'WAV', 'AAC', 'OGG', 'Opus'],
  image: ['PNG', 'JPG', 'WebP', 'AVIF', 'GIF', 'GIF（低画质）', 'ICO', 'PDF'],
}
const encoderLabels: Record<string, string> = {
  cpu: 'CPU 软件编码', nvenc: 'NVIDIA NVENC', qsv: 'Intel Quick Sync', amf: 'AMD AMF',
}
const qualities = ['标准', '高画质 / 高音质', '小体积']

export function defaultsFor(type: Format, tool: Tool, settings: Options): Options {
  const common = {
    mode: ['extract', 'subtitle'].includes(tool) || (type === 'video' && tool === 'speed') ? tool : type,
    target: targets[type].includes(settings.target) ? settings.target : targets[type][0],
    quality: tool === 'compress' ? '小体积' : qualities.includes(settings.quality) ? settings.quality : '标准',
  }
  if (type === 'image') return { mode: 'image', target: common.target, imageQuality: 92, stripExif: true, rotation: 0, scale: 100, watermarkPosition: 'br' }
  return {
    ...common,
    ...(type === 'video' ? { encoder: 'auto' } : { track: 0 }),
    ...(tool === 'video' && { encoding: '自动' }),
    ...(tool === 'compress' && { encoding: '重新编码' }),
    ...(tool === 'merge' && { merge: true }),
    ...(tool === 'speed' && { speed: '1.5', by_duration: false }),
    ...(tool === 'volume' && { volume: 100 }),
    ...(tool === 'extract' && { lossless: true }),
    ...(tool === 'subtitle' && { subAction: 'burn' }),
  }
}

function timeValue(s: any) {
  const parts = String(s ?? '').trim().split(':')
  if (parts.length > 3 || parts.some((v, i) => !/^\d+(\.\d+)?$/.test(v) ||
    (i > 0 && +v >= 60) || (i < parts.length - 1 && !Number.isInteger(+v)))) return NaN
  return parts.reduce((a, v) => 60 * a + Number(v), 0)
}
export function validate(tool: Tool, o: Options, media: any) {
  if (o.suffix && /[<>:"/\\|?*\x00-\x1f]/.test(o.suffix)) return '文件名后缀中含有 Windows 不允许的字符。'
  const original = duration(media)
  if (tool === 'extract' && o.lossless) return ''
  if (tool === 'speed') {
    const value = o.by_duration ? timeValue(o.speed) : Number(o.speed)
    if (!(value > 0)) return o.by_duration ? '请输入有效的目标时长。' : '请输入有效的倍率。'
    if (o.by_duration && !original) return ''
    const ratio = o.by_duration ? original / value : value
    if (!(ratio >= 0.25 - 1e-9 && ratio <= 4 + 1e-9)) return o.by_duration ?
      '该文件的目标时长应在 ' + (original / 4).toFixed(3) + ' 到 ' + (original * 4).toFixed(3) + ' 秒之间。' : '倍率应在 0.25 至 4 之间。'
  }
  if (tool === 'trim') {
    const start = o.start ? timeValue(o.start) : 0
    const end = o.end ? timeValue(o.end) : Infinity
    if (Number.isNaN(start) || Number.isNaN(end)) return '请以秒数、分:秒或时:分:秒填写时间。'
    if (end <= start) return '结束时间应晚于开始时间。'
    if (original && start >= original) return '开始时间超出所选文件的时长。'
    if (original && end !== Infinity && end > original + 0.05) return '结束时间超出所选文件的时长。'
    if (!start && !o.end && !o.crop?.some(Number)) return o.mode === 'audio' ? '请输入需要保留的时间段。' : '请输入需要保留的时间段或画面区域。'
  }
  if (o.crop?.some(Number)) {
    const [x, y, w, h] = o.crop.map(Number)
    if (!(w > 0 && h > 0)) return '请填写裁剪宽度和高度。'
    const picture = media?.streams?.find((s: any) => s.codec_type === 'video' && !s.disposition?.attached_pic)
    const rotated = picture?.side_data_list?.some((s: any) => Math.abs(s.rotation) % 180 === 90)
    if (picture && (x + w > (rotated ? picture.height : picture.width) || y + h > (rotated ? picture.width : picture.height))) return '裁剪范围超出所选视频的画面尺寸。'
  }
  if (o.mode === 'image' && o.width && o.height && +o.width * +o.height > 100000000) return '输出图片不能超过 1 亿像素。'
  if (!o.merge && o.audioTracks?.length && media && o.audioTracks.some((i: number) =>
    i >= media.streams.filter((s: any) => s.codec_type === 'audio').length)) return '所选文件没有对应的音轨，请重新选择。'
  return ''
}

// Only send fields relevant to the operation. The UI still remembers hidden options.
export function requestOptions(o: Options): Options {
  const out = { ...o }
  const suffix = (o.suffix || '').trim()
  if (suffix) out.suffix = suffix
  else delete out.suffix
  delete out.subRevision
  if (o.mode === 'subtitle' && (o.subAction === 'soft' || o.keepSubs)) out.target = 'MKV'
  if (o.mode === 'extract' && o.lossless) return { mode: o.mode, target: o.target, track: o.track, lossless: true, ...(suffix && { suffix }) }
  if (o.mode === 'image') {
    if (o.width || o.height) delete out.scale
    if (!o.watermark?.trim()) delete out.watermarkPosition
    if (o.target === 'ICO' || o.target.startsWith('GIF')) delete out.imageQuality
  }
  if (o.mode === 'audio' || o.mode === 'extract') {
    if (['WAV', 'FLAC'].includes(o.target)) { delete out.bitrate; delete out.quality }
    if (o.target === 'Opus') delete out.sampleRate
  }
  if (o.mode === 'subtitle' && o.subAction === 'extract') delete out.audioTracks
  if (o.encoding === '仅无损封装' || (o.mode === 'subtitle' && ['soft', 'extract'].includes(o.subAction))) {
    for (const key of ['encoder', 'quality', 'width', 'height', 'fps', 'videoBitrate']) delete out[key]
  }
  if (out.target === 'WebM' && out.encoder) out.encoder = 'cpu'
  if (o.crop?.some(Number)) out.crop = o.crop.map(Number)
  else delete out.crop
  for (const key of Object.keys(out)) if (out[key] === '' || out[key] == null) delete out[key]
  for (const key of ['width', 'height', 'sampleRate', 'bitrate', 'videoBitrate', 'volume', 'fps', 'scale', 'imageQuality']) {
    if (key in out) out[key] = Number(out[key])
  }
  return out
}

// Imported settings can contain presets from a different release. Ignore
// source-bound state and reject malformed values before rendering controls.
export function loadPreset(type: Format, tool: Tool, settings: Options, saved: Options): Options | null {
  const fresh = defaultsFor(type, tool, settings)
  if (saved.mode !== fresh.mode || !targets[type].includes(saved.target)) return null
  const allowed = [
    ...Object.keys(fresh), 'audioTracks', 'width', 'height', 'fps', 'videoBitrate', 'sampleRate', 'bitrate',
    'crop', 'start', 'end', 'watermark', 'watermarkPosition', 'keepSubs', 'fontsDir', 'subRule', 'suffix',
  ]
  const out = { ...fresh }
  for (const [key, v] of Object.entries(saved)) {
    if (!allowed.includes(key) || v == null) continue
    if (key === 'crop' || key === 'audioTracks') {
      if (!Array.isArray(v) || (key === 'crop' && v.length !== 4) || !v.every((n) => Number.isInteger(n) && n >= 0)) return null
    } else if (key === 'subRule') {
      if (typeof v !== 'object' || Object.values(v).some((s) => typeof s !== 'string')) return null
    } else if (['watermark', 'watermarkPosition', 'fontsDir', 'subAction', 'encoder', 'suffix'].includes(key)) {
      if (typeof v !== 'string') return null
    } else if (typeof v === 'object') return null
    out[key] = v
  }
  return out
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="mp-field"><span>{label}</span>{children}</label>
}
type Item = string | [string, string]
function Choice({ label, value, items, change }: { label: string; value: any; items: Item[]; change: (s: string) => void }) {
  return <Field label={label}>
    <select value={value ?? ''} onChange={(e) => change(e.target.value)}>
      {items.map((v) => typeof v === 'string' ? <option key={v}>{v}</option> : <option key={v[0]} value={v[0]}>{v[1]}</option>)}
    </select>
  </Field>
}
function Check({ label, value, change }: { label: string; value: boolean; change: (v: boolean) => void }) {
  return <label className="mp-check"><input type="checkbox" checked={value} onChange={(e) => change(e.target.checked)} />{label}</label>
}
function Numeric({ label, value, change, min, max, step = 1, placeholder = '', required = false }: {
  label: string; value: any; change: (value: string) => void; min: number; max: number
  step?: number | 'any'; placeholder?: string; required?: boolean
}) {
  return <Field label={label}>
    <input type="number" value={value ?? ''} placeholder={placeholder} min={min} max={max} step={step} required={required}
      onChange={(e) => change(e.target.value)} />
  </Field>
}

function TimeFields({ tool, o, patch, media }: Props) {
  const length = duration(media)
  if (tool === 'speed') {
    const given = o.by_duration ? timeValue(o.speed) : Number(o.speed)
    const factor = o.by_duration ? length / given : given
    const summary = length && !validate('speed', o, media) ? seconds(length) + ' → ' + seconds(length / factor) + ' · ' + +factor.toFixed(3) + '×' : '支持 0.25–4 倍'
    return <div className="ed-grid">
      <Choice label="变速方式" value={o.by_duration ? '固定时长' : '固定倍率'} items={['固定倍率', '固定时长']}
        change={(v) => patch({ by_duration: v === '固定时长', speed: v === '固定时长' ? '' : '1.5' })} />
      {o.by_duration ? <Field label="目标时长">
        <input value={o.speed} required placeholder="秒数或时:分:秒" onChange={(e) => patch({ speed: e.target.value })} />
      </Field> : <Numeric label="倍率" value={o.speed} change={(speed) => patch({ speed })} min={0.25} max={4} step="any" required />}
      <div className="ed-hint"><strong>保持音高</strong><small>{summary}</small></div>
    </div>
  }
  return <div className="ed-grid">
    {(['start', 'end'] as const).map((key) => <Field key={key} label={key === 'start' ? '开始时间' : '结束时间'}>
      <input value={o[key] || ''} placeholder={key === 'start' ? '从头开始' : '直到结尾'} onChange={(e) => patch({ [key]: e.target.value })} />
    </Field>)}
    <div className="ed-hint"><strong>保留所选片段</strong><small>秒数、分:秒或时:分:秒</small></div>
  </div>
}
function Crop({ o, patch }: Props) {
  const crop = o.crop || ['', '', '', '']
  return <div className="ed-grid">
    {['左上角 X', '左上角 Y', '裁剪宽度', '裁剪高度'].map((title, i) =>
      <Numeric key={title} label={title + ' (px)'} value={crop[i]} min={i < 2 ? 0 : 1} max={100000}
        placeholder={i < 2 ? '0' : '不裁剪'} change={(value) => patch({ crop: crop.map((old: string, j: number) => i === j ? value : old) })} />)}
  </div>
}
function Dimensions({ o, patch, type }: Props) {
  const min = type === 'video' ? 2 : 1
  return <>
    <Numeric label="宽度 (px)" value={o.width} change={(width) => patch({ width })} min={min} max={32768 / min} step={min} placeholder="自动" />
    <Numeric label="高度 (px)" value={o.height} change={(height) => patch({ height })} min={min} max={32768 / min} step={min} placeholder="自动" />
  </>
}
function ImageOptions(props: Props) {
  const { o, patch } = props
  const png = o.target === 'PNG'
  return <>
    <div className="ed-grid">
      <Choice label="输出格式" value={o.target} items={targets.image} change={(target) => patch({ target })} />
      {!o.target.startsWith('GIF') && o.target !== 'ICO' &&
        <Numeric label={png ? '无损压缩力度 (%)' : '图片质量 (%)'} min={1} max={100}
          value={png && o.imageQuality !== '' ? 101 - Number(o.imageQuality) : o.imageQuality} change={(v) => patch({ imageQuality: png && v ? 101 - Number(v) : v })} required />}
      <Choice label="旋转" items={[['0', '不旋转'], ['270', '向左 90°'], ['90', '向右 90°'], ['180', '旋转 180°']]}
        value={o.rotation} change={(v) => patch({ rotation: Number(v) })} />
      <Check label="移除 EXIF 信息" value={o.stripExif} change={(stripExif) => patch({ stripExif })} />
    </div>
    <div className="ed-grid">
      <Dimensions {...props} />
      {o.width || o.height ? <div className="ed-hint"><strong>按像素设置</strong><small>只填一边可等比缩放</small></div> :
        <Numeric label="等比缩放 (%)" value={o.scale} min={1} max={1000} step="any" placeholder="100" change={(scale) => patch({ scale })} />}
    </div>
    <details className="ed-details" open={!!o.crop?.some(Number) || !!o.watermark}>
      <summary>画面裁剪与文字水印</summary>
      <Crop {...props} />
      <div className="ed-grid">
        <Field label="水印文字"><input maxLength={200} value={o.watermark || ''} placeholder="留空不添加" onChange={(e) => patch({ watermark: e.target.value })} /></Field>
        <Choice label="水印位置" items={[['br', '右下角'], ['bl', '左下角'], ['tr', '右上角'], ['tl', '左上角'], ['center', '居中']]}
          value={o.watermarkPosition} change={(watermarkPosition) => patch({ watermarkPosition })} />
      </div>
      <small>先裁剪，再旋转和缩放，最后添加水印。批量处理时请确认每张图片的尺寸。</small>
    </details>
  </>
}

function AudioOptions(props: Props) {
  const { o, patch, media, tool } = props
  const tracks: any[] = media?.streams?.filter((s: any) => s.codec_type === 'audio') || []
  const extracting = tool === 'extract'
  const copy = extracting && o.lossless
  const rates = !['WAV', 'FLAC'].includes(o.target)
  const max = o.target === 'MP3' ? 320 : o.target === 'Opus' ? 510 : 512
  const choices: Item[] = tracks.map((s, i) => [String(i), trackName(s, i)])
  if (!tracks[o.track]) choices.push([String(o.track), tracks.length ? '第 ' + (o.track + 1) + ' 条（未找到）' : '第 ' + (o.track + 1) + ' 条'])
  return <>
    <div className="ed-grid">
      {extracting && <Choice label="提取方式" value={copy ? '原始音轨' : '转为指定格式'} items={['原始音轨', '转为指定格式']}
        change={(v) => patch({ lossless: v === '原始音轨' })} />}
      <Choice label={o.merge ? '各段使用音轨' : '音轨'} value={o.track} change={(v) => patch({ track: Number(v) })} items={choices} />
      {copy ? <small>直接复制所选音轨，保留原始编码。</small> : <>
        <Choice label="输出格式" value={o.target} items={targets.audio} change={(target) => patch({ target, bitrate: '' })} />
        {rates && !o.bitrate && <Choice label="质量" value={o.quality} items={qualities} change={(quality) => patch({ quality })} />}
      </>}
    </div>
    {tool === 'volume' && <div className="ed-grid">
      <Numeric label="输出音量 (%)" value={o.volume} change={(volume) => patch({ volume })} min={0} max={500} step="any" required />
      <small>100% 保持原音量，0% 静音。调高音量可能引起失真。</small>
    </div>}
    {['trim', 'speed'].includes(tool) && <TimeFields {...props} />}
    {!copy && <div className="ed-grid">
      {rates && <Numeric label="自定义码率 (kbps)" value={o.bitrate} min={8} max={max} placeholder="使用质量预设" change={(bitrate) => patch({ bitrate })} />}
      {o.target !== 'Opus' ? <Choice label="采样率 (Hz)" items={[['', '自动'], '32000', '44100', '48000']} value={o.sampleRate}
        change={(sampleRate) => patch({ sampleRate })} /> : <small>Opus 使用 48000 Hz 采样率。</small>}
    </div>}
    {tracks.length > 1 && <small>批量任务按音轨序号匹配。切换文件可核对各条音轨的信息。</small>}
  </>
}

function AudioTracks({ o, patch, media }: Props) {
  const tracks: any[] = media?.streams?.filter((s: any) => s.codec_type === 'audio') || []
  const chosen: number[] | undefined = o.audioTracks
  const mode = !chosen ? 'all' : chosen.length ? 'pick' : 'mute'
  return <div className="ed-tracks">
    <Choice label="音轨" value={mode} items={[['all', '保留全部'], ['pick', '指定音轨'], ['mute', '静音']]}
      change={(v) => patch({ audioTracks: v === 'all' ? undefined : v === 'mute' ? [] : [0] })} />
    {chosen?.length ? <div className="ed-track-list">
      {tracks.length ? tracks.map((s, i) => <Check key={i} label={trackName(s, i)} value={chosen.includes(i)}
        change={(yes) => patch({ audioTracks: yes ? [...chosen, i].sort((a, b) => a - b) : chosen.filter((v) => v !== i) })} />)
        : <small>导入含音频的视频后可选择音轨。</small>}
    </div> : null}
  </div>
}

function VideoOptions(props: Props) {
  const { o, tool, patch, encoders } = props
  const soft = tool === 'subtitle' && o.subAction === 'soft'
  if (tool === 'subtitle' && o.subAction === 'extract') return null
  const copy = o.encoding === '仅无损封装' || soft
  const webm = o.target === 'WebM'
  const labels: Item[] = [['auto', encoders ? '自动选择' : '正在检测 GPU…'], ...((encoders || ['cpu']).map((key) => [key, encoderLabels[key] || key] as [string, string]))]
  if (o.encoder !== 'auto' && !(encoders || ['cpu']).includes(o.encoder)) labels.push([o.encoder, (encoderLabels[o.encoder] || o.encoder) + '（不可用）'])
  return <>
    {['trim', 'speed'].includes(tool) && <TimeFields {...props} />}
    {tool === 'trim' && <Crop {...props} />}
    <div className="ed-grid">
      {soft ? <div className="ed-hint"><strong>输出 MKV</strong><small>软字幕可在播放器中切换</small></div> :
        <Choice label="输出格式" value={o.keepSubs ? 'MKV' : o.target} items={o.keepSubs ? ['MKV'] : targets.video} change={(target) => patch({ target })} />}
      {tool === 'video' && <Choice label="封装方式" value={o.encoding} items={['自动', '仅无损封装', '重新编码']} change={(encoding) => patch({ encoding })} />}
      {!copy && <>
        {!o.videoBitrate && <Choice label="画质" value={o.quality} items={qualities} change={(quality) => patch({ quality })} />}
        <Choice label="视频编码器" value={webm ? 'cpu' : o.encoder}
          items={webm ? [['cpu', 'CPU · VP9']] : labels} change={(encoder) => patch({ encoder })} />
      </>}
    </div>
    <AudioTracks {...props} />
    {!copy && tool !== 'subtitle' && <details className="ed-details" open={tool === 'compress' || !!(o.width || o.height || o.fps || o.videoBitrate)}>
      <summary>分辨率、帧率与码率</summary>
      <div className="ed-grid">
        <Dimensions {...props} />
        <Numeric label="帧率 (fps)" value={o.fps} min={1} max={240} step="any" placeholder="与原片一致" change={(fps) => patch({ fps })} />
        <Numeric label="视频码率 (kbps)" value={o.videoBitrate} min={1} max={1000000} placeholder="使用画质预设" change={(videoBitrate) => patch({ videoBitrate })} />
      </div>
      <small>宽高请填写偶数，只填一边可保持比例。修改这些参数会重新编码视频。</small>
    </details>}
    {tool === 'video' && <small>{copy ? '只更换容器，音视频格式不兼容时停止。' : o.encoding === '自动' ?
      '优先无损封装。调整尺寸、帧率或码率时重新编码。' : '将按所选的编码器和画质重新编码。'}
      {o.target !== 'MKV' && '仅保留兼容的软字幕，保留全部请选择 MKV。'}</small>}
    {['speed', 'trim', 'merge'].includes(tool) && <small>变速、截取时间段或合并视频会改变时间轴，原有软字幕不会保留。</small>}
  </>
}

export function EditorControls(props: Props) {
  if (props.type === 'image') return <ImageOptions {...props} />
  if (props.type === 'audio') return <AudioOptions {...props} />
  return <VideoOptions {...props} />
}
