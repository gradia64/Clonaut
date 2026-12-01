"""Funzioni di utilità: formattazioni, stile globale, icona dell'app."""

from __future__ import annotations

import html
import re

from .i18n import tr
from .qtcompat import QtCore, QtGui

_TAG_RE = re.compile(r"<[^>]+>")


def human_size(n) -> str:
    """Formatta un numero di byte in forma leggibile (es. "12.3 MiB")."""
    if n is None:
        return "—"
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "—"
    if n < 0:
        return "—"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if n < 1024 or unit == "PiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "—"


def human_speed(n) -> str:
    """Formatta una velocità in byte/s (es. "4.2 MiB/s")."""
    try:
        if n is None or float(n or 0) <= 0:
            return "—"
    except (TypeError, ValueError):
        return "—"   # valore inatteso da rclone: non far cadere l'aggiornamento
    return f"{human_size(n)}/s"


def fmt_eta(seconds) -> str:
    """Formatta un ETA in secondi (es. "1h 03m")."""
    if seconds is None:
        return "—"
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return "—"
    if seconds < 0 or seconds > 10**9:
        return "—"
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h >= 24:
        d, h = divmod(h, 24)
        return tr("{d}g {h:02d}h").format(d=d, h=h)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def fmt_duration(seconds) -> str:
    """Formatta la durata di un job finito (es. "12.2s")."""
    if seconds is None:
        return "—"
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return "—"
    if seconds < 0:
        return "—"
    if seconds < 60:
        return f"{seconds:.1f}s"
    return fmt_eta(seconds)


def strip_html(text: str) -> str:
    """Riduce l'help HTML delle opzioni a testo leggibile per i tooltip."""
    if not text:
        return ""
    text = text.replace("<br>", "\n").replace("</p>", "\n")
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    lines = [ln.strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)[:500]


def esc(text) -> str:
    """Testo arbitrario (errori di rclone, percorsi) per message box e tooltip.

    Qt mostra come HTML un testo che «sembra» HTML: un errore o un nome di
    file venuto da un remote potrebbe così inserire link o immagini. Senza
    «<» il testo non può contenere tag e resta com'è; altrimenti viene
    convertito e marcato come HTML in modo esplicito (con <qt>, perché Qt
    guarda solo la prima riga per decidere), conservando a capo e spazi.
    """
    text = str(text or "")
    if "<" not in text:
        return text
    body = html.escape(text, quote=False).replace("  ", "&nbsp; ").replace("\n", "<br>")
    return f"<qt>{body}</qt>"


# il foglio di stile globale sta in theme.py (temi chiaro e scuro)
def app_icon() -> QtGui.QIcon:
    """Icona semplice: quadrato arrotondato blu con due frecce (su/giù)."""
    pm = QtGui.QPixmap(64, 64)
    pm.fill(QtGui.QColor(0, 0, 0, 0))
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.setPen(QtGui.QPen(QtGui.QColor("transparent")))
    p.setBrush(QtGui.QColor("#2f6fd8"))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    pen = QtGui.QPen(QtGui.QColor("white"), 6, QtCore.Qt.PenStyle.SolidLine,
                     QtCore.Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    # freccia su
    p.drawLine(24, 44, 24, 24)
    p.drawLine(24, 24, 16, 32)
    p.drawLine(24, 24, 32, 32)
    # freccia giù
    p.drawLine(42, 20, 42, 40)
    p.drawLine(42, 40, 34, 32)
    p.drawLine(42, 40, 50, 32)
    p.end()
    icon = QtGui.QIcon(pm)
    icon.addPixmap(pm)
    return icon
