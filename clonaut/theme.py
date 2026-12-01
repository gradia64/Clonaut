"""Aspetto dell'app: tema chiaro, scuro o quello del sistema.

Ogni tema è un insieme di colori che riempie sia la palette Qt (menu,
dialoghi, caselle, suggerimenti: tutto ciò che il foglio di stile non tocca)
sia il foglio di stile globale. Anche il tema chiaro imposta la sua palette:
senza, su un desktop scuro i widget non coperti dal foglio di stile
prenderebbero i colori del sistema e si mescolerebbero ai nostri.

«Sistema» segue lo schema di colori del desktop (Qt 6.5+, QStyleHints) e
cambia insieme a lui mentre l'app è aperta. Se il desktop non lo dice, chiaro.
"""

from __future__ import annotations

from .qtcompat import QtCore, QtGui, QtWidgets
from .settings import cache_dir

CHOICES = ("system", "light", "dark")

_LIGHT = {
    "bg": "#f4f5f7", "surface": "#ffffff", "border": "#d9dce1",
    "tab_bg": "#e7e9ec", "tab_fg": "#4b5563", "text": "#1f2937",
    "btn_bg": "#ffffff", "btn_border": "#c9ccd3", "btn_hover_bg": "#f0f3f8",
    "btn_hover_border": "#9aa3af", "btn_pressed": "#e3e8ef",
    "dis_fg": "#9ca3af", "dis_bg": "#f3f4f6", "dis_border": "#dde0e5",
    "alt_row": "#f7f8fa", "sel_bg": "#dbe7fb", "sel_fg": "#1f2937",
    "header_bg": "#eef0f3", "header_fg": "#374151", "prog_bg": "#e9ebef",
    "accent": "#2f6fd8", "accent2": "#4f8ef7", "hint": "#6b7280",
    "warn_fg": "#92400e", "warn_bg": "#fef3c7", "warn_border": "#fcd34d",
    "splitter": "#e5e7eb", "scroll": "#c3c8d0", "link": "#1565c0",
    # stati nella coda e pallino della barra di stato
    "green": "#1a7f37", "red": "#c62828", "blue": "#1565c0", "gray": "#6b7280",
}

_DARK = {
    "bg": "#1e2024", "surface": "#26282d", "border": "#3a3e45",
    "tab_bg": "#2c2f35", "tab_fg": "#a9b1bc", "text": "#e6e8eb",
    "btn_bg": "#2f3238", "btn_border": "#464b53", "btn_hover_bg": "#383c43",
    "btn_hover_border": "#5c636d", "btn_pressed": "#41464e",
    "dis_fg": "#6b717a", "dis_bg": "#2a2c31", "dis_border": "#383b41",
    "alt_row": "#2a2c31", "sel_bg": "#2d4a78", "sel_fg": "#f0f3f6",
    "header_bg": "#2c2f35", "header_fg": "#c9d1d9", "prog_bg": "#33363c",
    "accent": "#4f8ef7", "accent2": "#6aa3ff", "hint": "#9aa3ae",
    "warn_fg": "#f5d48a", "warn_bg": "#3d3214", "warn_border": "#8a6d1f",
    "splitter": "#33363c", "scroll": "#4a4f57", "link": "#6cb6ff",
    "green": "#3fb950", "red": "#f47067", "blue": "#6cb6ff", "gray": "#9aa3ae",
}

THEMES = {"light": _LIGHT, "dark": _DARK}

