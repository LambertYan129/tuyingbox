"""Still images and animated files share the same per-frame transform pipeline."""

import os
from functools import lru_cache
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageSequence

from conversion import gif_frame
from edit_values import crop_rect, number


@lru_cache(maxsize=24)
def _font(size):
    directory = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("msyh.ttc", "simhei.ttf", "simsun.ttc", "arial.ttf"):
        try:
            return ImageFont.truetype(str(directory / name), size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _mark(image, text, position):
    if len(text) > 200:
        raise ValueError("水印请控制在 200 字以内。")
    w, h = image.size
    margin = max(0, round(min(w, h) * 0.028))
    size = min(512, max(12, round(min(w, h) * 0.045)))
    draw = ImageDraw.Draw(image)
    while True:
        font, stroke = _font(size), max(1, round(size / 24))
        left, top, right, bottom = draw.multiline_textbbox(
            (0, 0), text, font=font, stroke_width=stroke, align="center"
        )
        tw, th = ceil(right - left), ceil(bottom - top)
        scale = min((w - margin * 2) / max(tw, 1), (h - margin * 2) / max(th, 1))
        if scale >= 1:
            break
        size = min(size - 1, int(size * scale))
        if size <= 1:
            raise ValueError("水印过长或目标图片太小，无法放入完整水印。")
    x = margin if position in ("tl", "bl") else w - tw - margin
    y = margin if position in ("tl", "tr") else h - th - margin
    if position == "center":
        x, y = (w - tw) // 2, (h - th) // 2
    with Image.new("RGBA", (tw, th)) as overlay:
        ImageDraw.Draw(overlay).multiline_text(
            (-left, -top), text, font=font, fill=(255, 255, 255, 215),
            stroke_width=stroke, stroke_fill=(0, 0, 0, 150), align="center",
        )
        image.alpha_composite(overlay, (x, y))


def _transform(frame, options):
    with ImageOps.exif_transpose(frame) as oriented:
        rect = crop_rect(options.get("crop"), *oriented.size)
        if rect:
            x, y, width, height = rect
            with oriented.crop((x, y, x + width, y + height)) as cropped:
                result = cropped.convert("RGBA")
        else:
            result = oriented.convert("RGBA")
    try:
        result.info.clear()  # No implicit metadata carry-over from Pillow's source frame.
        angle = number(options.get("rotation"), "旋转角度", 0, 270, 0, integer=True)
        if angle:
            rotate = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                      270: Image.Transpose.ROTATE_90}
            if angle not in rotate:
                raise ValueError("旋转角度请选择 0、90、180 或 270 度。")
            with result:
                result = result.transpose(rotate[angle])
        width = number(options.get("width") or None, "图片宽度", 1, 32768, integer=True)
        height = number(options.get("height") or None, "图片高度", 1, 32768, integer=True)
        if width or height:
            width = width or max(1, round(result.width * height / result.height))
            height = height or max(1, round(result.height * width / result.width))
        else:
            ratio = number(options.get("scale"), "缩放百分比", 1, 1000, 100) / 100
            width, height = (max(1, round(n * ratio)) for n in result.size)
        if width * height > 100_000_000 or max(width, height) > 32768:
            raise ValueError("图片尺寸过大，最长边最多 32768 像素，总像素不能超过 1 亿。")
        if (width, height) != result.size:
            with result:
                result = result.resize((width, height), Image.Resampling.LANCZOS)
        text = (options.get("watermark") or "").strip()
        if text:
            _mark(result, text, options.get("watermarkPosition") or "br")
        return result
    except Exception:
        result.close()
        raise


def _save(target, frames, quality, parameters):
    first = frames[0]
    if target.suffix in (".jpg", ".pdf"):
        with Image.new("RGB", first.size, "white") as rgb, first.getchannel("A") as alpha:
            rgb.paste(first, mask=alpha)
            rgb.save(target, quality=quality, **parameters)
    elif target.suffix == ".ico":
        with ImageOps.contain(first, (256, 256), Image.Resampling.LANCZOS) as fitted:
            with Image.new("RGBA", (256, 256)) as canvas:
                canvas.alpha_composite(fitted, ((256 - fitted.width) // 2, (256 - fitted.height) // 2))
                canvas.save(target)
    else:
        if target.suffix in (".webp", ".avif"):
            parameters["quality"] = quality
        if target.suffix == ".png":
            parameters["compress_level"] = round((100 - quality) * 9 / 99)
        first.save(target, **parameters)


def convert(source, target, options, progress, log, control):
    quality = number(options.get("imageQuality"), "图片质量", 1, 100, 92, integer=True)
    animated = target.suffix in (".png", ".webp", ".avif", ".gif")
    frames, durations, parameters = [], [], {}
    try:
        with Image.open(source) as image:
            if not options.get("stripExif", True) and image.info.get("exif"):
                if target.suffix in (".jpg", ".png", ".webp", ".avif"):
                    exif = Image.Exif()
                    exif.load(image.info["exif"])
                    exif.pop(274, None)  # Pixel orientation is applied below.
                    parameters["exif"] = exif.tobytes()
                else:
                    log("目标格式不保留 EXIF。")
            if target.suffix in (".jpg", ".png", ".webp", ".avif") and image.info.get("icc_profile"):
                parameters["icc_profile"] = image.info["icc_profile"]
            count = getattr(image, "n_frames", 1)
            if not animated and count > 1:
                log("目标格式仅保存首帧。")
            start = int(animated and bool(image.info.get("default_image")))
            loop = image.info.get("loop", 1)
            for index, frame in enumerate(ImageSequence.Iterator(image)):
                control.check()
                if index < start:
                    continue
                converted = _transform(frame, options)
                if target.suffix == ".gif":
                    with converted:
                        converted = gif_frame(converted, options["target"] != "GIF")
                frames.append(converted)
                durations.append(max(1, int(frame.info.get("duration", 100))))
                progress((index + 1) * 90 / count)
                if not animated:
                    break
        if len(frames) > 1:
            parameters.update(save_all=True, append_images=frames[1:], duration=durations, loop=loop)
            if target.suffix == ".gif":
                parameters.update(disposal=2, optimize=False)
        if not frames:
            raise ValueError("图片没有可导出的画面。")
        control.check()
        _save(target, frames, quality, parameters)
    finally:
        for frame in frames:
            frame.close()
