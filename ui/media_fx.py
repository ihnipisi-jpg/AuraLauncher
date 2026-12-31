from __future__ import annotations

from collections import OrderedDict
import math
from pathlib import Path
import re
from typing import Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap

from launcher_styles import (
    CustomizationConfig,
    apply_color_grading_rgb,
    get_active_customization,
    get_font_weight_int,
    scale_font_pt,
)

_RGBA_COLOR_RE = re.compile(
    r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9]*\.?[0-9]+)\s*)?\)",
    re.IGNORECASE,
)


def parse_qcolor(value: object, fallback: str = "#ffffff") -> QColor:
    """Safely parse hex, rgb(), or rgba() CSS strings (or QColor) into a valid QColor.

    Prevents PyQt6's QColor("rgba(...)") from silently returning invalid solid black (0,0,0,255).
    """
    if isinstance(value, QColor):
        return QColor(value) if value.isValid() else QColor(fallback)
    s = str(value or "").strip()
    if not s:
        return QColor(fallback)
    m = _RGBA_COLOR_RE.fullmatch(s)
    if m:
        r = max(0, min(255, int(m.group(1))))
        g = max(0, min(255, int(m.group(2))))
        b = max(0, min(255, int(m.group(3))))
        a_str = m.group(4)
        if a_str is None:
            a = 255
        else:
            raw_a = float(a_str)
            a = int(round(raw_a * 255.0)) if raw_a <= 1.0 else int(round(raw_a))
            a = max(0, min(255, a))
        return QColor(r, g, b, a)
    c = QColor(s)
    return c if c.isValid() else QColor(fallback)

_MEDIA_CACHE: "OrderedDict[tuple, QPixmap]" = OrderedDict()
_MEDIA_CACHE_MAX = 256

_WALLPAPER_CACHE: "OrderedDict[tuple, QPixmap]" = OrderedDict()
_WALLPAPER_CACHE_MAX = 4


def _css_weight_to_qt(weight: int) -> QFont.Weight:
    if weight <= 300:
        return QFont.Weight.Light
    if weight <= 400:
        return QFont.Weight.Normal
    if weight <= 500:
        return QFont.Weight.Medium
    if weight <= 600:
        return QFont.Weight.DemiBold
    if weight <= 700:
        return QFont.Weight.Bold
    return QFont.Weight.ExtraBold


def make_ui_font(
    base_pt: float,
    *,
    weight: Optional[QFont.Weight] = None,
    bold: bool = False,
    demibold: bool = False,
    mono: bool = False,
    custom: Optional[CustomizationConfig] = None,
) -> QFont:
    """Create a crisp antialiased QFont honoring the active customization font family, scale, weight and tracking."""
    cfg = custom if custom is not None else get_active_customization()
    family = "Cascadia Mono" if mono else (cfg.font_family or "Segoe UI")
    pt = max(7.5, scale_font_pt(base_pt, cfg))
    f = QFont(family)
    if mono and not f.exactMatch():
        f.setFamily("Consolas")
    f.setPointSizeF(pt)
    if weight is not None:
        base_role = "bold" if weight >= QFont.Weight.Bold else ("demibold" if weight >= QFont.Weight.DemiBold else ("medium" if weight >= QFont.Weight.Medium else "normal"))
        f.setWeight(_css_weight_to_qt(get_font_weight_int(cfg, base_role)))
    elif bold:
        f.setWeight(_css_weight_to_qt(get_font_weight_int(cfg, "bold")))
    elif demibold:
        f.setWeight(_css_weight_to_qt(get_font_weight_int(cfg, "demibold")))
    else:
        f.setWeight(_css_weight_to_qt(get_font_weight_int(cfg, "normal")))
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.PreferQuality)
    f.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    if cfg.letter_spacing != 0:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, cfg.letter_spacing / 10.0)
    return f