_QSS = """
* {{ font-size: 13px; }}
QMainWindow, QDialog {{ background: {bg}; }}
QTabWidget::pane {{
    border: 1px solid {border}; border-radius: 4px; background: {surface}; top: -1px;
}}
QTabBar::tab {{
    padding: 7px 18px; margin-right: 2px; border: 1px solid {border};
    border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px;
    background: {tab_bg}; color: {tab_fg};
}}
QTabBar::tab:selected {{ background: {surface}; color: {text}; font-weight: 600; }}
QPushButton {{
    padding: 6px 14px; background: {btn_bg}; color: {text};
    border: 1px solid {btn_border}; border-radius: 6px;
}}
QPushButton:hover {{ background: {btn_hover_bg}; border-color: {btn_hover_border}; }}
QPushButton:pressed {{ background: {btn_pressed}; }}
QPushButton:disabled {{ color: {dis_fg}; background: {dis_bg}; border-color: {dis_border}; }}
QTreeWidget {{
    border: 1px solid {border}; border-radius: 6px; background: {surface};
    alternate-background-color: {alt_row}; color: {text};
}}
QTreeWidget::item:selected {{ background: {sel_bg}; color: {sel_fg}; }}
QHeaderView::section {{
    background: {header_bg}; border: none; border-right: 1px solid {dis_border};
    padding: 5px 8px; font-weight: 600; color: {header_fg};
}}
QProgressBar {{
    border: 1px solid {btn_border}; border-radius: 6px; background: {prog_bg};
    height: 16px; text-align: center; font-size: 10px; color: {header_fg};
}}
QProgressBar::chunk {{
    border-radius: 5px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent2}, stop:1 {accent});
}}
QLineEdit, QComboBox, QSpinBox {{
    padding: 5px 8px; border: 1px solid {btn_border}; border-radius: 6px;
    background: {surface}; color: {text};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
QLabel[role="hint"] {{ color: {hint}; }}
QLabel[role="warn"] {{
    color: {warn_fg}; background: {warn_bg}; border: 1px solid {warn_border};
    border-radius: 6px; padding: 8px;
}}
QGroupBox {{
    font-weight: 600; border: 1px solid {border}; border-radius: 6px;
    margin-top: 12px; background: {surface}; padding-top: 6px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
QSplitter::handle {{ background: {splitter}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {scroll}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QCheckBox::indicator {{
    width: 14px; height: 14px; border: 1px solid {btn_hover_border}; border-radius: 3px;
    background: {surface};
}}
QCheckBox::indicator:hover {{ border-color: {accent}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url("{check}"); }}
QSpinBox {{ padding-right: 20px; }}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border; width: 18px; background: {btn_bg};
    border-left: 1px solid {btn_border};
}}
QSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 6px; }}
QSpinBox::down-button {{
    subcontrol-position: bottom right; border-bottom-right-radius: 6px;
    border-top: 1px solid {btn_border};
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {btn_hover_bg}; }}
QSpinBox::up-arrow {{ image: url("{up}"); width: 9px; height: 9px; }}
QSpinBox::down-arrow {{ image: url("{down}"); width: 9px; height: 9px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background: {surface}; color: {text}; border: 1px solid {border};
    selection-background-color: {sel_bg}; selection-color: {sel_fg};
}}
QCheckBox::indicator:disabled {{ background: {dis_bg}; border-color: {dis_border}; }}
QCheckBox::indicator:checked:disabled {{ background: {dis_border}; }}
"""

_current = "light"


def _icon(kind: str, color: str) -> str:
    """Percorso di un'icona disegnata qui la prima volta (in cache).

    Il foglio di stile ridisegna caselle, caselle numeriche e tendine, ma così
    Qt non mette più spunta e frecce (e Fusion ricava il bordo delle caselle
    dallo sfondo scurito: sul tema scuro diventa nero). Servono immagini, e
    disegnarle evita file in più nei pacchetti. `kind`: check, up, down.
    """
    path = cache_dir() / "theme" / f"{kind}-{color.lstrip('#')}-v1.png"
    if path.exists():
        return path.as_posix()
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 28   # il doppio di quanto si vede: nitida anche in HiDPI
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(img)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor(color), 3.6)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    points = {"check": ((6.5, 14.5), (11.5, 19.5), (21.5, 8.5)),
              "up": ((6, 18), (14, 10), (22, 18)),
              "down": ((6, 10), (14, 18), (22, 10))}[kind]
    painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in points]))
    painter.end()
    img.save(str(path), "PNG")
    return path.as_posix()


