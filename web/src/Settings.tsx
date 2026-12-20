import { useEffect, useState } from 'react'
import { Check, ChevronRight, FolderOpen, LockKeyhole, LogIn, RefreshCw, Trash2, X } from 'lucide-react'
import { api, errorText, sites, size } from './bridge'
import { GlassButton } from './glass/glass-button'
const sections = ['常规', '外观', '下载', 'Cookies', '编辑', '网络', '更新', '日志', '关于']
const themeColors = {
  '#066957': '松绿',
  '#1853a1': '海蓝',
  '#a64b20': '琥珀',
  '#963753': '莓红',
}
function Text({ value, onSave, ...props }: any) {
  const [raw, edit] = useState(value)
  useEffect(() => edit(value), [value])
  return (
    <input
      {...props}
      value={raw}
      onChange={(e) => edit(e.target.value)}
      onBlur={() => value !== raw && onSave(raw)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur()
      }}
    />
  )
}

type SiteMap = Record<string, string>
function samePath(a: string, b: string) {
  const normalize = (path: string) => path.trim().replace(/^"|"$/g, '').replaceAll('/', '\\').toLowerCase()
  return !!a && !!b && normalize(a) === normalize(b)
}

function Cookies({ paths, set, notify, pick }: {
  paths: SiteMap
  set: (patch: { cookies: SiteMap }) => Promise<boolean>
  notify: (message: string) => void
  pick: (kind: string, filter: string) => Promise<string>
}) {
  const [status, setStatus] = useState<SiteMap>({})
  const [managed, setManaged] = useState<SiteMap>({})
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [scan, refresh] = useState(0)
  useEffect(() => {
    let active = true
    Promise.all([api('cookies'), api('managedCookies')])
      .then(([states, files]) => {
        if (active) {
          setStatus(states)
          setManaged(files)
        }
      })
      .catch((e) => active && setError(errorText(e)))
    return () => { active = false }
  }, [paths, scan])

  function save(site: string, path: string) {
    return set({ cookies: { [site]: path.trim() } })
  }
  async function edit(site: string, action: 'login' | 'delete' | 'file') {
    if (busy) return
    const name = sites[site]
    if (action === 'delete' && !confirm('删除 ' + name + ' 的本地登录副本？手动选择的文件会保留。')) return
    setBusy(site)
    setError('')
    try {
      if (action === 'delete') {
        if (!(await api('deleteCookies', { site }))) return
        if (samePath(paths[site], managed[site]) && !(await save(site, ''))) return
        notify(name + ' 本地副本已删除')
      } else {
        const file = action === 'login' ? await api('loginCookies', { site }) : await pick('file', 'txt')
        if (file && await save(site, file)) notify(name + (action === 'login' ? ' 登录状态已导入' : ' 文件已选择'))
      }
    } catch (e) {
      setError(name + ' · ' + errorText(e))
    } finally {
      setBusy('')
      refresh((n) => n + 1)
    }
  }
  return (
    <div className="cookie-panel">
      <div className="toolbar">
        <div>
          <b>在图影盒中登录，无需浏览器插件</b>
          <small>在独立窗口登录后，点击「保存登录状态」。本站 Cookies 将在本机按 Windows 账户加密保存。</small>
          <small>也可选择 Netscape 格式的 .txt 文件。检测仅检查本地文件，登录状态以网站为准。</small>
        </div>
        <button disabled={!!busy} onClick={() => { setError(''); refresh((n) => n + 1) }}>
          <RefreshCw size={15} />
          检测全部
        </button>
      </div>
      {error && <p className="failed" role="alert">{error}</p>}
      {Object.entries(sites).map(([k, v]) => {
        const path = paths[k] || ''
        const local = samePath(path, managed[k])
        return (
          <div className="pref cookie" key={k}>
            <div>
              <b>{v}</b>
              <small className={status[k] === '已配置' ? 'done' : ''}>{status[k] || '检测中…'}</small>
            </div>
            <button className="cookie-login" disabled={!!busy} onClick={() => edit(k, 'login')}>
              <LogIn size={16} />
              {busy === k ? '处理中…' : local ? '重新登录' : '登录并导入'}
            </button>
            <div className="cookie-files">
              {local ? (
                <span className="cookie-private">
                  <LockKeyhole size={15} />已在本机加密保存
                </span>
              ) : (
                <Text
                  aria-label={v + ' Cookies'}
                  value={path}
                  disabled={!!busy}
                  placeholder="粘贴 .txt 文件路径"
                  onSave={(value: string) => save(k, value)}
                />
              )}
              <button disabled={!!busy} title="选择 Netscape .txt 文件" onClick={() => edit(k, 'file')}>浏览</button>
              {path && !local && (
                <button
                  className="icon"
                  title="所在目录"
                  disabled={!!busy}
                  onClick={() => api('open', { path }).catch((e) => notify(errorText(e)))}
                >
                  <FolderOpen />
                </button>
              )}
              {path && (
                <button
                  className="icon"
                  title="移除配置，保留本地文件"
                  disabled={!!busy}
                  onClick={() => save(k, '')}
                >
                  <X />
                </button>
              )}
            </div>
            {managed[k] && (
              <div className="cookie-copy">
                {!local && (
                  <button className="ghost" disabled={!!busy} onClick={() => save(k, managed[k])}>
                    使用本地副本
                  </button>
                )}
                <button className="ghost" disabled={!!busy} onClick={() => edit(k, 'delete')}>
                  <Trash2 size={14} />删除本地副本
                </button>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

export default function Settings({
  s,
  set,
  replace,
  notify,
  tab,
  go,
  up,
  check,
  logs,
  clearLogs,
  install,
  version,
  installed,
}: any) {
  const [versions, setVersions] = useState<any>({})
  const [testing, test] = useState(''),
    [network, site] = useState('youtube')
  const [custom, customize] = useState(s.proxy && !['system', 'direct'].includes(s.proxy))
  function protect(fn: () => Promise<any>) {
    return fn().catch((e) => notify(e.message))
  }
  useEffect(() => {
    if (tab === 6) protect(async () => setVersions(await api('components')))
  }, [tab])
  const pick = async (kind: string, filter = '') => (await api('pick', { kind, filter }))[0]
  const row = (title: string, action: any, hint = '') => (
    <div className="pref" key={title}>
      <div>
        <b>{title}</b>
        {hint && <small>{hint}</small>}
      </div>
      {action}
    </div>
  )
  const toggle = (key: string, label: string, hint = '') =>
    row(
      label,
      <button
        role="switch"
        className="switch"
        aria-checked={!!s[key]}
        aria-label={label}
        onClick={() =>
          protect(async () => {
            if (key === 'startup') await api('startup', { on: !s[key] })
            set({ [key]: !s[key] })
          })
        }
      >
        <span />
      </button>,
      hint,
    )
  function choice(title: string, key: string, items: any, section = '') {
    const obj = section ? s[section] : s
    return row(
      title,
      <select
        aria-label={title}
        value={obj[key]}
        onChange={(e) => {
          const v = typeof obj[key] === 'number' ? Number(e.target.value) : e.target.value
          set(section ? { [section]: { ...obj, [key]: v } } : { [key]: v })
        }}
      >
        {Object.entries(items).map(([k, v]: any) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>,
    )
  }
  function folder(title: string, key: string, section = '') {
    const save = (v: string) => set(section ? { [section]: { ...s[section], [key]: v } } : { [key]: v })
    return row(
      title,
      <div className="inline stretch">
        <Text
          aria-label={title}
          value={(section ? s[section] : s)[key]}
          placeholder={section ? '留空时保存到源文件夹' : '使用默认目录'}
          onSave={save}
        />
        <button
          title="选择文件夹"
          className="icon"
          onClick={() =>
            protect(async () => {
              const v = await pick('folder')
              if (v) save(v)
            })
          }
        >
          <FolderOpen />
        </button>
      </div>,
    )
  }
  const range = (key: string, label: string, min: number, max: number, unit: string) =>
    row(
      label,
      <div className="inline">
        <input
          type="range"
          aria-label={label}
          value={s[key]}
          min={min}
          max={max}
          step={key === 'scale' ? 5 : 1}
          onChange={(e) => set({ [key]: Number(e.target.value) })}
        />
        <small>
          {s[key]}
          {unit}
        </small>
      </div>,
    )
  function exp(type: string) {
    protect(async () => {
      const path = await pick('save', type === 'log' ? 'txt' : 'json')
      if (path) notify(await api('export', { path, type }))
    })
  }
  async function prepare(data: any) {
    if (data.offline) {
      const path = await pick('file', 'zip')
      if (!path) return
      data = { path }
    }
    await install('prepare', data)
  }
  return (
    <section className="glass card settings">
      <div className="prefnav">
        {sections.map((v, i) => (
          <button key={i} aria-pressed={tab === i} onClick={() => go(i)}>
            {v}
          </button>
        ))}
      </div>
      <div className="preferences">
        {tab === 0 && (
          <>
            {toggle('remember', '记住上次打开的页面')}
            {toggle('startup', '开机时启动图影盒')}
            {toggle('tray', '关闭窗口时最小化到系统托盘', '右键托盘图标可完全退出。')}
            {toggle('notice', '任务结束时显示 Windows 通知')}
            {toggle('sound', '播放完成提示音')}
            {toggle('private', '无痕模式', '不保存后续下载历史，本次运行的任务和日志仍可查看。')}
            {row(
              '配置迁移',
              <div className="inline">
                <button
                  onClick={() =>
                    protect(async () => {
                      const path = await pick('file', 'json')
                      if (path) {
                        replace(await api('import', { path }))
                        notify('已导入设置')
                      }
                    })
                  }
                >
                  导入设置
                </button>
                <button onClick={() => exp('settings')}>导出设置</button>
              </div>,
              '支持导入旧版 settings.json，导出时排除 Cookies 和代理。',
            )}
            {row(
              '恢复默认设置',
              <button
                onClick={() =>
                  confirm('重置偏好和 Cookies 路径？不会删除个人文件。') &&
                  protect(async () => {
                    if (s.startup) await api('startup', { on: false })
                    replace(await api('reset'))
                  })
                }
              >
                重置
              </button>,
            )}
          </>
        )}
        {tab === 1 && (
          <>
            {row(
              '导航布局',
              <div className="seg">
                {[
                  ['side', '左侧导航'],
                  ['top', '顶部导航'],
                ].map(([k, v]) => (
                  <button aria-pressed={s.nav === k} key={k} onClick={() => set({ nav: k })}>
                    {v}
                  </button>
                ))}
              </div>,
            )}
            {choice('颜色模式', 'theme', { system: '跟随系统', light: '浅色', dark: '深色' })}
            {row(
              '主题色',
              <div className="inline colors" role="group" aria-label="主题色">
                {Object.entries(themeColors).map(([color, name]) => (
                  <button
                    aria-label={name}
                    title={name}
                    key={color}
                    style={{ background: color }}
                    aria-pressed={s.accent.toLowerCase() === color}
                    onClick={() => set({ accent: color })}
                  >
                    {s.accent.toLowerCase() === color && <Check size={16} strokeWidth={2.6} />}
                  </button>
                ))}
                <label className="custom-tone" title={'自定义主题色 ' + s.accent}>
                  <input
                    type="color"
                    aria-label="自定义主题色"
                    value={s.accent}
                    onChange={(e) => set({ accent: e.target.value })}
                  />
                  自定义
                </label>
              </div>,
            )}
            {range('scale', '界面缩放', 80, 150, '%')}
            {range('transparency', '玻璃透明度', 0, 85, '%')}
            {range('blur', '背景模糊', 0, 48, ' px')}
            {toggle('animations', '界面动画')}
            {toggle('lite', '低性能模式', '减少透明叠层并关闭 WebGL 折射。')}
          </>
        )}
        {tab === 2 && (
          <>
            {folder('默认目录', 'output')}
            {folder('图片目录', 'imageOutput')}
            {folder('视频目录', 'videoOutput')}
            {toggle('bySite', '按网站创建子目录')}
            {toggle('autoOpen', '完成后打开输出目录')}
            {choice('重复文件', 'duplicate', { skip: '跳过已存在文件', number: '保留并自动编号' })}
            {choice('并行下载任务数', 'concurrency', { 1: 1, 2: 2, 3: 3, 4: 4, 5: 5 })}
            {choice('失败重试次数', 'retries', { 0: 0, 1: 1, 2: 2, 3: 3, 5: 5, 10: 10 })}
            {choice(
              '默认清晰度',
              'quality',
              { best: '最佳', 2160: '4K', 1440: '2K', 1080: '1080p', 720: '720p', 480: '480p' },
              'video',
            )}
            {choice('默认格式', 'format', { auto: '自动', mp4: 'MP4', mkv: 'MKV', webm: 'WebM' }, 'video')}
            {choice('编码偏好', 'codec', { auto: '自动', h264: 'H.264', h265: 'H.265', av1: 'AV1' }, 'video')}
            <div className="block">
              <b>视频文件名模板</b>
              <Text
                aria-label="视频文件名模板"
                value={s.template}
                onSave={(template: string) => set({ template })}
              />
              <small>{'支持 {上传日期} {作者} {标题} {ID} {网站} {分辨率}，适用于 yt-dlp 下载。'}</small>
            </div>
          </>
        )}
        {tab === 3 && <Cookies paths={s.cookies} set={set} notify={notify} pick={pick} />}
        {tab === 4 && (
          <>
            {choice(
              '默认任务',
              'mode',
              {
                video: '视频格式转换',
                speed: '视频变速',
                subtitle: '字幕处理',
                extract: '提取视频音频',
                audio: '音频格式转换',
                image: '图片格式转换',
                collage: '拼图',
              },
              'convert',
            )}
            {choice('视频默认格式', 'target', { MP4: 'MP4', MKV: 'MKV', MOV: 'MOV', WebM: 'WebM' }, 'convert')}
            {choice(
              '默认质量',
              'quality',
              { 标准: '标准', '高画质 / 高音质': '高画质 / 高音质', 小体积: '小体积' },
              'convert',
            )}
            {folder('编辑输出目录', 'output', 'convert')}
            {choice(
              'PDF 默认分辨率',
              'pdfDpi',
              Object.fromEntries([150, 300, 450, 600, 900, 1200].map((n) => [n, n + ' DPI'])),
            )}
          </>
        )}
        {tab === 5 && (
          <>
            {row(
              '下载代理',
              <select
                aria-label="下载代理"
                value={custom ? 'custom' : s.proxy || 'system'}
                onChange={(e) => {
                  customize(e.target.value === 'custom')
                  if (e.target.value !== 'custom') set({ proxy: e.target.value })
                }}
              >
                <option value="system">跟随系统</option>
                <option value="direct">直连</option>
                <option value="custom">自定义</option>
              </select>,
            )}
            {custom &&
              row(
                '代理地址',
                <Text
                  value={['system', 'direct'].includes(s.proxy) ? '' : s.proxy}
                  placeholder="http://127.0.0.1:7890"
                  onSave={(proxy: string) => set({ proxy })}
                />,
                '支持 HTTP、HTTPS、SOCKS5，不含密码。',
              )}
            {range('timeout', '连接超时', 5, 120, ' 秒')}
            {row(
              '测试站点',
              <div className="inline">
                <select value={network} onChange={(e) => site(e.target.value)}>
                  {Object.entries(sites).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
                <button
                  disabled={!!testing}
                  onClick={() =>
                    protect(async () => {
                      test(network)
                      try {
                        notify(await api('network', { site: network }))
                      } finally {
                        test('')
                      }
                    })
                  }
                >
                  {testing ? '测试中…' : '测试连接'}
                </button>
              </div>,
            )}
          </>
        )}
        {tab === 6 && (
          <>
            {row(
              '图影盒 v' + version,
              <button className="primary" disabled={up.busy} onClick={() => check(false)}>
                {up.checking ? '检查中…' : '检查更新'}
              </button>,
              installed ? 'Windows 安装版' : 'Windows 便携版',
            )}
            {toggle('autoCheck', '自动检查更新', '启动和运行时检查，每 6 小时最多一次。')}
            {row(
              '本地离线升级',
              <button disabled={up.busy} onClick={() => protect(() => prepare({ offline: true }))}>
                选择更新包
              </button>,
              '选择图影盒官方发布的新版 ZIP 文件。',
            )}
            {up.info && (
              <div className="release">
                <b>{up.info.available ? '发现新版 v' + up.info.version : '当前没有更高版本'}</b>
                <small>{up.info.notice || ''}</small>
                {up.info.available && (
                  <>
                    <small>
                      预计增量 {size(up.info.download_size)} · 完整包 {size(up.info.size)}
                    </small>
                    <pre>{up.info.notes}</pre>
                    <div className="inline">
                      <button className="primary" disabled={up.busy} onClick={() => prepare({})}>
                        下载更新
                      </button>
                      <button
                        onClick={() => {
                          set({ skipped: up.info.version })
                          notify('已跳过此版本的自动提醒')
                        }}
                      >
                        跳过版本
                      </button>
                    </div>
                  </>
                )}
              </div>
            )}
            {up.progress && (
              <div className="block">
                <progress max={100} value={up.progress.percent} />
                <small>{up.progress.text}</small>
                {up.busy && <button onClick={() => api('cancel_update')}>取消下载</button>}
              </div>
            )}
            {up.pending && (
              <div className="toolbar">
                <button className="primary" onClick={() => install('install', {})}>
                  立即安装并重启
                </button>
                <button onClick={() => install('install', { onExit: true })}>退出时安装</button>
                <button onClick={() => install('discard', {})}>放弃更新</button>
              </div>
            )}
            <h3>运行组件</h3>
            {['yt-dlp', 'FFmpeg', 'Deno', 'Chromium'].map((k) =>
              row(
                k,
                <button disabled={up.busy} onClick={() => prepare({ component: k })}>
                  更新组件
                </button>,
                versions[k] || '正在读取版本…',
              ),
            )}
            <small>使用图影盒正式版随附的签名清单，仅更新有变化的组件。</small>
          </>
        )}
        {tab === 7 && (
          <>
            <div className="toolbar">
              <button onClick={() => exp('log')}>导出日志</button>
              <button onClick={clearLogs}>清空日志</button>
            </div>
            <pre>{logs.join('\n') || '暂时没有日志。'}</pre>
          </>
        )}
        {tab === 8 && (
          <div className="about">
            <img src="/app.png" width="72" />
            <h2>图影盒 v{version}</h2>
            <small>Windows x64 · {installed ? '安装版' : '便携版'}</small>
            <p>下载、整理与转换你的媒体文件。</p>
            <button onClick={() => api('github')}>
              GitHub 发布页 <ChevronRight size={16} />
            </button>
            <p>Liquid Glass UI · Bilal Abdullah Gürşen</p>
            <small>开源组件和许可见软件目录中的 THIRD_PARTY_NOTICES.md。</small>
          </div>
        )}
      </div>
    </section>
  )
}
