import React, { lazy, Suspense, useEffect, useState, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Images,
  Video,
  PanelsTopLeft,
  AudioLines,
  Clapperboard,
  FileImage,
  ListChecks,
  History,
  Settings2,
  ChevronUp,
  ScrollText,
  Check,
  RefreshCw,
  X,
  ArrowRight,
  Cookie,
  PanelLeft,
} from 'lucide-react'
const GlassLens = lazy(() => import('./glass/glass-lens').then(m => ({ default: m.GlassLens })))
const GlassButton = lazy(() => import('./glass/glass-button'))
import { api, active, errorText, size } from './bridge'
import { MediaPages } from './MediaPages'
const Settings = lazy(() => import('./Settings'))
const Queue = lazy(() => import('./Queue'))
import './style.css'

const menu = [
  ['images', '下载图片', Images],
  ['videos', '下载视频', Video],
  ['imageEdit', '图片编辑', PanelsTopLeft],
  ['audioEdit', '音频编辑', AudioLines],
  ['videoEdit', '视频编辑', Clapperboard],
  ['pdf', 'PDF 转 PNG', FileImage],
  ['queue', '任务中心', ListChecks],
  ['history', '下载历史', History],
  ['settings', '设置', Settings2],
] as const
const match = matchMedia('(prefers-color-scheme: dark)')
function listen(key: string, fn: (value: any) => void) {
  const handle = (e: any) => fn(e.detail)
  window.addEventListener('box-' + key, handle)
  return () => window.removeEventListener('box-' + key, handle)
}
function App() {
  const [init, loaded] = useState<any>(),
    [s, replace] = useState<any>(),
    [fatal, fail] = useState('')
  const [painted, setPainted] = useState(false)
  const [page, navigate] = useState('videos'),
    [tab, setTab] = useState(0),
    [dark, sys] = useState(match.matches)
  const [tasks, refresh] = useState<any[]>([]),
    [history, records] = useState<any[]>([]),
    [logs, print] = useState<string[]>([])
  const [panel, expand] = useState(false),
    [toast, say] = useState(''),
    [showFailureLink, failureLink] = useState(false),
    [up, setUp] = useState<any>({}),
    [prompt, alertUpdate] = useState(false)
  const timer = useRef<number>(0),
    log = useRef<HTMLPreElement>(null),
    main = useRef<HTMLElement>(null)
  // The native login window can outlive the settings page that opened it.
  const cookiePaths = useRef<Record<string, string>>({})
  cookiePaths.current = s?.cookies || {}
  function notify(text: string, failure = false) {
    say(text)
    failureLink(failure)
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => say(''), failure ? 8500 : 4300)
  }
  const error = (e: any) => notify(errorText(e))
  async function patch(v: any) {
    const previous = cookiePaths.current
    if (v.cookies) {
      v = { ...v, cookies: { ...previous, ...v.cookies } }
      cookiePaths.current = v.cookies
    }
    replace((prev: any) => ({ ...prev, ...v }))
    try {
      await api('settings', v)
      return true
    } catch (e) {
      if (v.cookies) replace((prev: any) => prev.cookies === v.cookies ? { ...prev, cookies: previous } : prev)
      error(e)
      return false
    }
  }
  function goto(p: string, k = 0) {
    if (p === 'settings') setTab(k)
    navigate(p)
    if (s.remember && s.last !== p) patch({ last: p })
    if (main.current) main.current.scrollTop = 0
  }
  const update = (v: any) => setUp((a: any) => ({ ...a, ...v }))
  async function check(auto: boolean) {
    if (!auto) update({ busy: true, checking: true })
    try {
      const info = await api('check', { auto })
      if (info) {
        update({ info })
        if (auto && info.available) alertUpdate(true)
        if (!auto && !info.available) notify(info.notice || '已是最新版本')
      }
    } catch (e) {
      if (!auto) error(e)
    } finally {
      if (!auto) update({ busy: false, checking: false })
    }
  }
  async function install(method: string, p: any) {
    update({ busy: true, progress: null, ...(method === 'prepare' ? { pending: null } : {}) })
    try {
      const reply = await api(method, p)
      if (method === 'prepare') {
        update({ pending: reply })
        notify('更新包已通过验证')
      } else {
        update({ pending: null })
        if (p.onExit) notify('正常退出时将自动安装更新')
      }
    } catch (e) {
      error(e)
      update({ progress: null })
    } finally {
      update({ busy: false })
    }
  }
  useEffect(() => {
    const buffer = new Map<string, any>(),
      lines: string[] = []
    let dirty = false,
      newLog = false
    const scheme = () => sys(match.matches)
    match.addEventListener('change', scheme)
    const dispose = [
      listen('task', (t) => {
        buffer.set(t.id, t)
        dirty = true
      }),
      listen('remove', (key) => {
        buffer.delete(key)
        dirty = true
      }),
      listen('record', (r) => records((prev) => [r, ...prev].slice(0, 500))),
      listen('log', (line) => {
        lines.push(line)
        newLog = true
      }),
      listen('finished', (state) => {
        if (state === 'failed') {
          expand(true)
          notify('任务失败，可在任务中心查看原因和处理建议。', true)
        } else if (state === 'done') notify('任务队列已结束，可在任务中心查看结果。')
      }),
      listen('update', (progress) => update({ progress })),
      listen('clear', () => {
        lines.length = 0
        newLog = true
      }),
    ]
    const flush = setInterval(() => {
      if (dirty) {
        dirty = false
        refresh([...buffer.values()].reverse())
      }
      if (newLog) {
        newLog = false
        if (lines.length > 800) lines.splice(0, lines.length - 800)
        print(lines.slice())
      }
    }, 120)
    api('init')
      .then((result) => {
        const st = result.settings
        replace(st)
        loaded(result)
        records(result.history || [])
        api('ready').catch(() => {})
        if (result.result) notify(result.result)
        lines.push(...result.logs)
        newLog = true
        for (const task of result.tasks) buffer.set(task.id, task)
        dirty = true
        if (st.remember && menu.some(([k]) => k === st.last)) navigate(st.last)
      })
      .catch((e) => fail(errorText(e)))
    return () => {
      dispose.forEach((f) => f())
      clearInterval(flush)
      match.removeEventListener('change', scheme)
    }
  }, [])
  useEffect(() => {
    if (!init) return
    const warm = window.setTimeout(() => setPainted(true), 360)
    let active = true
    const historyTimer = window.setTimeout(() => {
      api('history').then(h => { if (active) records(h) }).catch(error)
    }, 80)
    return () => { active = false; clearTimeout(warm); clearTimeout(historyTimer) }
  }, [init])
  useEffect(() => {
    if (s) api('hostPrefs', { tray: s.tray, notice: s.notice, sound: s.sound }).catch(error)
  }, [s?.tray, s?.notice, s?.sound])
  useEffect(() => {
    if (!s?.autoCheck) return
    const soon = setTimeout(() => check(true), 4500),
      later = setInterval(() => check(true), 21600000)
    return () => {
      clearTimeout(soon)
      clearInterval(later)
    }
  }, [s?.autoCheck])
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [logs, panel])
  useEffect(() => {
    if (!s) return
    const html = document.documentElement,
      isDark = s.theme === 'dark' || (s.theme === 'system' && dark)
    html.dataset.theme = isDark ? 'dark' : 'light'
    html.dataset.motion = s.animations && !s.lite ? 'full' : 'none'
    html.dataset.lite = String(!!s.lite)
    html.style.setProperty('--color', s.accent)
    html.style.setProperty('--alpha', String(s.lite ? 0.97 : 1 - s.transparency / 100))
    html.style.setProperty('--blur', s.lite ? '0px' : s.blur + 'px')
    html.style.zoom = String(s.scale / 100)
  }, [s, dark])
  if (!s || !init)
    return (
      <div className="boot">
        <img src="/app.png" />
        {fatal ? <>
          <strong>初始化失败</strong><span>{fatal}</span>
          <div className="inline">
            <button onClick={() => api('restartApp')}>重试</button>
            <button onClick={() => api('exitApp')}>退出</button>
          </div></> : '正在连接媒体服务…'}
      </div>
    )
  const top = s.nav === 'top'
  const selected = menu.find(([k]) => k === page)!
  const running = tasks.filter(active)
  const recent = running.find((t) => t.status === 'running') || running[0]
  const last = logs.at(-1) || '就绪'
  const clearLogs = () =>
    api('clear_log')
      .then(() => window.dispatchEvent(new Event('box-clear')))
      .catch(error)
  return (
    <div className={'shell ' + (top ? 'top' : 'side')}>
      <aside className="rail glass">
        <div className="brand">
          <img src="/app.png" alt="" />
          <strong>图影盒</strong>
        </div>
        <nav
          role="tablist"
          aria-label="功能"
          aria-orientation={top ? 'horizontal' : 'vertical'}
          data-glass-host=""
        >
          {painted && !s.lite && s.animations && <Suspense fallback={null}><GlassLens value={page} orientation={top ? 'horizontal' : 'vertical'} /></Suspense>}
          {menu.map(([key, title, Icon], idx) => (
            <button
              role="tab"
              aria-label={title}
              aria-selected={key === page}
              key={key}
              title={title}
              onClick={() => goto(key)}
              onKeyDown={(e) => {
                const d = ['ArrowRight', 'ArrowDown'].includes(e.key)
                  ? 1
                  : ['ArrowLeft', 'ArrowUp'].includes(e.key)
                    ? -1
                    : 0
                if (d) {
                  e.preventDefault()
                  const n = (idx + d + menu.length) % menu.length
                  goto(menu[n][0])
                  ;(e.currentTarget.parentNode as Element).querySelectorAll('button')[n].focus()
                }
              }}
            >
              {key === page && <span data-glass-highlight="" />}
              <span className="navlabel">
                <Icon size={19} strokeWidth={1.8} />
                <span>{title}</span>
                {key === 'queue' && running.length > 0 && <em>{running.length}</em>}
                {key === 'settings' && up.info?.available && <i />}
              </span>
            </button>
          ))}
        </nav>
        <button className="version ghost" onClick={() => goto('settings', 6)} title="软件更新">
          <span>v{init.version}</span>
          <RefreshCw size={13} />
        </button>
      </aside>
      <div className="work">
        <main ref={main}>
          <header>
            <h1>{selected[1]}</h1>
            <div className="inline">
              {page !== 'queue' && recent && (
                <button className="ghost live" onClick={() => goto('queue')}>
                  <i />
                  {running.length} 个任务
                </button>
              )}
              {['videos', 'images'].includes(page) &&
                (!painted || s.lite || !s.animations ? (
                  <button onClick={() => goto('settings', 3)}>
                    <Cookie size={16} />
                    Cookies 设置
                  </button>
                ) : (
                  <Suspense fallback={<button onClick={() => goto('settings', 3)}><Cookie size={16}/>Cookies 设置</button>}>
                  <GlassButton
                    size="sm"
                    className="cookie-btn"
                    icon={<Cookie size={16} />}
                    onClick={() => goto('settings', 3)}
                  >
                    Cookies 设置
                  </GlassButton></Suspense>
                ))}
              <button
                title={top ? '切换到左侧导航' : '切换到顶部导航'}
                aria-label="切换导航布局"
                className="icon"
                onClick={() => patch({ nav: top ? 'side' : 'top' })}
              >
                <PanelLeft />
              </button>
            </div>
          </header>
          <MediaPages page={page} api={api} settings={s} notify={notify} onPresets={(editPresets) => patch({editPresets})} />
          <Suspense fallback={<p role="status">正在加载…</p>}>
          {page === 'queue' && <Queue tasks={tasks} notify={notify} openCookies={() => goto('settings', 3)} />}
          {page === 'history' && (
            <Queue
              key="history"
              history
              tasks={history}
              notify={notify}
              clear={() =>
                api('clear_history')
                  .then(() => records([]))
                  .catch(error)
              }
            />
          )}
          {page === 'settings' && (
            <Settings
              {...{ s, replace, tab, notify, up, check, logs, clearLogs, install }}
              set={patch}
              go={setTab}
              version={init.version}
              installed={init.installed}
            />
          )}
          </Suspense>
        </main>
        <footer className="glass">
          <button aria-expanded={panel} className="log-toggle" onClick={() => expand(!panel)}>
            <ScrollText size={16} />
            <b>任务日志</b>
            <span>{recent ? recent.title + ' · ' + (recent.detail || recent.progress + '%') : last}</span>
            {recent && <progress max={100} value={recent.progress || undefined} />}
            <ChevronUp size={16} />
          </button>
          {panel && <pre ref={log}>{logs.join('\n') || '暂无记录'}</pre>}
        </footer>
      </div>
      {toast && (
        <div className="toast" role="status">
          {toast}
          {showFailureLink && (
            <button className="ghost" onClick={() => { say(''); goto('queue') }}>
              查看详情 <ArrowRight size={15} />
            </button>
          )}
          <button className="ghost" aria-label="关闭提示" onClick={() => say('')}>
            <X size={16} />
          </button>
        </div>
      )}
      {prompt && up.info && (
        <div className="update-toast glass">
          <b>发现新版本 v{up.info.version}</b>
          <small>预计更新 {size(up.info.download_size)}</small>
          <div className="inline">
            <button
              onClick={() => {
                alertUpdate(false)
                patch({ later: Math.floor(Date.now() / 1000) + 86400 })
              }}
            >
              明天提醒
            </button>
            <button
              className="primary"
              onClick={() => {
                alertUpdate(false)
                goto('settings', 6)
              }}
            >
              查看更新
              <ArrowRight size={15} />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