def stylesheet(name: str) -> str:
    """Foglio di stile globale del tema «light» o «dark»."""
    colors = THEMES[name]
    try:
        icons = {"check": _icon("check", "#ffffff"),
                 "up": _icon("up", colors["header_fg"]),
                 "down": _icon("down", colors["header_fg"])}
    except OSError:
        icons = {"check": "", "up": "", "down": ""}   # cache non scrivibile
    return _QSS.format(**icons, **colors)


def palette(name: str) -> QtGui.QPalette:
    """Palette Qt del tema: colori dei widget che il foglio di stile non copre."""
    c = {k: QtGui.QColor(v) for k, v in THEMES[name].items()}
    role = QtGui.QPalette.ColorRole
    group = QtGui.QPalette.ColorGroup
    pal = QtGui.QPalette()
    for r, key in ((role.Window, "bg"), (role.WindowText, "text"), (role.Base, "surface"),
                   (role.AlternateBase, "alt_row"), (role.Text, "text"),
                   (role.Button, "btn_bg"), (role.ButtonText, "text"),
                   (role.ToolTipBase, "surface"), (role.ToolTipText, "text"),
                   (role.PlaceholderText, "hint"), (role.Highlight, "accent"),
                   (role.Link, "link"), (role.LinkVisited, "link"),
                   (role.BrightText, "red"), (role.Light, "btn_hover_bg"),
                   (role.Midlight, "btn_pressed"), (role.Mid, "border"),
                   (role.Dark, "btn_border"), (role.Shadow, "btn_border")):
        pal.setColor(r, c[key])
    pal.setColor(role.HighlightedText, QtGui.QColor("#ffffff"))   # su accent, in entrambi
    for r in (role.Text, role.WindowText, role.ButtonText):
        pal.setColor(group.Disabled, r, c["dis_fg"])
    return pal


def system_is_dark(app: QtWidgets.QApplication | None = None) -> bool:
    """True se il desktop usa uno schema scuro (Qt 6.5+); False se chiaro o ignoto."""
    app = app or QtWidgets.QApplication.instance()
    hints = app.styleHints() if app is not None else None
    scheme = getattr(hints, "colorScheme", None)
    if scheme is None:
        return False
    return scheme() == QtCore.Qt.ColorScheme.Dark


def resolve(choice: str, app: QtWidgets.QApplication | None = None) -> str:
    """«system»/«light»/«dark» → il tema da applicare («light» o «dark»)."""
    if choice in THEMES:
        return choice
    return "dark" if system_is_dark(app) else "light"


def apply(app: QtWidgets.QApplication, choice: str) -> str:
    """Applica il tema scelto all'app intera; restituisce quello effettivo."""
    global _current
    name = resolve(choice, app)
    _current = name
    app.setPalette(palette(name))
    app.setStyleSheet(stylesheet(name))
    return name


def current() -> str:
    """Tema applicato per ultimo («light» o «dark»)."""
    return _current


def color(key: str) -> QtGui.QColor:
    """Un colore del tema applicato (es. «green» per un job riuscito)."""
    return QtGui.QColor(THEMES[_current][key])


def hex_color(key: str) -> str:
    """Come color(), in forma «#rrggbb» per i testi HTML."""
    return THEMES[_current][key]


def scheme_signal(app: QtWidgets.QApplication):
    """Segnale Qt dei cambi di schema del desktop (Qt 6.5+), o None."""
    return getattr(app.styleHints(), "colorSchemeChanged", None)


STATUS_KEYS = ("green", "red", "blue", "gray")


def remap_table() -> dict[str, str]:
    """Colori di stato degli altri temi («#rrggbb») → lo stesso colore nel tema attuale."""
    table = {}
    for name, colors in THEMES.items():
        if name != _current:
            for key in STATUS_KEYS:
                table[colors[key].lower()] = THEMES[_current][key]
    return table
