"""Tab «Trasferimenti»: coda job con progressi, annullamento e file in corso."""

from __future__ import annotations

import json
import os
import time

from pathlib import Path

from ..api import ApiError
from ..appctx import AppContext
from ..i18n import N_, tr
from ..qtcompat import QtCore, QtGui, QtWidgets, Signal
from .. import settings as app_settings
from .. import theme
from ..util import esc, fmt_duration, fmt_eta, human_size, human_speed
from ..worker import CallWorker, DryRunWorker
from .transfer_dialog import TransferDialog
from .trash_dialog import TrashDialog

_COLS = [N_("Job"), N_("Tipo"), N_("Sorgente"), N_("Destinazione"), N_("Stato"),
         N_("Progresso"), N_("Velocità"), N_("ETA"), N_("Trasferito")]


_ROLE_JID = QtCore.Qt.ItemDataRole.UserRole          # jobid corrente della riga
_ROLE_REC = QtCore.Qt.ItemDataRole.UserRole + 1      # def_id per le righe ⏰
_ROLE_BACKUP = QtCore.Qt.ItemDataRole.UserRole + 2   # cartella cestino della riga


def _rec_path() -> Path:
    return app_settings.config_dir() / "recurring.json"


_MODE_LABEL = {"copy": N_("Copia"), "move": N_("Sposta"), "sync": N_("Sincronizza")}


def _mode(mode: str, default: str | None = None) -> str:
    """Nome della modalità nella lingua dell'interfaccia (o `default`)."""
    label = _MODE_LABEL.get(mode)
    if label:
        return tr(label)
    return mode if default is None else default


_MAX_INTERVAL = 999 * 86400   # il massimo che il dialogo permette (999 giorni)
# snapshot consecutivi senza il job di un giro ⏰ prima di darlo per perso
# (rcd riavviato, job scaduto): circa 20 s col polling a 0,9 s
_LOST_AFTER = 20


def _text(value) -> str:
    return str(value) if isinstance(value, (str, int, float)) else ""


def _parse_recurring(d) -> tuple[str, dict] | None:
    """Una programmazione letta da recurring.json, con ogni campo del tipo giusto.

    Il file si può modificare a mano o rovinare: una voce strana viene
    saltata o corretta qui, all'unico punto d'ingresso, invece di far
    cadere l'avvio o il timer delle programmazioni più tardi.
    """
    if not isinstance(d, dict):
        return None
    def_id = d.get("id")
    if (not isinstance(def_id, str) or not def_id.startswith("rec-")
            or not def_id[4:].isascii() or not def_id[4:].isdecimal()):
        return None
    mode = d.get("mode", "copy")
    interval = d.get("interval")
    if isinstance(interval, bool) or not isinstance(interval, (int, float)):
        interval = 3600
    elif interval != interval or interval in (float("inf"), float("-inf")):
        interval = 3600                          # NaN o infinito
    last_start = d.get("last_start")
    if (isinstance(last_start, bool) or not isinstance(last_start, (int, float))
            or last_start != last_start or abs(last_start) == float("inf")):
        last_start = None
    last_status = d.get("last_status")
    exclude = d.get("exclude")
    return def_id, {
        "mode": mode if mode in _MODE_LABEL else "copy",
        "src": _text(d.get("src")), "dst": _text(d.get("dst")),
        "exclude": [_text(x) for x in exclude] if isinstance(exclude, list) else [],
        "interval": min(_MAX_INTERVAL, max(60, int(interval))),
        "backup_dir": _text(d.get("backup_dir")),
        "enabled": bool(d.get("enabled", True)),
        "last_start": last_start,
        "last_status": last_status if last_status in ("ok", "err") else None,
        "last_error": _text(d.get("last_error")),
        "current_jid": None,   # il rcd è nuovo: nessun giro in corso
    }