def build_icon_clip_path(rect: QRectF, shape: str, corner_radius_pct: int = 20) -> QPainterPath:
    """Build a crisp vector clip path for app icons in any of the 6 supported shapes."""
    path = QPainterPath()
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    cx, cy = rect.center().x(), rect.center().y()
    s = (shape or "rounded").strip().lower()

    if s == "circle":
        path.addEllipse(rect)
        return path
    if s == "square":
        path.addRect(rect)
        return path
    if s == "squircle":
        # Smooth iOS-style superellipse via 4 cubic Beziers
        k = 0.085
        path.moveTo(cx, y)
        path.cubicTo(x + w * (1.0 - k), y, x + w, y + h * k, x + w, cy)
        path.cubicTo(x + w, y + h * (1.0 - k), x + w * (1.0 - k), y + h, cx, y + h)
        path.cubicTo(x + w * k, y + h, x, y + h * (1.0 - k), x, cy)
        path.cubicTo(x, y + h * k, x + w * k, y, cx, y)
        path.closeSubpath()
        return path
    if s == "hexagon":
        rx = w * 0.49
        ry = h * 0.50
        pts = [
            QPointF(cx + rx * math.cos(math.radians(60 * i - 30)), cy + ry * math.sin(math.radians(60 * i - 30)))
            for i in range(6)
        ]
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        path.closeSubpath()
        return path
    if s == "diamond":
        pts = [
            QPointF(cx, y + h * 0.02),
            QPointF(x + w * 0.98, cy),
            QPointF(cx, y + h * 0.98),
            QPointF(x + w * 0.02, cy),
        ]
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        path.closeSubpath()
        return path

    # Default: rounded
    r_pct = max(0, min(50, int(corner_radius_pct)))
    rad = min(w, h) * (r_pct / 100.0)
    path.addRoundedRect(rect, rad, rad)
    return path


def _qpixmap_to_pil_rgba(pm: QPixmap):
    from PIL import Image

    qimg = pm.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = qimg.width(), qimg.height()
    ptr = qimg.bits()
    ptr.setsize(h * qimg.bytesPerLine())
    raw = bytes(ptr)
    if qimg.bytesPerLine() != w * 4:
        # Strip row padding
        rows = [raw[row * qimg.bytesPerLine() : row * qimg.bytesPerLine() + w * 4] for row in range(h)]
        raw = b"".join(rows)
    return Image.frombytes("RGBA", (w, h), raw)


