# Changelog

All notable changes to Clonaut are listed here. Versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.3] — 2026-12-01

### Added
- **Appearance setting**: *Settings → Appearance* offers System, Light and
  Dark. *System* (the default) follows the desktop's colour scheme, also
  when it changes while Clonaut is open (Qt 6.5 or newer); the choice
  applies at once, without a restart. Status colours in the queue and the
  status bar have a dark variant too.

### Fixed
- Checkboxes, spin box arrows and drop-down arrows are drawn by Clonaut, so
  they stay visible with the app's stylesheet: the spin box arrows were
  missing, and the default checkbox border is nearly invisible on a dark
  background.
- With a dark desktop palette, menus and dialogs not covered by the
  stylesheet no longer mix dark system colours with Clonaut's light ones:
  each theme sets the whole Qt palette.

## [0.5.2] — 2026-11-26

### Added
- **Update check.** Once a day Clonaut asks the GitHub releases API for the
  latest release (one anonymous request with a `Clonaut/<version>`
  User-Agent, nothing else is sent) and, when a newer version is out, shows
  a notice in the status bar (and once in the tray) with a link to the
  release notes and how to update for the way Clonaut is installed: apt for
  the `.deb`, the AUR helper for `clonaut`/`clonaut-git`, Gear Lever or
  AppImageUpdate for the AppImage. Clonaut never replaces its own files.
  The notice offers «Skip this version» and «Don't check again»; the check
  is on by default and can be turned off in *Settings* or with
  `CLONAUT_UPDATE_CHECK=0`. *Help → Check for updates…* checks on request.

### Fixed
- Saving *Settings* no longer drops values the dialog does not show.

## [0.5.1] — 2026-11-23

### Security
- Attach mode refuses a plain `http://` `--url` to another machine when a
  user is given, because HTTP Basic would send the rc user and password in
  clear text: use `https://` or an SSH tunnel to `127.0.0.1`, or
  `--insecure-http` on a trusted network. Malformed addresses are refused
  with a clear message.

### Changed
- Clonaut runs once per configuration folder: starting it again brings the
  open window to the front instead of opening a second instance, which would
  overwrite the other's settings and schedules and run each ⏰ schedule
  twice. This also gives a way back to a window hidden in a tray that the
  desktop does not show.
- Deleting a remote used by ⏰ schedules lists them in the confirmation.
- «Files in progress» says whether a finished job was cancelled or ended
  with errors, not just «Job finished».

### Fixed
- If the dry-run rclone daemon dies, the next dry run starts a new one
  instead of failing until Clonaut is restarted.
- Polling thread: finished jobs beyond the 200 most recent are dropped from
  memory too (with schedules running for weeks they grew without limit),
  while running jobs are always kept; a failed read of a job's final
  statistics is retried (up to 3 times) instead of leaving stale numbers;
  a job removed from the queue while being read no longer comes back into
  the caches.
- Paths and descriptions containing `<` are shown as text, not as markup, in
  the status bar, the About box, the trash viewer and the settings.
- A safety trash typed as `~/…` is expanded (rclone would have created a
  folder literally named `~`), also when opening it from the trash viewer.
- The dry-run backend finds rclone through the path set in *Settings* when it
  was missing at startup.
- Editing a schedule whose interval was set by hand in `recurring.json` and
  cannot be shown exactly (e.g. 100000 s) no longer turns it into 999 minutes.
- An unexpected speed value from rclone no longer breaks the files panel.
- Starting the local rclone daemon: the parent-death signal no longer loads
  a library between fork and exec (a possible deadlock with threads), a
  daemon that ignores termination no longer makes quitting fail, and the
  ownership check of the listening socket is retried briefly.
