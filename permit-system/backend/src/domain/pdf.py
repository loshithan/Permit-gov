"""Minimal permit / CoC PDF rendering (reportlab). Sinhala/Tamil need a TTF with those scripts;
the renderer looks for Noto/Nirmala fonts and falls back to English-only text if none is installed."""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_CANDIDATES = {
    "si": ["PDF_FONT_SI", "NotoSansSinhala-Regular.ttf", "Nirmala.ttf", "NirmalaUI.ttf"],
    "ta": ["PDF_FONT_TA", "NotoSansTamil-Regular.ttf", "Nirmala.ttf", "NirmalaUI.ttf"],
}
_DIRS = [Path(p) for p in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/noto", "/usr/share/fonts/truetype",
                           "/Library/Fonts", "/System/Library/Fonts/Supplemental")]


def _find_font(lang: str) -> str | None:
    for cand in _CANDIDATES[lang]:
        if cand.startswith("PDF_FONT") and os.environ.get(cand):
            return os.environ[cand]
        for d in _DIRS:
            if (d / cand).exists():
                return str(d / cand)
    return None


def _font_for(lang: str) -> str:
    if lang == "en":
        return "Helvetica"
    name = f"font-{lang}"
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    path = _find_font(lang)
    if path:
        pdfmetrics.registerFont(TTFont(name, path))
        return name
    return "Helvetica"


def render_certificate_pdf(title: str, number: str, lines: list[str], lang: str, footer: str) -> tuple[bytes, str]:
    """Returns (pdf_bytes, sha256). Always marks who signed - never an agent."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    font = _font_for(lang)
    w, h = A4
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, h - 60, title)
    c.setFont("Helvetica", 11)
    c.drawString(50, h - 85, f"No: {number}")
    y = h - 120
    for line in lines:
        text = line if font != "Helvetica" or line.isascii() else line.encode("ascii", "replace").decode()
        c.setFont(font if not line.isascii() else "Helvetica", 11)
        c.drawString(50, y, text[:110])
        y -= 18
        if y < 80:
            c.showPage()
            y = h - 60
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(50, 50, footer)
    c.save()
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()


def pdf_extra_info() -> dict[str, Any]:
    return {"si_font": _find_font("si"), "ta_font": _find_font("ta")}