def _pil_rgba_to_qpixmap(img) -> QPixmap:
    w, h = img.size
    data = img.tobytes("raw", "RGBA")
    qimg = QImage(data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
    return QPixmap.fromImage(qimg)


def _hex_to_rgb_t(hex_str: str) -> Tuple[int, int, int]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return (129, 140, 248)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (129, 140, 248)


def _apply_lut_grading_to_pil(img, cfg: CustomizationConfig):
    """Apply fast channel-wise LUT / enhancement color grading to a PIL RGB image."""
    from PIL import ImageEnhance

    out = img
    if cfg.grade_saturation != 0:
        out = ImageEnhance.Color(out).enhance(max(0.0, 1.0 + cfg.grade_saturation / 100.0))
    if cfg.grade_contrast != 0:
        c = cfg.grade_contrast / 50.0
        out = ImageEnhance.Contrast(out).enhance(max(0.2, 1.0 + c if c >= 0 else 1.0 + c * 0.8))
    if cfg.grade_brightness != 0:
        out = ImageEnhance.Brightness(out).enhance(max(0.2, 1.0 + cfg.grade_brightness / 100.0))

    if cfg.grade_temperature != 0 or cfg.grade_tint != 0 or cfg.grade_gamma != 100 or cfg.grade_hue != 0:
        # Build per-channel LUTs for speed (O(W*H) C-level lookup)
        temp_cfg = CustomizationConfig(
            grade_temperature=cfg.grade_temperature,
            grade_tint=cfg.grade_tint,
            grade_gamma=cfg.grade_gamma,
        )
        lut_r = [apply_color_grading_rgb((i, 0, 0), temp_cfg)[0] for i in range(256)]
        lut_g = [apply_color_grading_rgb((0, i, 0), temp_cfg)[1] for i in range(256)]
        lut_b = [apply_color_grading_rgb((0, 0, i), temp_cfg)[2] for i in range(256)]
        out = out.point(lut_r + lut_g + lut_b)

        if cfg.grade_hue != 0:
            hsv = out.convert("HSV")
            h_ch, s_ch, v_ch = hsv.split()
            shift = int(round((cfg.grade_hue % 360) * 255.0 / 360.0))
            h_ch = h_ch.point(lambda p: (p + shift) % 256)
            out = hsv.__class__.merge("HSV", (h_ch, s_ch, v_ch)).convert("RGB")
    return out


def _process_media_pixmap(
    pm: QPixmap,
    source_key: str,
    custom: CustomizationConfig,
    accent_hex: str,
    apply_icon_effect: bool,
) -> QPixmap:
    if pm is None or pm.isNull():
        return pm
    eff = custom.icon_effect if apply_icon_effect else "original"
    do_grade = bool(custom.grade_apply_to_media and not custom.is_grading_neutral())
    if eff == "original" and not do_grade:
        return pm

    key = (source_key, int(pm.cacheKey()), eff, accent_hex if eff == "accent_duotone" else "", custom.grade_signature() if do_grade else None)
    cached = _MEDIA_CACHE.get(key)
    if cached is not None:
        _MEDIA_CACHE.move_to_end(key)
        return cached

    try:
        from PIL import ImageEnhance, ImageOps

        rgba = _qpixmap_to_pil_rgba(pm)
        alpha = rgba.getchannel("A")
        rgb = rgba.convert("RGB")

        if eff == "vibrant":
            rgb = ImageEnhance.Color(rgb).enhance(1.42)
            rgb = ImageEnhance.Contrast(rgb).enhance(1.14)
        elif eff == "soft":
            rgb = ImageEnhance.Color(rgb).enhance(0.72)
            rgb = ImageEnhance.Contrast(rgb).enhance(0.88)
            rgb = ImageEnhance.Brightness(rgb).enhance(1.06)
        elif eff == "mono_gray":
            rgb = ImageOps.grayscale(rgb).convert("RGB")
            rgb = ImageEnhance.Contrast(rgb).enhance(1.08)
        elif eff == "accent_duotone":
            gray = ImageOps.grayscale(rgb)
            ar, ag, ab = _hex_to_rgb_t(accent_hex)
            dark = (max(0, ar // 6), max(0, ag // 6), max(0, ab // 6))
            light = (min(255, int(ar * 0.72 + 72)), min(255, int(ag * 0.72 + 72)), min(255, int(ab * 0.72 + 72)))
            rgb = ImageOps.colorize(gray, black=dark, white=light).convert("RGB")

        if do_grade:
            rgb = _apply_lut_grading_to_pil(rgb, custom)

        out_rgba = rgb.convert("RGBA")
        out_rgba.putalpha(alpha)
        out_pm = _pil_rgba_to_qpixmap(out_rgba)
        if not out_pm.isNull():
            _MEDIA_CACHE[key] = out_pm
            while len(_MEDIA_CACHE) > _MEDIA_CACHE_MAX:
                _MEDIA_CACHE.popitem(last=False)
            return out_pm
    except Exception:
        pass
    return pm


def process_icon_pixmap(
    pm: QPixmap,
    source_key: str,
    custom: CustomizationConfig,
    accent_hex: str,
) -> QPixmap:
    return _process_media_pixmap(pm, f"icon:{source_key}", custom, accent_hex, apply_icon_effect=True)


def process_cover_pixmap(
    pm: QPixmap,
    source_key: str,
    custom: CustomizationConfig,
    accent_hex: str,
) -> QPixmap:
    return _process_media_pixmap(pm, f"cover:{source_key}", custom, accent_hex, apply_icon_effect=custom.icon_effect in ("mono_gray", "accent_duotone"))


def get_wallpaper_pixmap(
    path: str,
    width: int,
    height: int,
    custom: CustomizationConfig,
) -> Optional[QPixmap]:
    """Load, fit, blur, and optionally color-grade a custom wallpaper image (bounded LRU cache)."""
    p_str = (path or "").strip()
    if not p_str:
        return None
    p = Path(p_str)
    if not p.exists() or not p.is_file():
        return None

    w = max(64, int(width))
    h = max(64, int(height))
    fit = custom.bg_image_fit or "cover"
    blur_r = max(0, min(30, int(custom.bg_image_blur)))
    do_grade = bool(custom.grade_apply_to_media and not custom.is_grading_neutral())
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None

    key = (str(p), mtime, w, h, fit, blur_r, custom.grade_signature() if do_grade else None)
    cached = _WALLPAPER_CACHE.get(key)
    if cached is not None:
        _WALLPAPER_CACHE.move_to_end(key)
        return cached

    try:
        from PIL import Image, ImageFilter, ImageOps

        with Image.open(p) as raw:
            img = raw.convert("RGB")
            if fit == "cover":
                img = ImageOps.fit(img, (w, h), method=Image.Resampling.BICUBIC)
            elif fit == "contain":
                img.thumbnail((w, h), Image.Resampling.BICUBIC)
                canvas = Image.new("RGB", (w, h), (10, 12, 18))
                canvas.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
                img = canvas
            elif fit == "tile":
                tw, th = img.size
                if tw > 0 and th > 0:
                    canvas = Image.new("RGB", (w, h), (10, 12, 18))
                    for ty in range(0, h, th):
                        for tx in range(0, w, tw):
                            canvas.paste(img, (tx, ty))
                    img = canvas

            if blur_r > 0:
                img = img.filter(ImageFilter.GaussianBlur(radius=blur_r))
            if do_grade:
                img = _apply_lut_grading_to_pil(img, custom)

            out_rgba = img.convert("RGBA")
            pm = _pil_rgba_to_qpixmap(out_rgba)
            if not pm.isNull():
                _WALLPAPER_CACHE[key] = pm
                while len(_WALLPAPER_CACHE) > _WALLPAPER_CACHE_MAX:
                    _WALLPAPER_CACHE.popitem(last=False)
                return pm
    except Exception:
        pass
    return None


def paint_background_pattern(
    p: QPainter,
    rect: QRectF,
    pattern: str,
    color: QColor,
    opacity_pct: int,
    spacing: int,
) -> None:
    """Render subtle geometric background patterns clipped to rect."""
    pat = (pattern or "none").strip().lower()
    if pat in ("none", "auto") or opacity_pct <= 0:
        return

    step = max(10, min(40, int(spacing)))
    alpha = max(4, min(255, int(round(255.0 * (opacity_pct / 100.0) * 0.55))))
    c = QColor(color)
    c.setAlpha(alpha)

    p.save()
    p.setClipRect(rect, Qt.ClipOperation.IntersectClip)

    x0 = rect.left()
    y0 = rect.top()
    x1 = rect.right()
    y1 = rect.bottom()

    if pat == "dots":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        r = 1.05 if step >= 16 else 0.85
        y = y0 + step * 0.6
        while y < y1:
            x = x0 + step * 0.6
            while x < x1:
                p.drawEllipse(QPointF(x, y), r, r)
                x += step
            y += step
    elif pat == "grid":
        p.setPen(QPen(c, 1.0))
        x = x0 + step
        while x < x1:
            p.drawLine(QPointF(x, y0), QPointF(x, y1))
            x += step
        y = y0 + step
        while y < y1:
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            y += step
    elif pat == "diagonal":
        p.setPen(QPen(c, 1.0))
        h = rect.height()
        x = x0 - h
        while x < x1 + step:
            p.drawLine(QPointF(x, y1), QPointF(x + h, y0))
            x += step
    elif pat == "scanlines":
        line_step = max(3, step // 4)
        p.setPen(QPen(c, 1.0))
        y = y0
        while y < y1:
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            y += line_step
    elif pat == "hex":
        p.setPen(QPen(c, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        rad = step * 0.55
        dx = rad * 1.5
        dy = rad * math.sqrt(3.0)
        row = 0
        y = y0
        while y < y1 + dy:
            x_off = (rad * 0.75) if (row % 2 == 1) else 0.0
            x = x0 - rad + x_off
            while x < x1 + rad * 2:
                poly = QPainterPath()
                for i in range(6):
                    ang = math.radians(60 * i)
                    px = x + rad * math.cos(ang)
                    py = y + rad * math.sin(ang)
                    if i == 0:
                        poly.moveTo(px, py)
                    else:
                        poly.lineTo(px, py)
                poly.closeSubpath()
                p.drawPath(poly)
                x += dx * 2.0
            y += dy * 0.5
            row += 1

    p.restore()