class TransfersTab(QtWidgets.QWidget):
    """Coda dei trasferimenti con barre di avanzamento aggiornate dal PollWorker."""

    job_started = Signal(int)          # un nuovo job è in coda: registrarli nel worker
    job_finished = Signal(str, bool)   # titolo, ok — per le notifiche tray
    job_dismissed = Signal(int)        # riga tolta dalla coda: il worker smette di seguirla

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self._rows: dict[int, tuple[QtWidgets.QTreeWidgetItem, QtWidgets.QProgressBar]] = {}
        self._meta: dict[int, dict] = {}   # jobid -> {mode, src, dst, ...}
        self._last: dict | None = None
        self._dry_rows: dict[str, QtWidgets.QTreeWidgetItem] = {}
        self._dry_workers: dict[str, DryRunWorker] = {}
        self._dry_seq = 0
        self._prev_finished: set[int] | None = None   # per le notifiche di fine job
        # trasferimenti ripetuti (programmazioni ⏰)
        self._recurrent: dict[str, dict] = {}
        self._rec_item: dict[str, QtWidgets.QTreeWidgetItem] = {}
        self._rec_bars: dict[str, QtWidgets.QProgressBar] = {}
        self._rec_of_jid: dict[int, str] = {}   # jobid del giro in corso -> def_id
        self._rec_missing: dict[int, int] = {}  # jobid -> snapshot senza di lui
        # avvii dei giri in corso (chiamata rc fuori dal thread della GUI)
        self._rec_starters: dict[str, CallWorker] = {}
        self._rec_next_id = 1
        self._dismissed: set[int] = set()   # job tolti con «Rimuovi completati»
        # avviso sulle programmazioni (file illeggibile o non salvabile):
        # resta sulla riga ⏰ finché il problema non si risolve
        self._rec_warning = ""
        self._rec_save_failed = False

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # -- barra azioni
        bar = QtWidgets.QHBoxLayout()
        btn_new = QtWidgets.QPushButton(tr("＋ Nuovo trasferimento"))
        btn_new.clicked.connect(self._on_new)
        self.btn_stop = QtWidgets.QPushButton(tr("⏹ Annulla"))
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop)
        btn_clear = QtWidgets.QPushButton(tr("🧹 Rimuovi completati"))
        btn_clear.clicked.connect(self._on_clear)
        self.btn_trash = QtWidgets.QPushButton(tr("🗑 Cestino"))
        self.btn_trash.setEnabled(False)
        self.btn_trash.clicked.connect(self._on_open_trash)
        self.btn_trash.setToolTip(tr("Apre il cestino di sicurezza del trasferimento "
                                  "selezionato (richiede il campo «Cestino»)"))
        bar.addWidget(btn_new)
        bar.addWidget(self.btn_stop)
        bar.addWidget(btn_clear)
        bar.addWidget(self.btn_trash)
        bar.addStretch(1)
        self.lbl_agg = QtWidgets.QLabel("")
        self.lbl_agg.setProperty("role", "hint")
        # può contenere il testo di un errore: mai interpretarlo come HTML
        self.lbl_agg.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        bar.addWidget(self.lbl_agg)
        layout.addLayout(bar)

        # -- azioni sulla programmazione ⏰ selezionata (le stesse del tasto
        #    destro), su una riga a parte per non allargare la finestra
        rec_bar = QtWidgets.QHBoxLayout()
        rec_bar.addWidget(QtWidgets.QLabel(tr("⏰ Programmazione:")))
        self.btn_run_now = QtWidgets.QPushButton(tr("▶ Avvia ora"))
        self.btn_run_now.setToolTip(tr("Avvia subito un giro della programmazione "
                                       "selezionata, anche se è in pausa"))
        self.btn_run_now.clicked.connect(self._on_run_now)
        self.btn_edit = QtWidgets.QPushButton(tr("✏ Modifica…"))
        self.btn_edit.setToolTip(tr("Modifica la programmazione selezionata"))
        self.btn_edit.clicked.connect(self._on_edit)
        self.btn_pause = QtWidgets.QPushButton(tr("⏸ Metti in pausa"))
        self.btn_pause.setToolTip(tr("Sospende o riattiva i giri automatici "
                                     "della programmazione selezionata"))
        self.btn_pause.clicked.connect(self._on_pause)
        self.btn_unschedule = QtWidgets.QPushButton(tr("✕ Rimuovi programmazione"))
        self.btn_unschedule.setToolTip(tr("Rimuove la programmazione selezionata; "
                                          "i file già copiati restano dove sono"))
        self.btn_unschedule.clicked.connect(self._on_unschedule)
        for btn in (self.btn_run_now, self.btn_edit, self.btn_pause,
                    self.btn_unschedule):
            btn.setEnabled(False)
            rec_bar.addWidget(btn)
        # avviso sul file delle programmazioni: qui c'è spazio, e andando a
        # capo non allarga la finestra
        self.lbl_rec_warn = QtWidgets.QLabel("")
        self.lbl_rec_warn.setProperty("role", "warn")
        self.lbl_rec_warn.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.lbl_rec_warn.setWordWrap(True)
        self.lbl_rec_warn.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight
                                       | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.lbl_rec_warn.hide()
        rec_bar.addWidget(self.lbl_rec_warn, 1)
        rec_bar.addStretch(0)
        layout.addLayout(rec_bar)

        # -- coda job
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels([tr(c) for c in _COLS])
        self.tree.setRootIsDecorated(False)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.tree.header()
        for col, width in ((0, 55), (1, 110), (4, 150), (5, 170),
                           (6, 100), (7, 80), (8, 260)):
            header.setSectionResizeMode(col, QtWidgets.QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(col, width)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.tree.itemSelectionChanged.connect(self._update_files)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self.tree, 3)

        # -- file in corso del job selezionato
        group = QtWidgets.QGroupBox(tr("File in corso (job selezionato)"))
        g_layout = QtWidgets.QVBoxLayout(group)
        self.lbl_files = QtWidgets.QLabel("")
        self.lbl_files.setProperty("role", "hint")
        self.lbl_files.setWordWrap(True)
        self.lbl_files.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        g_layout.addWidget(self.lbl_files)
        self.files = QtWidgets.QTreeWidget()
        self.files.setHeaderLabels([tr("File"), tr("Completato"), tr("Dimensione"), tr("Velocità")])
        self.files.setRootIsDecorated(False)
        self.files.setAlternatingRowColors(True)
        fh = self.files.header()
        fh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 170), (2, 110), (3, 110)):
            fh.setSectionResizeMode(col, QtWidgets.QHeaderView.ResizeMode.Interactive)
            self.files.setColumnWidth(col, width)
        self.files.setMinimumHeight(110)
        g_layout.addWidget(self.files)
        layout.addWidget(group, 1)

        hint = QtWidgets.QLabel(
            tr("I percorsi remoti si scrivono «nome:cartella»; quelli locali come "
            "percorso del filesystem (anche un singolo file). I programmati ⏰ "
            "si gestiscono coi pulsanti in alto o col tasto destro: avvia ora, "
            "modifica, pausa, rimuovi (doppio clic per modificarli)."))
        hint.setProperty("role", "hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # -- programmazioni ⏰ salvate + timer di avvio (dopo la creazione di tree)
        self._load_recurring()
        self.tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self._rec_timer = QtCore.QTimer(self)
        self._rec_timer.setInterval(1000)
        self._rec_timer.timeout.connect(self._on_rec_tick)
        self._rec_timer.start()
        self._update_files()   # testo iniziale del pannello file

    # ------------------------------------------------------------- avvio job

    def start_transfer(self, mode: str, src: str, dst: str,
                       exclude: list[str] | None = None,
                       backup_dir: str | None = None) -> int:
        """Avvia un job tramite l'API e registra i metadati per la tabella."""
        jobid = self.ctx.api.start_transfer(mode, src, dst, exclude=exclude,
                                            backup_dir=backup_dir)
        self._meta[jobid] = {"mode": mode, "src": src, "dst": dst,
                             "exclude": exclude or [],
                             "backup_dir": backup_dir or ""}
        self.job_started.emit(jobid)
        return jobid

    def start_dry(self, mode: str, src: str, dst: str,
                  exclude: list[str] | None = None,
                  backup_dir: str | None = None) -> str:
        """Prova a vuoto sul backend dedicato (--dry-run), con riga in coda."""
        self._dry_seq += 1
        key = f"dry-{self._dry_seq}"
        self._new_dry_row(key, mode, src, dst, backup_dir)
        try:
            api = self.ctx.ensure_dry_backend()
        except Exception as exc:  # noqa: BLE001 — mostra l'errore sulla riga
            self._on_dry_done(key, False, str(exc))
            return key
        worker = DryRunWorker(api, key, mode, src, dst, exclude, backup_dir)
        worker.done.connect(self._on_dry_done)
        # il riferimento si lascia solo a thread finito: «done» arriva prima
        # della fine di run(), e un QThread distrutto mentre gira fa abortire
        worker.finished.connect(lambda k=key: self._drop_dry_worker(k))
        self._dry_workers[key] = worker
        worker.start()
        return key

    def dry_workers(self) -> list[DryRunWorker]:
        """Thread delle prove a vuoto non ancora finiti (da fermare all'uscita)."""
        return list(self._dry_workers.values())

    def background_threads(self) -> list:
        """Tutti i thread della scheda ancora attivi: prove e avvii dei giri ⏰."""
        return [*self._dry_workers.values(), *self._rec_starters.values()]

    def _drop_dry_worker(self, key: str) -> None:
        worker = self._dry_workers.pop(key, None)
        if worker is not None:
            worker.wait()   # «finished» precede di poco la vera fine del thread

    def _new_dry_row(self, key: str, mode: str, src: str, dst: str,
                     backup_dir: str | None = None) -> None:
        item = QtWidgets.QTreeWidgetItem()
        item.setText(0, "—")
        item.setText(1, tr("Prova · {mode}").format(mode=_mode(mode)))
        for col, path in ((2, src), (3, dst)):
            item.setText(col, path)
            item.setToolTip(col, esc(path))
        item.setText(4, tr("🧪 Prova in corso…"))
        item.setForeground(4, theme.color("blue"))
        item.setToolTip(4, tr("La prova è un trasferimento vero senza scritture: "
                           "può durare quanto il trasferimento stesso."))
        if backup_dir:
            item.setData(0, _ROLE_BACKUP, backup_dir)
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, 1000)
        bar.setFormat(tr("anteprima"))
        item.setSizeHint(5, QtCore.QSize(0, 24))
        self.tree.addTopLevelItem(item)
        self.tree.setItemWidget(item, 5, bar)
        self._rows[key] = (item, bar)
        self._dry_rows[key] = item

    def _on_dry_done(self, key: str, ok: bool, message: str) -> None:
        item = self._dry_rows.pop(key, None)
        entry = self._rows.get(key)
        if item is None or entry is None:
            return
        _item, bar = entry
        if ok:
            item.setText(4, tr("🧪 Prova completata — {summary}").format(summary=message)
                         if message else tr("🧪 Prova completata"))
            item.setForeground(4, theme.color("green"))
            item.setToolTip(4, tr("Anteprima a vuoto: nessun file scritto o eliminato."))
            bar.setValue(1000)
            bar.setFormat("%p%")
        else:
            item.setText(4, tr("✕ Prova fallita"))
            item.setForeground(4, theme.color("red"))
            item.setToolTip(4, esc(message))
            bar.setStyleSheet("QProgressBar::chunk { background: #d05a5a; }")
        # marcata come finita: «Rimuovi completati» può toglierla
        item.setData(4, QtCore.Qt.ItemDataRole.UserRole, True)

    def _on_new(self) -> None:
        TransferDialog(self.ctx, self).exec()

    # ------------------------------------------------------------ slot worker

    def on_snapshot(self, snap: dict) -> None:
        self._last = snap
        self._update_tree(snap)
        self._update_recurring(snap)
        self._update_files()
        self._update_agg(snap)
        self._notify_finished(snap)

    def _notify_finished(self, snap: dict) -> None:
        """Emette job_finished per i job appena terminati (notifiche tray)."""
        jobs = snap.get("jobs", {})
        if self._prev_finished is None:
            # primo snapshot: i job già finiti non generano notifiche
            self._prev_finished = {jid for jid, p in jobs.items()
                                   if p["status"].get("finished")}
            return
        for jid, payload in jobs.items():
            status = payload.get("status") or {}
            if not status.get("finished") or jid in self._prev_finished:
                continue
            self._prev_finished.add(jid)
            meta = self._meta.get(jid)
            if meta is None or meta.get("rec"):
                continue   # i giri programmati notificano da _update_recurring
            ok = bool(status.get("success"))
            text = (tr("{mode} completato: {src} → {dst}") if ok
                    else tr("{mode} in errore: {src} → {dst}"))
            self.job_finished.emit(text.format(
                mode=_mode(meta.get("mode", ""), tr("Trasferimento")),
                src=meta.get("src", "?"), dst=meta.get("dst", "?")), ok)

    def on_worker_error(self, message: str) -> None:
        self.lbl_agg.setText(tr("⚠ rcd non raggiungibile ({error})").format(error=message))

    def _update_agg(self, snap: dict) -> None:
        jobs = snap.get("jobs", {})
        active = sum(1 for p in jobs.values() if not p["status"].get("finished"))
        failed = sum(1 for p in jobs.values()
                     if p["status"].get("finished") and not p["status"].get("success"))
        speed = human_speed(snap.get("agg", {}).get("speed")) if active else "—"
        self.lbl_agg.setText(
            tr("⇅ {speed}   ·   {active} job attivi   ·   falliti: {failed}").format(
                speed=speed, active=active, failed=failed))

    def _set_rec_warning(self, warning: str) -> None:
        """Mostra (o toglie, con "") l'avviso sul file delle programmazioni."""
        if warning == self._rec_warning:
            return   # già mostrato: niente ripetizioni a ogni salvataggio
        self._rec_warning = warning
        self.lbl_rec_warn.setText(warning)
        self.lbl_rec_warn.setVisible(bool(warning))

    # ------------------------------------------------------------------ tabella

    def _update_tree(self, snap: dict) -> None:
        for jid in sorted(snap.get("jobs", {})):
            if jid in self._dismissed:
                continue   # tolto dall'utente con «Rimuovi completati»
            if jid in self._rec_of_jid or self._meta.get(jid, {}).get("rec"):
                continue   # i giri dei programmati ⏰ si dipingono sulla loro riga
            self._update_row(jid, snap["jobs"][jid])

    def _make_row(self, jid: int) -> tuple[QtWidgets.QTreeWidgetItem,
                                           QtWidgets.QProgressBar]:
        entry = self._rows.get(jid)
        if entry is not None:
            return entry
        item = QtWidgets.QTreeWidgetItem()
        self.tree.addTopLevelItem(item)
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, 1000)
        bar.setTextVisible(True)
        bar.setFormat("%p%")
        item.setSizeHint(5, QtCore.QSize(0, 24))
        self.tree.setItemWidget(item, 5, bar)
        self._rows[jid] = (item, bar)
        return item, bar

    def _update_row(self, jid: int, payload: dict) -> None:
        status = payload.get("status") or {}
        stats = payload.get("stats") or {}
        meta = self._meta.get(jid, {})
        item, bar = self._make_row(jid)
        item.setText(0, str(jid))
        item.setData(0, _ROLE_JID, jid)
        if meta.get("backup_dir"):
            item.setData(0, _ROLE_BACKUP, meta["backup_dir"])
        self._paint_state(item, bar, meta, status, stats)

    def _paint_state(self, item: QtWidgets.QTreeWidgetItem,
                     bar: QtWidgets.QProgressBar, meta: dict,
                     status: dict, stats: dict) -> None:
        """Colonne 1–8 della riga, comuni a job normali e giri programmati."""
        item.setText(1, _mode(meta.get("mode", ""), "—"))
        item.setText(2, meta.get("src", "—"))
        item.setText(3, meta.get("dst", "—"))
        item.setToolTip(2, esc(meta.get("src", "")))
        item.setToolTip(3, esc(meta.get("dst", "")))

        finished = bool(status.get("finished"))
        success = bool(status.get("success"))
        error = status.get("error") or ""

        if finished and success:
            state, color = tr("✓ Completato"), theme.color("green")
        elif finished and "context canceled" in error:
            state, color = tr("■ Annullato"), theme.color("gray")
        elif finished:
            state, color = tr("✕ Errore"), theme.color("red")
        elif stats.get("totalBytes"):
            state, color = tr("⇅ In corso"), theme.color("blue")
        elif stats.get("totalChecks"):
            # nulla da copiare (finora): rclone sta solo confrontando i file
            state, color = tr("… Confronto file"), theme.color("blue")
        else:
            state, color = tr("… Preparazione"), theme.color("blue")

        item.setText(4, state)
        item.setForeground(4, color)
        item.setToolTip(4, esc(error) or state)

        bytes_done = stats.get("bytes") or 0
        total = stats.get("totalBytes") or 0
        if total:
            bar.setValue(min(1000, int(bytes_done * 1000 / total)))
        elif finished and success:
            bar.setValue(1000)
        elif finished:
            bar.setValue(bar.value())  # lascia l'ultimo valore noto
        else:
            bar.setValue(0)
        # barra rossa per gli errori, colore normale altrimenti
        bar.setStyleSheet("QProgressBar::chunk { background: #d05a5a; }"
                          if finished and not success else "")

        if finished:
            item.setText(6, "—")
            item.setText(7, "—")
            item.setText(8, f"{human_size(bytes_done)} / {human_size(total)}"
                            f"  ({fmt_duration(status.get('duration'))})")
        else:
            item.setText(6, human_speed(stats.get("speed")))
            item.setText(7, fmt_eta(stats.get("eta")))
            item.setText(8, f"{human_size(bytes_done)} / {human_size(total)}")

        # abilitazione annulla
        if self.tree.currentItem() is item:
            self.btn_stop.setEnabled(not finished)

    # --------------------------------------------------- trasferimenti ripetuti

    def schedules_using_remote(self, name: str) -> list[str]:
        """Programmazioni ⏰ con sorgente, destinazione o cestino sul remote `name`."""
        prefix = f"{name}:"
        return [f"{d['src']} → {d['dst']}" for d in self._recurrent.values()
                if any(str(d.get(k) or "").startswith(prefix)
                       for k in ("src", "dst", "backup_dir"))]

    def add_recurring(self, mode: str, src: str, dst: str,
                      exclude: list[str] | None, interval_sec: int,
                      backup_dir: str | None = None) -> str:
        """Registra una programmazione ⏰ (il primo giro parte dal prossimo tick)."""
        def_id = f"rec-{self._rec_next_id}"
        self._rec_next_id += 1
        self._recurrent[def_id] = {
            "mode": mode, "src": src, "dst": dst,
            "exclude": list(exclude or []), "interval": int(interval_sec),
            "backup_dir": backup_dir or "",
            "enabled": True, "last_start": None,
            "last_status": None, "last_error": "", "current_jid": None,
        }
        self._new_rec_row(def_id, self._recurrent[def_id])
        self._save_recurring()
        return def_id

    def update_recurring(self, def_id: str, mode: str, src: str, dst: str,
                         exclude: list[str] | None, interval_sec: int,
                         backup_dir: str | None = None) -> bool:
        """Modifica una programmazione ⏰; True se un giro è in corso.

        Stato (attiva/in pausa), ultimo avvio ed esito vengono conservati:
        il prossimo giro parte da ultimo avvio + nuovo intervallo.
        """
        d = self._recurrent.get(def_id)
        if d is None:
            return False
        d.update({"mode": mode, "src": src, "dst": dst,
                  "exclude": list(exclude or []),
                  "interval": max(60, int(interval_sec)),
                  "backup_dir": backup_dir or ""})
        item = self._rec_item.get(def_id)
        running = d.get("current_jid") is not None or bool(d.get("starting"))
        if item is not None:
            item.setData(0, _ROLE_BACKUP, d["backup_dir"] or None)
            if not running:   # il giro in corso mostra ancora i suoi percorsi
                self._paint_rec_paths(item, d)
                self._paint_rec_idle(def_id, d)
        self._save_recurring()
        self._update_files()
        return running

    def _paint_rec_paths(self, item: QtWidgets.QTreeWidgetItem, d: dict) -> None:
        item.setText(1, _mode(d["mode"]))
        item.setText(2, d["src"])
        item.setText(3, d["dst"])
        item.setToolTip(2, esc(d["src"]))
        item.setToolTip(3, esc(d["dst"]))

    def _edit_recurring(self, def_id: str) -> None:
        d = self._recurrent.get(def_id)
        if d is not None:
            TransferDialog(self.ctx, self, self, schedule=d, def_id=def_id).exec()

    def _load_recurring(self) -> None:
        path = _rec_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError, RecursionError):
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("definitions"), list):
            # file estraneo o corrotto: lo si mette da parte invece di
            # sovrascriverlo al primo salvataggio, poi si riparte da zero
            self._set_rec_warning(self._keep_corrupt(path))
            return
        for d in data["definitions"]:
            parsed = _parse_recurring(d)
            if parsed is not None:
                self._recurrent[parsed[0]] = parsed[1]
        if self._recurrent:
            self._rec_next_id = max(int(k.rsplit("-", 1)[-1])
                                    for k in self._recurrent) + 1
        for def_id, d in self._recurrent.items():
            self._new_rec_row(def_id, d)

    def _save_recurring(self) -> None:
        keys = ("mode", "src", "dst", "exclude", "interval", "backup_dir",
                "enabled", "last_start", "last_status", "last_error")
        data = {"next_id": self._rec_next_id,
                "definitions": [{"id": k, **{f: d[f] for f in keys}}
                                for k, d in self._recurrent.items()]}
        try:
            app_settings.write_private(
                _rec_path(), json.dumps(data, indent=2, ensure_ascii=False))
        except OSError as exc:
            self._rec_save_failed = True
            self._set_rec_warning(
                tr("⚠ programmazioni non salvate ({error})").format(error=exc))
        else:
            if self._rec_save_failed:   # il problema è passato: via l'avviso
                self._rec_save_failed = False
                self._set_rec_warning("")

    @staticmethod
    def _keep_corrupt(path: Path) -> str:
        """Rinomina un recurring.json illeggibile in .corrupt-<data>; dà l'avviso."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = path.with_name(f"{path.name}.corrupt-{stamp}")
        n = 1
        while dest.exists():
            n += 1
            dest = path.with_name(f"{path.name}.corrupt-{stamp}-{n}")
        try:
            os.replace(path, dest)
        except OSError as exc:
            return tr("⚠ programmazioni illeggibili ({error})").format(error=exc)
        return tr("⚠ programmazioni illeggibili: file conservato come {name}").format(
            name=dest.name)

    def _new_rec_row(self, def_id: str, d: dict) -> None:
        item = QtWidgets.QTreeWidgetItem()
        self._paint_rec_paths(item, d)
        item.setToolTip(4, tr("Programmazione: doppio clic per modificarla; "
                           "avvio, modifica, pausa e rimozione dai pulsanti "
                           "«⏰ Programmazione» o col tasto destro."))
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, 1000)
        bar.setFormat("%p%")
        item.setSizeHint(5, QtCore.QSize(0, 24))
        self.tree.addTopLevelItem(item)
        self.tree.setItemWidget(item, 5, bar)
        item.setData(0, _ROLE_REC, def_id)
        if d.get("backup_dir"):
            item.setData(0, _ROLE_BACKUP, d["backup_dir"])
        self._rec_item[def_id] = item
        self._rec_bars[def_id] = bar
        self._paint_rec_idle(def_id, d)

    def _paint_rec_idle(self, def_id: str, d: dict) -> None:
        item = self._rec_item.get(def_id)
        if item is None:
            return
        if d.get("starting"):
            item.setText(4, tr("… Avvio del giro"))
            item.setForeground(4, theme.color("blue"))
            return   # l'esito della chiamata ridipinge la riga
        enabled = d.get("enabled", True)
        if not enabled:
            stato = tr("⏸ In pausa")
        elif d.get("last_start") is None:
            stato = tr("⏰ Primo avvio tra poco…")
        else:
            left = max(0.0, d["last_start"] + d["interval"] - time.time())
            stato = tr("⏰ Prossimo giro tra {time}").format(time=fmt_eta(left))
        last = d.get("last_status")
        if last == "ok":
            stato += "  ·  " + tr("ultimo: ✓")
        elif last == "cancel":
            stato += "  ·  " + tr("ultimo: ■ annullato")
        elif last == "err":
            stato += "  ·  " + tr("ultimo: ✕ {error}").format(
                error=d.get("last_error", "")[:60])
        item.setText(0, "⏰")
        item.setData(0, _ROLE_JID, None)
        item.setText(4, stato)
        item.setForeground(4, theme.color("gray") if not enabled else theme.color("blue"))
        self._rec_bars[def_id].setValue(0)

    def _on_rec_tick(self) -> None:
        now = time.time()
        for def_id, d in self._recurrent.items():
            if d.get("current_jid") is not None or d.get("starting"):
                continue   # giro in corso (lo aggiorna lo snapshot) o in avvio
            self._paint_rec_idle(def_id, d)
            run_now = d.pop("run_now", False)   # «Avvia ora», anche se in pausa
            if not run_now:
                if not d.get("enabled", True):
                    continue
                if (d.get("last_start") is not None
                        and now - d["last_start"] < d["interval"]):
                    continue
            self._start_rec_run(def_id, d, now)
        # senza snapshot (rcd irraggiungibile) nessun altro riaccende i pulsanti
        self._update_rec_actions()

    def _start_rec_run(self, def_id: str, d: dict, now: float) -> None:
        """Avvia un giro ⏰ in un thread: con un rcd lento la chiamata può
        durare fino a 20 s, e nel timer della GUI bloccherebbe la finestra."""
        run = {"mode": d["mode"], "src": d["src"], "dst": d["dst"], "rec": def_id,
               "exclude": d.get("exclude") or [],
               "backup_dir": d.get("backup_dir") or "", "started": now}
        worker = CallWorker((def_id, run), self.ctx.api.start_transfer,
                            run["mode"], run["src"], run["dst"],
                            exclude=run["exclude"] or None,
                            backup_dir=run["backup_dir"] or None)
        worker.succeeded.connect(self._on_rec_started)
        worker.failed.connect(self._on_rec_start_failed)
        d["starting"] = True
        self._rec_starters[def_id] = worker
        self._paint_rec_idle(def_id, d)
        worker.start()

    def _release_rec_starter(self, def_id: str) -> None:
        worker = self._rec_starters.pop(def_id, None)
        if worker is not None:
            worker.wait()   # ha appena emesso l'esito: finisce subito

    def _on_rec_started(self, tag, jid) -> None:
        def_id, run = tag
        self._release_rec_starter(def_id)
        d = self._recurrent.get(def_id)
        if d is None:
            # programmazione rimossa durante l'avvio: il giro è partito lo
            # stesso, resta in coda come trasferimento normale
            run.pop("rec", None)
            run.pop("started", None)
            self._meta[jid] = run
            self.job_started.emit(jid)
            return
        d.pop("starting", None)
        d["current_jid"] = jid
        d["last_start"] = run.pop("started")
        self._meta[jid] = run
        self.job_started.emit(jid)   # registra il job nella watch-list
        self._rec_of_jid[jid] = def_id
        item = self._rec_item.get(def_id)
        if item is not None:
            item.setText(0, f"#{jid}")
            item.setData(0, _ROLE_JID, jid)
            item.setText(4, tr("… Preparazione"))
        self._save_recurring()
        self._update_files()

    def _on_rec_start_failed(self, tag, message: str) -> None:
        def_id, run = tag
        self._release_rec_starter(def_id)
        d = self._recurrent.get(def_id)
        if d is None:
            return
        d.pop("starting", None)
        d["last_start"] = run["started"]   # riprova al prossimo intervallo
        d["last_status"], d["last_error"] = "err", message
        self._paint_rec_idle(def_id, d)   # l'errore si vede subito sulla riga
        self._save_recurring()
        self._update_rec_actions()

    def _update_recurring(self, snap: dict) -> None:
        for jid, def_id in list(self._rec_of_jid.items()):
            d = self._recurrent.get(def_id)
            item = self._rec_item.get(def_id)
            if d is None or item is None:
                self._rec_of_jid.pop(jid, None)
                continue
            payload = (snap.get("jobs") or {}).get(jid)
            if not payload:
                missing = self._rec_missing.get(jid, 0) + 1
                self._rec_missing[jid] = missing
                if missing >= _LOST_AFTER:
                    self._rec_lost(jid, def_id, d, item)
                continue
            self._rec_missing.pop(jid, None)
            status = payload.get("status") or {}
            self._paint_state(item, self._rec_bars[def_id],
                              self._meta.get(jid, {}),
                              status, payload.get("stats") or {})
            item.setText(0, f"#{jid}")
            item.setData(0, _ROLE_JID, jid)
            if status.get("finished"):
                err = status.get("error") or ""
                if status.get("success"):
                    d["last_status"], d["last_error"] = "ok", ""
                elif "context canceled" in err:
                    d["last_status"], d["last_error"] = "cancel", ""
                else:
                    d["last_status"], d["last_error"] = "err", err
                d["current_jid"] = None
                self._paint_rec_paths(item, d)
                self._rec_of_jid.pop(jid, None)
                self._dismissed.add(jid)
                self.job_dismissed.emit(jid)
                self._save_recurring()
                ok = d["last_status"] == "ok"
                # percorsi del giro appena finito: la programmazione può
                # essere stata modificata nel frattempo
                run = self._meta.get(jid) or d
                text = (tr("Programmato {mode} completato: {src} → {dst}") if ok
                        else tr("Programmato {mode} annullato: {src} → {dst}")
                        if d["last_status"] == "cancel"
                        else tr("Programmato {mode} in errore: {src} → {dst}"))
                self.job_finished.emit(text.format(
                    mode=_mode(run.get("mode", ""), ""), src=run.get("src", "?"),
                    dst=run.get("dst", "?")), ok)

    def _rec_lost(self, jid: int, def_id: str, d: dict,
                  item: QtWidgets.QTreeWidgetItem) -> None:
        """Il job del giro non compare più: giro perso, il prossimo può partire."""
        self._rec_missing.pop(jid, None)
        self._rec_of_jid.pop(jid, None)
        d["current_jid"] = None
        d["last_status"] = "err"
        d["last_error"] = tr("giro perso: il job #{job} non risulta più nel demone "
                             "rclone").format(job=jid)
        self._paint_rec_paths(item, d)
        self._paint_rec_idle(def_id, d)
        self._dismissed.add(jid)
        self.job_dismissed.emit(jid)
        self._save_recurring()
        self._update_rec_actions()
        run = self._meta.get(jid) or d
        self.job_finished.emit(tr("Programmato {mode} in errore: {src} → {dst}").format(
            mode=_mode(run.get("mode", ""), ""), src=run.get("src", "?"),
            dst=run.get("dst", "?")), False)

    def _context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        def_id = item.data(0, _ROLE_REC)
        backup = item.data(0, _ROLE_BACKUP)
        is_rec = bool(def_id) and def_id in self._recurrent
        if not is_rec and not backup:
            return
        menu = QtWidgets.QMenu(self)
        act_run = act_edit = act_pause = act_del = None
        if is_rec:
            d = self._recurrent[def_id]
            act_run = menu.addAction(tr("▶ Avvia ora"))
            act_edit = menu.addAction(tr("✏ Modifica…"))
            act_pause = menu.addAction(tr("⏸ Metti in pausa") if d.get("enabled", True)
                                       else tr("▶ Riattiva"))
            menu.addSeparator()
            act_del = menu.addAction(tr("✕ Rimuovi programmazione"))
            menu.addSeparator()
        act_open = menu.addAction(tr("📂 Apri cestino")) if backup else None
        chosen = menu.exec(self.tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_open:
            self._open_trash(backup)
        elif is_rec:
            if chosen is act_edit:
                self._edit_recurring(def_id)
            elif chosen is act_run:
                self._run_now(def_id)
            elif chosen is act_pause:
                self._toggle_pause(def_id)
            elif chosen is act_del:
                self._remove_recurring(def_id)

    def _run_now(self, def_id: str) -> None:
        d = self._recurrent.get(def_id)
        if d is not None and d.get("current_jid") is None and not d.get("starting"):
            d["run_now"] = True   # parte al prossimo tick, anche se in pausa
            self._update_rec_actions()

    def _toggle_pause(self, def_id: str) -> None:
        d = self._recurrent.get(def_id)
        if d is None:
            return
        d["enabled"] = not d.get("enabled", True)
        if d.get("current_jid") is None:
            self._paint_rec_idle(def_id, d)
        self._save_recurring()
        self._update_rec_actions()

    def _selected_rec(self) -> str | None:
        """def_id della programmazione ⏰ selezionata, se c'è."""
        item = self.tree.currentItem()
        def_id = item.data(0, _ROLE_REC) if item is not None else None
        return def_id if def_id in self._recurrent else None

    def _update_rec_actions(self) -> None:
        """Pulsanti ⏰ della barra in base alla riga selezionata."""
        def_id = self._selected_rec()
        d = self._recurrent.get(def_id) if def_id else None
        for btn in (self.btn_edit, self.btn_pause, self.btn_unschedule):
            btn.setEnabled(d is not None)
        self.btn_run_now.setEnabled(d is not None and d.get("current_jid") is None
                                    and not d.get("run_now") and not d.get("starting"))
        paused = d is not None and not d.get("enabled", True)
        self.btn_pause.setText(tr("▶ Riattiva") if paused else tr("⏸ Metti in pausa"))

    def _on_run_now(self) -> None:
        def_id = self._selected_rec()
        if def_id:
            self._run_now(def_id)

    def _on_edit(self) -> None:
        def_id = self._selected_rec()
        if def_id:
            self._edit_recurring(def_id)

    def _on_pause(self) -> None:
        def_id = self._selected_rec()
        if def_id:
            self._toggle_pause(def_id)

    def _on_unschedule(self) -> None:
        def_id = self._selected_rec()
        if def_id:
            self._remove_recurring(def_id)

    def _on_double_click(self, item: QtWidgets.QTreeWidgetItem, _col: int) -> None:
        def_id = item.data(0, _ROLE_REC)
        if def_id and def_id in self._recurrent:
            self._edit_recurring(def_id)

    def _remove_recurring(self, def_id: str) -> None:
        d = self._recurrent.get(def_id) or {}
        running = d.get("current_jid") is not None or bool(d.get("starting"))
        text = tr("Rimuovere il giro automatico? I file già sincronizzati "
                  "restano dove sono.")
        if running:
            text += "\n\n" + tr("Il giro in corso continua come trasferimento "
                                 "normale nella coda: da lì si può annullare.")
        answer = QtWidgets.QMessageBox.question(
            self, tr("Rimuovere la programmazione?"), text,
            QtWidgets.QMessageBox.StandardButton.Yes
            | QtWidgets.QMessageBox.StandardButton.No)
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self._recurrent.pop(def_id, None)
        for jid in [j for j, dd in self._rec_of_jid.items() if dd == def_id]:
            # il giro in corso diventa un job normale: riga propria in coda,
            # annullabile e notificato alla fine (non resta orfano)
            self._rec_of_jid.pop(jid, None)
            self._meta.get(jid, {}).pop("rec", None)
        removed = self._rec_item.pop(def_id, None)
        if removed is not None:
            index = self.tree.indexOfTopLevelItem(removed)
            if index >= 0:
                self.tree.takeTopLevelItem(index)
        self._rec_bars.pop(def_id, None)
        self._save_recurring()
        if self._last is not None:
            self._update_tree(self._last)
        self._update_files()

    def _on_open_trash(self) -> None:
        item = self.tree.currentItem()
        backup = item.data(0, _ROLE_BACKUP) if item else None
        if backup:
            self._open_trash(backup)

    def _open_trash(self, backup_dir: str) -> None:
        TrashDialog(self.ctx, backup_dir, self).exec()

    # ------------------------------------------------------------------ file

    def refresh_colors(self) -> None:
        """Dopo un cambio di tema: i colori di stato già usati passano al tema nuovo."""
        remap = theme.remap_table()
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            name = item.foreground(4).color().name().lower()
            if name in remap:
                item.setForeground(4, QtGui.QColor(remap[name]))
        self._update_files()

    def _update_files(self) -> None:
        """Pannello «File in corso»: i file che rclone sta copiando o confrontando.

        rclone elenca solo i file in lavorazione in questo istante: copiati
        («transferring») o confrontati con la destinazione («checking»). Una
        sincronizzazione con poco da copiare passa quasi tutto il tempo a
        confrontare, e i file piccoli durano meno di un aggiornamento (1 s):
        per questo sopra l'elenco c'è sempre il riepilogo dei contatori.
        """
        self.files.clear()
        self._update_rec_actions()
        item = self.tree.currentItem()
        backup = item.data(0, _ROLE_BACKUP) if item else None
        self.btn_trash.setEnabled(bool(backup))
        if item is None:
            self.btn_stop.setEnabled(False)
            self.lbl_files.setText(tr("Seleziona un job nella coda per vedere "
                                      "i file su cui sta lavorando."))
            return
        jid = item.data(0, _ROLE_JID)
        if jid is None:
            self.btn_stop.setEnabled(False)
            if item.data(0, _ROLE_REC):
                self.lbl_files.setText(tr("Programmazione in attesa: i file "
                                          "compaiono qui durante un giro."))
            else:
                self.lbl_files.setText(tr("La prova a vuoto mostra solo il "
                                          "riepilogo finale, non i singoli file."))
            return
        payload = (self._last or {}).get("jobs", {}).get(jid) or {}
        finished = bool((payload.get("status") or {}).get("finished"))
        self.btn_stop.setEnabled(not finished)
        stats = payload.get("stats") or {}
        for tf in stats.get("transferring") or []:
            row = QtWidgets.QTreeWidgetItem([
                str(tf.get("name", "?")),
                f"{human_size(tf.get('bytes'))} ({tf.get('percentage', '?')}%)",
                human_size(tf.get("size")),
                human_speed(tf.get("speedAvg") or tf.get("speed")),
            ])
            self.files.addTopLevelItem(row)
        for name in stats.get("checking") or []:
            row = QtWidgets.QTreeWidgetItem([str(name), tr("confronto…"), "", ""])
            row.setForeground(1, theme.color("gray"))
            self.files.addTopLevelItem(row)
        self.lbl_files.setText(self._files_summary(payload, finished))

    def _files_summary(self, payload: dict, finished: bool) -> str:
        if not payload:
            return tr("In attesa dei primi dati da rclone…")
        stats = payload.get("stats") or {}
        text = tr("Copiati {done} di {total} file").format(
            done=stats.get("transfers") or 0,
            total=stats.get("totalTransfers") or 0)
        if stats.get("totalChecks") or stats.get("checks"):
            text += " · " + tr("confrontati {checked} di {to_check}").format(
                checked=stats.get("checks") or 0,
                to_check=stats.get("totalChecks") or 0)
        if stats.get("deletes"):
            text += " · " + tr("eliminati {count}").format(count=stats["deletes"])
        if stats.get("errors"):
            text += " · " + tr("errori {count}").format(count=stats["errors"])
        if finished:
            status = payload.get("status") or {}
            error = str(status.get("error") or "")
            if status.get("success"):
                head = tr("Job terminato.")
            elif "context canceled" in error:
                head = tr("Job annullato.")
            else:
                head = tr("Job terminato con errori.")
            return head + " " + text
        if not stats.get("transferring") and not stats.get("checking"):
            text += " · " + tr("nessun file in lavorazione in questo istante")
        return text

    # ---------------------------------------------------------------- azioni

    def _on_stop(self) -> None:
        item = self.tree.currentItem()
        if item is None:
            return
        jid = item.data(0, _ROLE_JID)
        if jid is None:
            return
        answer = QtWidgets.QMessageBox.question(
            self, tr("Annullare il trasferimento?"),
            tr("Annullare il job #{job}? I file già trasferiti restano dove sono.").format(
                job=jid),
            QtWidgets.QMessageBox.StandardButton.Yes
            | QtWidgets.QMessageBox.StandardButton.No)
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            self.ctx.api.stop_job(jid)
        except ApiError as exc:
            QtWidgets.QMessageBox.critical(self, tr("Annullamento fallito"), esc(exc))

    def _on_clear(self) -> None:
        for jid, (item, _bar) in list(self._rows.items()):
            payload = (self._last or {}).get("jobs", {}).get(jid) or {}
            finished = payload.get("status", {}).get("finished")
            dry_done = item.data(4, QtCore.Qt.ItemDataRole.UserRole) is True
            if finished or dry_done:
                index = self.tree.indexOfTopLevelItem(item)
                if index >= 0:
                    self.tree.takeTopLevelItem(index)
                del self._rows[jid]
                if isinstance(jid, int):   # le prove hanno chiavi «dry-N»
                    self._dismissed.add(jid)
                    self._meta.pop(jid, None)
                    self.job_dismissed.emit(jid)
        self._update_files()
