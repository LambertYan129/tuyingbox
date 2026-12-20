"""Local log filtering and shareable, allow-listed task diagnostics."""
from __future__ import annotations

import re

from media import SITES


# Require HTTP context. Story IDs, file sizes and dates can all contain '403'.
_HTTP = re.compile(
    r"""(?ix)
    (?:(?<![a-z0-9])http(?:/\d(?:\.\d)?)?(?:\s*(?:status)?error|\s*status(?:\s*code)?|\s*状态码?)?
      |\bstatus(?:[_ ]?code)?|状态码)
    [\s:：='"-]*([45][0-9]{2})(?![0-9])
    |
    (?<![\w/])([45][0-9]{2})\s+
    (?:(?:client|server)\s+error|bad\s+(?:request|gateway)|unauthorized|forbidden|not\s+found|
       too\s+many\s+requests|internal\s+server\s+error|service\s+unavailable|
       gateway\s+timeout|gone)\b
    """
)


def http_status(line: str) -> int | None:
    """Return the last HTTP error code in a message or multiline tool log."""
    last = None
    for match in _HTTP.finditer(re.sub(r"(?i)https?://\S+", "", line)):
        last = int(match[1] or match[2])
    return last


def clean(line):
    """Keep local logs readable, without request credentials or share links."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(line).strip())
    text = re.sub(r"(?i)\b(?:https?|socks5h?)://\S+", "[链接]", text)
    text = re.sub(r"(?i)[A-Z]:[\\/]Users[\\/][^\\/\r\n]+", "%USERPROFILE%", text)
    text = re.sub(
        r"""(?i)\b(?:cookie[s]?|authorization|sessionid|auth_token|access_token|password|token|"""
        r"""signature|proxy-authorization|x-csrftoken)['"]?\s*[:=]\s*[^\r\n]*""",
        "[已隐藏凭据]",
        text,
    )
    text = re.sub(r"(?im)^#?[^ \r\n\t]+\t(?:TRUE|FALSE)\t.*$", "[已隐藏 Cookies]", text)
    return text[:1200]


_KINDS = {"images": "下载图片", "videos": "下载视频", "convert": "格式转换", "edit": "媒体编辑", "collage": "拼图", "pdf": "PDF 转 PNG"}
_LOGIN = "在「设置 → Cookies → 登录并导入」中更新该网站的登录状态，或重新选择 Netscape 文件。"
_NETWORK = "检查网络和代理设置，确认能打开原链接，再重试。"
_REQUEST = {
    400: ("站点未接受请求", "重新复制完整的作品链接，并检查下载组件是否有更新。"),
    401: ("站点要求重新登录", _LOGIN),
    403: ("站点拒绝访问", "先用同一账号确认能打开该内容。" + _LOGIN),
    404: ("没有找到该内容", "检查链接和访问权限，确认作品仍然可见。"),
    408: ("站点等待请求超时", _NETWORK),
    410: ("该内容已不可用", "在网站确认作品是否仍在有效期内。"),
    429: ("请求过于频繁", "暂停连续重试，降低下载并发数后稍晚再试。"),
}
_RULES = [
    (r"no space left|not enough space|磁盘空间不足|存储空间不足|winerror 112|errno 28",
     "剩余磁盘空间不足", "清理磁盘或将输出目录改到其他磁盘。"),
    (r"permission denied|access is denied|无法写入目标位置|winerror (?:5|32)\b|^拒绝访问",
     "文件读写被拒绝", "关闭可能占用文件的程序，确认目标目录可写。"),
    (r"代理连接失败|无法连接到代理|proxyerror|proxy connection|err_proxy|connect to proxy",
     "无法连接到代理", "确认代理已启动，检查代理地址和端口。"),
    (r"读取媒体信息超时|ffmpeg 连续 .+ 秒没有推进",
     "媒体处理超时", "检查源文件能否正常播放，再尝试从本地磁盘处理。"),
    (r"超时|timed? ?out|connection (?:reset|refused)|getaddrinfo failed|name resolution|net::err_",
     "网络连接失败或超时", _NETWORK),
    (r"格式错误.*netscape|cookies 文件不存在|cookies 无法读取|cookies.*(?:失效|已过期)|cookies are no longer valid|fresh cookies|重新登录并导入",
     "登录状态文件不可用", _LOGIN),
    (r"sign in|login required|log in|需要登录|请先登录|请重新登录|要求登录|authenticated cookies",
     "站点需要有效的登录状态", _LOGIN),
    (r"请求频率|too many requests|请求过于频繁", *_REQUEST[429]),
    (r"未匹配到指定编号|没有找到指定的动态",
     "网页中未找到这条动态", "请用同一账号确认原链接仍可访问，检查是否已过期或仅对部分人可见。"),
    (r"图片.*(?:非视频|没有视频|不是视频)|(?:仅含|仅有|只有|是)图片",
     "这条动态是图片", "把同一链接粘贴到「下载图片 → Instagram」保存图片。"),
    (r"stories 媒体下载.*(?:空文件|未收到|不完整|损坏|缺少视频轨道|没有提供)",
     "未能取得有效的动态文件", "请确认原链接仍能播放或查看，重新复制链接后再试。"),
    (r"stories 视频没有音轨", "这条动态没有音轨", "选择下载原视频，或换一条带声音的动态提取音频。"),
    (r"已过期|已下架|video unavailable|private video|无权查看",
     "内容已不可用或当前账号无权查看", "请在网站确认该内容仍然可见，并使用有访问权限的账号。"),
    (r"requested format is not available|没有可用的媒体格式|no video formats",
     "没有可下载的匹配格式", "选择自动格式和默认编码后重试，并检查下载组件更新。"),
    (r"unsupported url|请输入有效的|无法识别.*链接", "未识别到有效链接", "请从作品页面重新复制完整链接。"),
    (r"找不到 .*\.exe|无法启动浏览器", "所需的组件无法启动", "请检查程序是否完整解压，并检查组件更新。"),
    (r"播放器启动或加载失败", "网页播放器无法载入", "检查 Chromium 组件和网络连接，再重试。"),
    (r"vobsub|缺少配套", "图形字幕文件不完整", "请将同名 IDX 和 SUB 放在同一目录，选择其中的 IDX。"),
    (r"找不到.*字幕|ass 文件|字幕编码|字幕文件.*格式", "字幕文件不可用", "请检查字幕路径、格式和内容。文字字幕可另存为 UTF-8 后重试。"),
    (r"字体目录", "字体目录不可用", "请重新选择目录，或清除外部字体设置。"),
    (r"裁剪区域|裁剪范围|裁剪尺寸", "裁剪区域超出画面", "检查每个文件的实际宽高和裁剪起点。"),
    (r"截取时间|超出文件时长", "截取时间无效", "请确认起止时间都在文件时长内，且结束时间晚于开始时间。"),
    (r"找不到选中的音轨|未找到选择的音轨|没有对应的音轨", "音轨编号不匹配", "请逐个核对源文件，选择有效音轨或保留全部音轨。"),
    (r"无法打开 pdf", "无法打开 PDF", "请确认文件可正常打开且无需密码。"),
    (r"没有音频轨道|未找到第 .* 条音轨", "没有找到指定音轨", "确认源文件包含音频，重新选择音轨。"),
    (r"invalid data found|源文件不存在|无法读取媒体信息|no such file|cannot identify image",
     "无法读取源文件", "请确认文件存在、格式受支持，且已完整下载。"),
]

