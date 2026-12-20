import { useState } from 'react'
import {
  ArrowDownToLine,
  Cookie,
  Copy,
  FolderOpen,
  History,
  ListChecks,
  Pause,
  Play,
  RotateCcw,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { api, active, sites } from './bridge'
const labels: Record<string, string> = {
  running: '处理中',
  waiting: '等待中',
  done: '已完成',
  failed: '失败',
  paused: '已暂停',
  stopping: '正在停止',
  cancelled: '已取消',
}
const kinds: Record<string, string> = {
  videos: '下载视频',
  images: '下载图片',
  collage: '拼图',
  pdf: 'PDF 转 PNG',
  convert: '格式转换',
  edit: '媒体编辑',
}
type Failure = { summary: string; hint: string; details: string }

// Copy only the backend's allowlisted diagnosis. Keep raw logs, URLs and paths on screen.
function shareable({ summary, hint, details }: Failure) {
  return [summary, hint, details].filter(Boolean).join('\n')
    .replace(/(?:https?|socks[45]h?):\/\/[^\s]+/gi, '[链接已隐藏]')
    .replace(/(?:[a-z]:[\\/]|\\\\).*/gi, '[路径已隐藏]')
    .replace(/\b(?:cookie[s]?|authorization|token|sessionid|password|secret)\s*[=:].*/gi, '[凭据已隐藏]')
}

function FailureDetails({ error, detail, notify, openCookies }: {
  error: Failure
  detail: string
  notify: (text: string) => void
  openCookies: () => void
}) {
  async function copy() {
    const text = shareable(error)
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      try {
        if (!(await api('copyDetails', { text }))) throw new Error()
      } catch {
        return notify('无法写入剪贴板，请展开详情手动复制。')
      }
    }
    notify('已复制脱敏详情，未复制原始日志。')
  }
  return (
    <div className="task-error">
      <strong className="failed">{error.summary}</strong>
      {error.hint && <p>{error.hint}</p>}
      <div className="inline">
        <button className="ghost" onClick={copy}>
          <Copy size={14} />复制脱敏详情
        </button>
        {/cookies?|登录/i.test(error.summary + error.hint) && (
          <button className="ghost" onClick={openCookies}>
            <Cookie size={14} />Cookies 设置
          </button>
        )}
      </div>
      <details>
        <summary>错误详情</summary>
        <pre>{error.details}</pre>
        {detail && detail !== error.summary && detail !== error.details && (
          <>
            <small>本机错误信息 · 不随详情复制</small>
            <pre>{detail}</pre>
          </>
        )}
      </details>
    </div>
  )
}
export default function Queue({ history = false, tasks, notify, clear, openCookies }: any) {
  const [filter, setFilter] = useState('all'),
    [search, setSearch] = useState(''),
    [site, setSite] = useState(''),
    [date, setDate] = useState('')
  const list = tasks.filter(
    (t: any) =>
      (filter === 'all' || t.status === filter) &&
      (site === '' || site === t.site) &&
      (!date || t.created.startsWith(date)) &&
      [t.title, t.raw, t.detail, t.output, t.error?.summary, t.error?.details].join(' ').toLowerCase().includes(search.toLowerCase()),
  )
  function action(group: any[], name: string) {
    return api('action', { ids: group.map((t) => t.id), action: name }).catch((e) => notify(e.message))
  }
  const downloads = tasks.filter((t: any) => ['videos', 'images'].includes(t.kind))
  const pausable = downloads.filter((t: any) => ['waiting', 'running'].includes(t.status))
  const paused = downloads.filter((t: any) => t.status === 'paused')
  const failed = tasks.filter((t: any) => ['failed', 'cancelled'].includes(t.status))
  return (
    <section className="glass card queue">
      <div className="toolbar">
        <label className="search">
          <Search size={16} />
          <input
            aria-label="搜索任务"
            placeholder="搜索名称或链接"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        {history ? (
          <>
            <select aria-label="筛选网站" value={site} onChange={(e) => setSite(e.target.value)}>
              <option value="">全部网站</option>
              {Object.entries(sites).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <input type="date" aria-label="筛选日期" value={date} onChange={(e) => setDate(e.target.value)} />
          </>
        ) : (
          <>
            <select value={filter} aria-label="任务状态" onChange={(e) => setFilter(e.target.value)}>
              <option value="all">全部任务 · {tasks.length}</option>
              {Object.entries(labels).map(([k, v]) => (
                <option key={k} value={k}>
                  {v} · {tasks.filter((t: any) => t.status === k).length}
                </option>
              ))}
            </select>
            <button
              disabled={!pausable.length && !paused.length}
              onClick={() => (pausable.length ? action(pausable, 'pause') : action(paused, 'resume'))}
            >
              {pausable.length || !paused.length ? '暂停下载' : '继续下载'}
            </button>
            <button disabled={!failed.length} onClick={() => action(failed, 'retry')}>
              全部重试
            </button>
            {tasks.some(active) && (
              <button
                onClick={() =>
                  confirm('取消全部未完成任务？已保存的文件会保留。') && action(tasks.filter(active), 'cancel')
                }
              >
                全部取消
              </button>
            )}
          </>
        )}
        <button
          className="icon"
          title={history ? '清空下载历史' : '清理已结束任务'}
          disabled={!tasks.length}
          onClick={() =>
            history
              ? confirm('清空全部下载历史？已下载的文件会保留。') && clear()
              : action(
                  tasks.filter((t: any) => !active(t)),
                  'remove',
                )
          }
        >
          <Trash2 />
        </button>
      </div>
      {!list.length && (
        <div className="empty">
          {history ? <History /> : <ListChecks />}
          <b>{tasks.length ? '没有匹配结果' : history ? '暂无下载记录' : '当前没有任务'}</b>
          <span>
            {tasks.length
              ? '试试其他搜索词或筛选条件'
              : history
                ? '下载成功的项目会显示在这里。'
                : '开始下载或转换后，可在这里查看进度。'}
          </span>
        </div>
      )}
      {list.map((t: any) => (
        <article className="task" data-status={t.status} key={t.id}>
          <div>
            <div className="tags">
              {kinds[t.kind]} · {t.created}　
              <strong className={t.status}>
                {labels[t.status]} {active(t) && t.progress > 0 ? t.progress + '%' : ''}
              </strong>
            </div>
            <b title={t.raw || t.title}>{t.title}</b>
            {history && <div className="details">{t.raw}</div>}
            {active(t) && <progress max={100} value={t.progress || undefined} />}
            {t.status === 'failed' && t.error?.summary ? (
              <FailureDetails error={t.error} detail={t.detail} notify={notify} openCookies={openCookies} />
            ) : (
              <div className="details">{history ? t.output : t.detail}</div>
            )}
          </div>
          <div className="inline">
            {history ? (
              <button
                title="再次下载"
                className="icon"
                onClick={() =>
                  api('submit', t.payload)
                    .then(() => notify('已重新加入任务中心'))
                    .catch((e) => notify(e.message))
                }
              >
                <ArrowDownToLine />
              </button>
            ) : (
              <>
                {['videos', 'images'].includes(t.kind) && ['running', 'paused', 'waiting'].includes(t.status) && (
                  <button
                    className="icon"
                    title={t.status === 'paused' ? '继续' : '暂停'}
                    onClick={() => action([t], t.status === 'paused' ? 'resume' : 'pause')}
                  >
                    {t.status === 'paused' ? <Play /> : <Pause />}
                  </button>
                )}
                {['failed', 'cancelled'].includes(t.status) && (
                  <button title="重试" className="icon" onClick={() => action([t], 'retry')}>
                    <RotateCcw />
                  </button>
                )}
                {active(t) && (
                  <button
                    title="取消任务"
                    className="icon"
                    disabled={t.status === 'stopping'}
                    onClick={() => action([t], 'cancel')}
                  >
                    <X />
                  </button>
                )}
              </>
            )}
            {t.status === 'done' && (
              <button
                title="打开所在目录"
                className="icon"
                onClick={() => api('open', { path: t.output }).catch((e) => notify(e.message))}
              >
                <FolderOpen />
              </button>
            )}
          </div>
        </article>
      ))}
    </section>
  )
}
