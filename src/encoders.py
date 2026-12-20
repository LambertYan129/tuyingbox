"""Probe the bundled encoder against the installed driver, then encode with a CPU fallback."""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import subprocess
import threading

from conversion import QUALITY, finite_number
from media import NO_WINDOW, require_tool

HARDWARE = ("nvenc", "qsv", "amf")
NAMES = {"cpu": "CPU", "nvenc": "NVIDIA NVENC", "qsv": "Intel Quick Sync", "amf": "AMD AMF"}
_probe_lock = threading.Lock()


def _args(options, encoder):
    crf, vp9, _ = QUALITY.get(options.get("quality"), QUALITY["标准"])
    rate = finite_number(options.get("videoBitrate"))
    if rate and not (1 <= rate <= 1000000 and rate.is_integer()):
        raise ValueError("视频码率应为 1–1000000 之间的整数（kbps）。")
    bitrate = ["-b:v", f"{int(rate)}k"] if rate else []
    pixels = ["-pix_fmt", "nv12" if encoder == "qsv" else "yuv420p"]
    if str(options.get("target")).lower() == "webm":
        return ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "3", "-lag-in-frames", "0",
                *(bitrate or ["-crf", str(vp9), "-b:v", "0"]), *pixels]
    if encoder == "cpu":
        tune = ["-tune", "zerolatency"] if options.get("mode") == "speed" else []
        return ["-c:v", "libx264", "-preset", "medium", *tune,
                *(bitrate or ["-crf", str(crf)]), *pixels]
    if encoder == "nvenc":
        quality = ["-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
    elif encoder == "qsv":
        quality = ["-global_quality", str(crf)]
    else:
        quality = ["-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf + 2), "-qp_b", str(crf + 3)]
    return ["-c:v", "h264_" + encoder, *(bitrate or quality), *pixels]


def _works(encoder):
    # An encoder being listed in "ffmpeg -encoders" does not imply usable hardware.
    command = [require_tool("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error",
               "-f", "lavfi", "-i", "color=size=320x240:rate=25", "-frames:v", "2",
               *_args({}, encoder), "-f", "null", "-"]
    try:
        return subprocess.run(command, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=7).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@lru_cache(maxsize=1)
def _available():
    with ThreadPoolExecutor(max_workers=len(HARDWARE)) as pool:
        return ("cpu", *[name for name, works in zip(HARDWARE, pool.map(_works, HARDWARE)) if works])


def detect():
    """Lazy, once per process. Call from an editing worker, never at startup."""
    with _probe_lock:
        return list(_available())


def _select(options):
    requested = options.get("encoder") or "auto"
    if requested == "cpu" or str(options.get("target")).lower() == "webm":
        return "cpu"
    if requested not in ("auto", *HARDWARE):
        raise ValueError("请选择可用的视频编码器。")
    available = detect()
    if requested == "auto":
        return next((key for key in HARDWARE if key in available), "cpu")
    return requested if requested in available else "cpu"


def video_args(options):
    """Video codec and pixel format only, without audio, mapping or filtering."""
    return _args(options, _select(options))


def encode(options, invoke, log, control=None):
    """invoke(args) must write to a fresh temporary file on each attempt."""
    encoder = _select(options)
    if control:
        control.check()
    requested = options.get("encoder")
    if requested in HARDWARE and encoder == "cpu":
        log(f"{NAMES[requested]} 不可用或与目标格式不兼容，已改用 CPU。")
    args = _args(options, encoder)
    log(f"视频编码 · {NAMES[encoder]} · {args[1]}")
    try:
        return invoke(args)
    except RuntimeError as exc:
        if control:
            control.check()
        if encoder == "cpu":
            raise
        log(f"{NAMES[encoder]} 编码失败，改用 CPU 重试。{exc}")
        return invoke(_args(options, "cpu"))