_STAGES = [
    ("stories 媒体下载", "下载动态媒体"),
    ("stories 网页", "读取动态网页播放器"),
    ("stories 接口", "请求动态接口"),
    ("单条限时动态", "识别单条动态"),
    ("识别结果为", "确认动态类型"),
    ("stories 视频", "处理动态视频"),
    ("[merger]", "合并音视频"),
    ("[download]", "下载媒体"),
    ("downloading webpage", "请求作品页面"),
    ("字幕 · ", "处理字幕"),
    ("视频编码 · ", "编码视频"),
    ("合并视频 · ", "合并视频"),
    ("保持音高变速", "变速编码"),
    ("开始压制 ass", "压制字幕"),
    ("开始变速编码", "变速编码"),
    ("dpi 渲染", "渲染 PDF"),
]


def failure(task, exc, recent):
    """Build copyable fields from known labels and codes only, never raw log text."""
    kind = _KINDS.get(task.get("kind"), "处理")
    site = SITES.get(task.get("site"), ("",))[0]
    story = site == "Instagram" and "/stories/" in str(task.get("raw", "")).lower()
    title = site + (" 限时动态" if story else "")
    result = None
    stage = ""
    codes = []
    retries = ""
    exit_code = ""
    for entry in [*recent, exc]:
        line = clean(entry).lower()
        for marker, name in _STAGES:
            if marker in line:
                stage = name
                break
        retry = re.search(r"重试[（(](\d{1,2}/\d{1,2})[）)]", line)
        if retry:
            retries = retry[1]
        code = re.search(r"退出代码\s*(-?\d{1,10})\b", line)
        if code:
            exit_code = code[1]
        status = http_status(line)
        if status:
            if not codes or codes[-1] != status:
                codes.append(status)
            result = _REQUEST.get(status)
            if not result:
                if status >= 500:
                    result = ("站点服务返回错误", "稍后重试。若网页可以正常查看，请检查下载组件是否有更新。")
                else:
                    result = ("站点未接受请求", "请在网页中核实原链接和账号访问权限。")
            result = (f"{result[0]}（HTTP {status}）", result[1])
            continue
        # Generic wrappers often suggest logging in even after a server error.
        if "若日志提示" in line or (codes and "站点限制了请求频率" in line):
            continue
        for pattern, summary, hint in _RULES:
            if re.search(pattern, line):
                result = (summary, hint)
                break

    if not result:
        if story:
            result = ("未能读取指定的动态", "请确认原动态仍可访问，复制包含单条动态编号的完整链接。" + _LOGIN)
        elif site:
            result = ("下载失败", "确认网页中可正常访问该内容，检查网络和下载组件后重试。")
        else:
            result = (kind + "失败", "检查源文件、任务选项及输出目录的写入权限。")
    summary, hint = result
    facts = [kind + (" · " + title if title else "")]
    if stage:
        facts.append("处理阶段　" + stage)
    if codes:
        facts.append("站点响应　" + " → ".join(f"HTTP {n}" for n in codes[-4:]))
    if retries:
        facts.append("自动重试　" + retries)
    if exit_code:
        facts.append("工具退出代码　" + exit_code)
    if isinstance(exc, OSError) and type(exc.errno) is int:
        facts.append(f"系统错误号　{exc.errno}")
    return dict(summary=summary, hint=hint, details="\n".join(facts))
