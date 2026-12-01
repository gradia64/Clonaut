"""Impostazioni persistenti della GUI (settings.json accanto a recurring.json)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

DEFAULTS = {
    "close_to_tray": True,      # chiudere la finestra la nasconde nella tray
    "minimize_to_tray": False,  # minimizzare la nasconde nella tray
    "start_in_tray": False,     # all'avvio resta ridotta nella tray
    "notify_finished": True,    # notifica a ogni trasferimento terminato
    "rclone_path": "",          # eseguibile rclone scelto a mano ("" = automatico)
    "language": "",             # lingua dell'interfaccia: "it", "en" ("" = del sistema)
    "theme": "system",          # aspetto: "system" (segue il desktop), "light", "dark"
    "check_updates": True,      # una volta al giorno: c'è una release più nuova?
    "skip_version": "",         # versione per cui l'utente ha scelto «Salta»
}


def config_dir() -> Path:
    """Cartella di configurazione della GUI (override test: CLONAUT_CONFIG_HOME).

    Al primo avvio dopo la rinomina, i file della vecchia cartella
    «rclone-gui» (settings.json, recurring.json) vengono copiati qui.
    """
    base = os.environ.get("CLONAUT_CONFIG_HOME")
    if not base:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(base) / "clonaut"
    _migrate_legacy(Path(base) / "rclone-gui", path)
    return path


def cache_dir() -> Path:
    """Cartella cache (log del demone), secondo XDG_CACHE_HOME."""
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "clonaut"


def make_private(path: Path) -> None:
    """Crea il file (se manca) e lo rende leggibile solo dal proprietario.

    Impostazioni, programmazioni e log del demone contengono nomi dei remote
    e percorsi sincronizzati: con l'umask tipico nascerebbero 0644, leggibili
    dagli altri utenti se la home lo permette. Va chiamata prima di scrivere;
    sistema anche i file creati larghi dalle versioni precedenti. Niente
    umask globale: rclone la erediterebbe e cambierebbe i permessi dei file
    sincronizzati.
    """
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def write_private(path: Path, text: str) -> None:
    """Scrive un file di stato con permessi 0600 (vedi make_private), in modo atomico.

    Il testo va in un file temporaneo nella stessa cartella (mkstemp lo crea
    già 0600), che dopo fsync prende il posto del vecchio con os.replace: un
    crash o un disco pieno a metà scrittura lasciano intatta la versione
    precedente invece di un file troncato.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:   # anche la rinomina deve arrivare sul disco
        dir_fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _migrate_legacy(old: Path, new: Path) -> None:
    """Copia i file del vecchio nome «GUI rclone» se la nuova cartella non esiste."""
    if new.exists() or not old.is_dir():
        return
    try:
        new.mkdir(parents=True, exist_ok=True)
        for name in ("settings.json", "recurring.json"):
            src = old / name
            if src.is_file():
                write_private(new / name, src.read_text())
    except OSError:
        pass


def settings_path() -> Path:
    return config_dir() / "settings.json"


def load() -> dict:
    data = dict(DEFAULTS)
    try:
        stored = json.loads(settings_path().read_text())
    except (OSError, ValueError):
        return data
    if isinstance(stored, dict):
        for key in DEFAULTS:
            if key in stored:
                data[key] = _coerce(key, stored[key])
    return data


_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off", ""}


def _coerce(key: str, value):
    """Converte un valore al tipo del suo predefinito (bool o testo).

    Per i booleani `bool("false")` sarebbe True: i testi si interpretano
    esplicitamente (true/false, 1/0, yes/no, on/off) e un valore che non
    si capisce lascia il predefinito.
    """
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            text = value.strip().lower()
            if text in _TRUE:
                return True
            if text in _FALSE:
                return False
        return default
    return str(value or "").strip()


def save(values: dict) -> None:
    data = {key: _coerce(key, values.get(key, DEFAULTS[key])) for key in DEFAULTS}
    write_private(settings_path(), json.dumps(data, indent=2))
