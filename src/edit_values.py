"""Bounds for numeric editor values before they enter an FFmpeg filter or image operation."""

from conversion import finite_number


def number(raw, title, minimum, maximum, default=None, *, integer=False):
    if raw is None or isinstance(raw, str) and not raw.strip():
        return default
    value = finite_number(raw)
    if value is None or not minimum <= value <= maximum or integer and not value.is_integer():
        raise ValueError(f"{title}应为 {minimum}–{maximum} 之间的{'整' if integer else ''}数。")
    return int(value) if integer else value


def crop_rect(raw, width, height):
    if not raw:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError("裁剪需要指定左上角坐标和宽、高。")
    x, y, w, h = (number(v, "裁剪参数", 0, 100000, 0, integer=True) for v in raw)
    if not any((x, y, w, h)):
        return None
    if not w or not h or x + w > width or y + h > height:
        raise ValueError(f"裁剪区域超出原始尺寸 {width}×{height}，请检查位置和宽高。")
    return x, y, w, h
