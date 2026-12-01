"""Aspetto: temi chiaro e scuro, modalità «Sistema», cambio dalle impostazioni."""

from __future__ import annotations

import pytest

from clonaut import theme
from clonaut.qtcompat import QtGui, QtWidgets
from conftest import needs_rclone

_WINDOW = QtGui.QPalette.ColorRole.Window


@pytest.fixture(autouse=True)
def _back_to_light(qapp):
    """Ogni test riparte dal tema chiaro e lo lascia così agli altri."""
    theme.apply(qapp, "light")
    yield
    theme.apply(qapp, "light")


def test_i_due_temi_hanno_gli_stessi_colori():
    assert theme.THEMES["light"].keys() == theme.THEMES["dark"].keys()


@pytest.mark.parametrize("name", ["light", "dark"])
def test_foglio_di_stile_completo(name):
    qss = theme.stylesheet(name)
    assert theme.THEMES[name]["bg"] in qss
    assert "{" in qss and "{{" not in qss   # format() riuscito


def test_scelta_esplicita_e_sistema(qapp, monkeypatch):
    assert theme.resolve("light", qapp) == "light"
    assert theme.resolve("dark", qapp) == "dark"
    monkeypatch.setattr(theme, "system_is_dark", lambda app=None: True)
    assert theme.resolve("system", qapp) == "dark"
    monkeypatch.setattr(theme, "system_is_dark", lambda app=None: False)
    assert theme.resolve("system", qapp) == "light"
    assert theme.resolve("boh", qapp) == "light"   # valore sconosciuto: come «Sistema»


def test_apply_imposta_palette_e_stile(qapp):
    assert theme.apply(qapp, "dark") == "dark"
    assert qapp.palette().color(_WINDOW).name() == theme.THEMES["dark"]["bg"]
    assert theme.THEMES["dark"]["surface"] in qapp.styleSheet()
    assert theme.color("green").name() == theme.THEMES["dark"]["green"]
    theme.apply(qapp, "light")
    assert qapp.palette().color(_WINDOW).name() == theme.THEMES["light"]["bg"]


def test_remap_dei_colori_di_stato(qapp):
    theme.apply(qapp, "dark")
    table = theme.remap_table()
    assert table[theme.THEMES["light"]["red"]] == theme.THEMES["dark"]["red"]


def test_impostazioni_aspetto(qapp):
    from clonaut.ui.settings_dialog import SettingsDialog
    dlg = SettingsDialog({"theme": "dark"})
    assert [dlg.cb_theme.itemData(i) for i in range(dlg.cb_theme.count())] == \
        ["system", "light", "dark"]
    assert dlg.values()["theme"] == "dark"
    assert SettingsDialog({}).values()["theme"] == "system"


@needs_rclone
def test_cambio_tema_subito_e_ridipinto(window, qapp, monkeypatch):
    from clonaut.ui import main_window
    tab = window.transfers_tab
    tab._new_dry_row("dry-x", "copy", "/a", "/b")
    row = tab._dry_rows["dry-x"]
    assert row.foreground(4).color().name() == theme.THEMES["light"]["blue"]

    class Dlg:
        def __init__(self, *_a, **_k):
            pass

        def exec(self):
            return QtWidgets.QDialog.DialogCode.Accepted

        def values(self):
            return {"theme": "dark"}

    monkeypatch.setattr(main_window, "SettingsDialog", Dlg)
    window._open_settings()
    assert qapp.palette().color(_WINDOW).name() == theme.THEMES["dark"]["bg"]
    assert row.foreground(4).color().name() == theme.THEMES["dark"]["blue"]
    assert theme.THEMES["dark"]["green"] in window._status_lbl.text()


@needs_rclone
def test_sistema_segue_il_desktop(window, qapp, monkeypatch):
    monkeypatch.setattr(theme, "system_is_dark", lambda app=None: True)
    window.settings["theme"] = "light"          # scelta esplicita: non cambia
    window._on_system_scheme_changed()
    assert qapp.palette().color(_WINDOW).name() == theme.THEMES["light"]["bg"]
    window.settings["theme"] = "system"
    window._on_system_scheme_changed()
    assert qapp.palette().color(_WINDOW).name() == theme.THEMES["dark"]["bg"]


@pytest.mark.parametrize("name", ["light", "dark"])
def test_icone_disegnate_in_cache(name):
    import re
    from pathlib import Path
    qss = theme.stylesheet(name)
    paths = re.findall(r'url\("([^"]+)"\)', qss)
    assert len(paths) >= 3     # spunta e frecce
    for path in paths:
        img = QtGui.QImage(path)
        assert not img.isNull() and Path(path).stat().st_size > 0