- Packaging: a maintainer name containing `&`, `|` or `\` no longer corrupts
  the `.deb` metadata; the AUR container test stops on a failed `makepkg`
  instead of hiding it; `requirements.txt` installs `PySide6-Essentials` like
  the `pyside6` extra; the English catalog has a complete header
  (`msgfmt -c` is clean).
- A slow or stuck rclone daemon no longer freezes the window when a scheduled
  run starts: the call runs in a background thread (it could block for up to
  20 s), the ⏰ row shows «Starting the run» meanwhile, and a schedule removed
  while starting keeps its run in the queue as a normal transfer.
- The safety trash viewer lists and empties the trash in a background thread
  (up to 60 and 120 s on a slow remote): the window stays responsive and can
  be closed, and the buttons are disabled while an operation is running.

## [0.5.0] — 2026-11-20

### Added
- Transfers tab: a «⏰ Schedule» button row (Run now, Edit, Pause/Resume,
  Remove schedule) acting on the selected scheduled row, besides the
  right-click menu.

### Fixed
- «Files in progress» stayed empty while a job was only comparing files
  (typical of a sync with little to copy): it now lists the files being
  compared too, with a summary of copied/compared files above the list.
  Such jobs show «Comparing files» instead of «Preparing».
- The rclone daemon no longer inherits `RCLONE_DRY_RUN` from the environment:
  with that variable set, every transfer finished as «Done» without writing
  anything.
- Removing a schedule while one of its runs is in progress no longer hides
  that run: it stays in the queue as a normal transfer that can be cancelled
  and is notified when it ends.
- The end-of-run notification of a schedule edited during a run now shows the
  paths of the run that actually happened.
- `settings.json` and `recurring.json` are written atomically (temporary file,
  fsync, rename): a crash or a full disk no longer leaves them truncated.
  A failed save of the schedules now shows a warning on the «⏰ Schedule» row
  instead of being ignored, and an unreadable `recurring.json` is
  kept as `recurring.json.corrupt-<timestamp>` instead of being overwritten.
- Quitting no longer waits up to 20 s per call or risks a crash: the polling
  thread uses a short timeout (5 s), stops between one job and the next, and
  a thread still inside an rc call is kept alive until it ends instead of
  being destroyed while running. Dry-run threads are also released only once
  they have really finished.
- A schedule whose run disappears from the daemon (for example after an rcd
  restart) no longer stays «running» forever: after about 20 s without the
  job the run is marked as failed with a clear message and the next run can
  start.
- Boolean settings written as text in `settings.json` are read correctly:
  `"false"`, `"no"` and `"0"` used to count as true. Unknown values fall
  back to the default.
- New remote dialog: typing a type or an alias such as «nextcloud» in the
  «Type» box now rebuilds the form for it (before, only picking an entry from
  the list did, and a typed name silently kept the previous type). An unknown
  type is refused with a message.
- Building from source requires setuptools 77 or newer, the first version
  that accepts the SPDX `license = "GPL-3.0-only"` field (PEP 639); older
  versions failed with an unclear error.

## [0.4.1] — 2026-11-10

### Security
Fixes from a white-box penetration test (Strix):
- Attach mode: the rc password is read from `CLONAUT_RC_PASS` or asked in the
  terminal. `--password` still works but prints a warning, because every user
  on the machine can read command-line arguments with `ps`.
- The local rclone rcd is trusted only if the listening socket belongs to the
  process Clonaut started: another local process can no longer grab the port
  and pose as the daemon. With a random port, startup retries on a new port.
- Error messages and paths coming from rclone are never rendered as HTML in
  dialogs and tooltips, so a remote cannot inject links or images.
- `settings.json`, `recurring.json` and the rcd logs are created readable by
  the owner only (0600); files from older versions are fixed on next write.
- A damaged `recurring.json` no longer prevents startup: invalid entries are
  skipped and values are checked when the file is loaded.
- Calls to the local rcd ignore proxy settings and `~/.netrc` from the
  environment; the pip dependency floor is now `requests>=2.33`.

### Changed
- The release workflow also builds the AUR package in a clean Arch container
  from the signed GitHub tag. The AUR itself is updated from the maintainer's
  machine with `scripts/aur-release.sh`, which verifies the tag, takes both
  PKGBUILDs from the tagged content and checks that the Arch build passed:
  the AUR SSH key gives access to the whole account, so it is not kept in CI.

## [0.4.0] — 2026-11-09

### Added
- **English user interface.** Clonaut follows the system language (Italian
  when the system is in Italian, English otherwise); *File → Settings…* has a
  new *Language* option and `CLONAUT_LANG=en|it` overrides both. Qt's own
  buttons and dialogs follow too. Translations are gettext `.po` catalogs in
  `clonaut/locale/`, read directly (no build step); `scripts/update-po.py`
  extracts the texts and lists what is left to translate.
- Standard Python packaging (`pyproject.toml`): `pip install .` provides the
  `clonaut` command; `python -m clonaut` works too.
- AppStream metadata (`io.github.gradia64.Clonaut.metainfo.xml`) and PNG icons
  (48–256 px) next to the SVG.
- **Choose which rclone to use**: `CLONAUT_RCLONE` environment variable, a new
  *rclone program* field in *Settings*, `PATH`, or a copy
  bundled with the AppImage — in this order. The About dialog shows the path.
- AUR packages `clonaut` (from the release tag) and `clonaut-git`, tested in
  a clean Arch container (`packaging/aur/test-in-docker.sh`).
- **AppImage** for x86_64 and aarch64 (`build-appimage.sh`): portable Python,
  PyQt6 trimmed to what Clonaut uses, the official rclone 1.76.0 as a
  fallback, static type2 runtime (no FUSE needed), update information and
  `.zsync` for Gear Lever / AppImageUpdate. Every download is pinned by
  SHA-256; x86_64 tested on Debian 12, Ubuntu 22.04/24.04, Fedora 45, Arch
  and openSUSE Tumbleweed, aarch64 on Debian 13, Ubuntu 24.04, Fedora 45 and
  openSUSE Tumbleweed (`packaging/appimage/test-distros.sh`).
- **Signed release tags** with the Clonaut release key
  (`packaging/clonaut-release-key.asc`); `scripts/verify-tag.sh` checks them
  and the AUR package verifies the tag before building.
- **GitHub Actions**: CI on every push and pull request (tests with Python
  3.10–3.14 and both Qt bindings, AppStream and desktop-file validation,
  `.deb` with lintian, shellcheck); release workflow on signed `v*` tags that
  builds and tests the `.deb` and both AppImages and attaches them with
  `SHA256SUMS` and build-provenance attestations
  (`gh attestation verify <file> -R gradia64/Clonaut`).
- `CLONAUT_QT=pyqt6|pyside6` picks the Qt binding.
- Automated test suite (pytest, Qt offscreen, real rclone), passing with both
  Qt bindings on rclone 1.75.2 and 1.76.0.

### Changed
- README and AppStream screenshots show the English interface (the Italian
  README keeps Italian ones), and the English README uses the English menu
  and button names.
- Desktop ID is now `io.github.gradia64.Clonaut` (`.desktop` file and icon
  name); menu shortcuts to the old `clonaut.desktop` are recreated.
- Startup code moved from `main.py` to `clonaut/app.py`; `main.py` and
  `run.sh` still work.
- If rclone is missing, the error lists every place that was checked.
- If no Qt binding can be imported, the error shows the real reason for each
  binding (often a missing system library).

### Fixed
- **Scheduled transfers stopped running after the window was closed.** With
  *Close to tray* off, the close button stopped the rclone daemon, but on KDE
  the tray icon kept the app running without it: ⏰ schedules never started
  again and *Run now* failed silently. Closing now really quits the app.
- When the rclone daemon does not respond, transfers and schedules show the
  error ("rclone rcd is not responding…") instead of failing silently.
- Possible crash with PySide6 6.12.0 when Python's garbage collector ran in a
  background thread: it now runs only in the GUI thread.

## [0.3.1] — 2026-11-08

First public release.

### Added
- **Edit scheduled transfers** (⏰): right-click → *Modifica…*, or double-click
  the row. Paths, mode, exclusions, trash and interval can be changed; a run in
  progress keeps its settings and the changes apply from the next run.
- **Help → About Clonaut** (*Aiuto → Informazioni su Clonaut*) with the versions
  of Clonaut, rclone, Qt and Python and the app's data folder; *About Qt* too.
- The window title shows the version (e.g. "Clonaut 0.3.1").
- Long intervals are shown in days ("1g 23h" instead of "47h 59m").

### Fixed
- **Tray icon:** a single left click now brings the window to the front, or
  hides it when it is already in front. Before, only the right-click menu
  could restore it.
- The status bar showed the rclone version as "vv1.75.2".
- Dry-run rows in the queue did not show mode, source and destination.
- New-remote form: labels from the previously selected type could stay on
  screen, and long drop-downs caused horizontal scrolling.
- New-transfer dialog: long texts were cut off.

### Changed
- README in English, with the Italian version in `README.it.md`.
- English package description and desktop entry (Italian translations kept).

## [0.3.0] — 2026-11-08

### Changed
- Renamed from "GUI rclone" (`gui-rclone`) to **Clonaut** (`clonaut`). The new
  package replaces the old one, and settings and schedules are migrated from
  `~/.config/rclone-gui/` on first launch.

### Fixed
- The `.deb` failed to start with PyQt6, its declared Qt dependency.
- Ticking "Cestino" (safety trash) in the new-transfer dialog raised an error.
- "Rimuovi completati" (clear finished) rows came back after one second.
- Every run of a scheduled transfer left a duplicate row in the queue.
- Daemon credentials were visible to other users through `ps`; they are now
  passed through the environment.
- New-remote form: example values could not be overridden (e.g. a custom S3
  endpoint), and backends repeating an option (Koofr) lost values.
- Clean exit from the tray and while a dry run is in progress; "run now" works
  on paused schedules; a corrupted `recurring.json` no longer blocks startup.

### Added
- Dry runs report how many files would be deleted.
- Old daemon logs are removed after 7 days.

## 0.2.0 — 2026-11-08

First packaged version (as "GUI rclone"), never published on its own: its
code is in the 0.3.0 commit.

[Unreleased]: https://github.com/gradia64/Clonaut/compare/v0.5.3...HEAD
[0.5.3]: https://github.com/gradia64/Clonaut/releases/tag/v0.5.3
[0.5.2]: https://github.com/gradia64/Clonaut/releases/tag/v0.5.2
[0.5.1]: https://github.com/gradia64/Clonaut/releases/tag/v0.5.1
[0.5.0]: https://github.com/gradia64/Clonaut/releases/tag/v0.5.0
[0.4.1]: https://github.com/gradia64/Clonaut/releases/tag/v0.4.1
[0.4.0]: https://github.com/gradia64/Clonaut/releases/tag/v0.4.0
[0.3.1]: https://github.com/gradia64/Clonaut/releases/tag/v0.3.1
[0.3.0]: https://github.com/gradia64/Clonaut/commit/5f69e4a
