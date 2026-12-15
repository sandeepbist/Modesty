# Modesty

A Quickshell desktop for Arch Linux and Hyprland. The island expands into a dock
with workspaces, media, and active timers. Modesty also provides an app launcher,
wallpaper and theme pickers, and Luma search and assistant.

**[Install](#install) · [Shortcuts](#shortcuts) · [Screenshots and demos](#screenshots-and-demos) ·
[AI Accounts](#ai-accounts-in-t3-code) · [Update](#update) · [Uninstall](#uninstall-and-restore) ·
[Get help](https://github.com/sandeepbist/Modesty/issues/new/choose)**

[![Modesty theme picker with an expanded Alpine Dusk preview and palette swatches](assets/showcase/hero.webp)](#screenshots-and-demos)

## Install

Start on **x86_64 Arch Linux** with working graphics drivers, internet access, and
a desktop user account with sudo. Check the [supported runtime versions](#supported-runtime-versions)
before installing.

```sh
sudo pacman -Syu --needed git
git clone https://github.com/sandeepbist/Modesty.git ~/App/Modesty
cd ~/App/Modesty
./install.sh
```

Run the installer as your desktop user. It lists proposed changes, asks before
applying them, and backs up files it replaces. Approval defaults to **No**. You
can keep your current wallpaper and skip optional apps, plugins, and voice input.

After installation, select **Hyprland** in your login manager or run
`start-hyprland` from a TTY. Keep the checkout at the same path because startup
and shortcuts use it.

<details>
<summary>Install previews, backups and path requirements</summary>

- Use `--dry-run` to preview changes without writing anything: `./install.sh --dry-run`.
- Existing files are backed up before replacement. Package installation uses a
  full Arch update; AUR apps and local voice are separate choices.
- Declining or cancelling stops that step. Earlier approved package, service and
  model changes are retained; file rollback only restores configs.
- `--non-interactive` explicitly approves all saved configs, but refuses missing
  dependencies, disabled services and Qt repairs instead of fixing them silently.
- Home and checkout paths may use letters, numbers, `/`, `_`, `.`, `@`, `+` and `-`; whitespace and shell/Lua metacharacters are refused before installation. This profile uses
  `~/.config`; unset `XDG_CONFIG_HOME` before installing.
- Destination parent directories must be real directories, not symlinks. The
  installer refuses redirected paths before replacing files.
- The profile uses Hyprland's Lua configuration. Set monitor arrangement, scale,
  brightness permissions and suspend/hibernate support for your hardware.
- Firefox, Pavucontrol and Adwaita cursors are defaults; installed Zen and
  Pwvucontrol take priority.
- Spotify needs a separate installation and first launch before
  `spicetify backup apply`.

</details>

<details>
<summary>Optional cursor effects and window overview</summary>

- The installer asks separately about
  [dynamic cursor effects](https://github.com/VirtCode/hypr-dynamic-cursors) and
  [window overview](https://github.com/yayuuu/hyprland-scroll-overview). It builds
  and enables selected plugins through `hyprpm`, with Modesty's settings.
- On a fresh TTY install, setup finishes after your first Hyprland login. A
  terminal opens automatically; enter your sudo password if requested.
- The terminal lists selected repositories and asks before building, enabling or
  reloading plugins. Declining keeps the selection pending.
- Plugin compatibility depends on upstream. Both plugins are optional; a failed
  upstream build leaves the desktop usable. Run `hyprpm update` after compositor
  updates.

Retry setup from the checkout after checking Hyprland compatibility:

```sh
python3 install.py --finish-plugins
```

</details>

<details>
<summary>Optional local voice: installation and privacy</summary>

Choose voice during installation, or open **Settings → Luma → Voice → Install
local voice**. The panel also offers repair/retry. Terminal setup uses the same
installer:

```sh
python3 install.py --install-voice
```

- Setup downloads and verifies Moonshine Small English and installs an isolated
  CPU runtime. Models and the Python environment stay outside the checkout.
- Hold **Ctrl + backtick** to speak to Luma; release to submit. Transcription runs
  locally and needs no API key.
- Voice loads on demand; Settings can keep it ready.
- **AI answers use your configured cloud provider.** Submitted speech becomes
  text sent to that provider, together with enabled context and tool results.
  Local speech recognition does not make the assistant itself local.
- Application launching, calculations and local search work without an AI key.

</details>

## Shortcuts

| Input | Action |
| --- | --- |
| Album-art pill | Media controls |
| Hold album art | Play or pause |
| Drag album art left or right | Next or previous track |
| Clock pill | Clock and calendar |
| Hold the clock | Switch between island pills and the dock |
| Status pill | Control center |
| Hold the status pill | Sound settings |
| Super + Alt + D | Switch between island pills and the dock |
| Tap Super | Application launcher |
| Super + Space | Luma search and assistant |
| Super + comma | Settings |
| Super + Alt + comma | Themes |
| Super + Alt + semicolon | Wallpapers |
| Super + Escape | Power menu |
| Super + Alt + N | Quick Notes |
| Super + Alt + A | AI Accounts |
| Super + L | Lock screen |
| Escape / outside click | Dismiss the current panel |

Change shortcuts in **Settings**. Press **Ctrl + F** there to find a control.

### Codex accounts

Press **Super + Alt + A** (default) and click an available account row to switch.
No T3 Code restart is needed. A click during quota refresh takes effect when
the check finishes. The panel shows remaining 5-hour and weekly quota, reset
times, and available reset credits. Quota reading requires Node.js 22 or newer
and Codex CLI. It also works when T3 Code is closed.

To add accounts, open T3 Code and install its CLI. **Add account** opens
ChatGPT sign-in in your browser. Each account keeps its own login. Codex stores
SQLite databases in the shared home so compatible threads can continue and
new databases do not conflict with T3 Code's links. See
[T3 Code's multi-account guide](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-codex.md#use-multiple-accounts).

For the standalone Codex install at `~/.local/bin/codex`, run
`scripts/modesty-codex --install` once from the Modesty checkout. New `codex`
terminal sessions follow the confirmed selection. Existing sessions keep their
original login. An explicit `CODEX_HOME` takes precedence. If a CLI update restores
the original symlink, the next manual switch reconnects the saved installation.

Selecting a row changes the T3 Code default and moves compatible active threads
once they are idle. Settled and snoozed threads keep their account. When T3 Code
is closed, its switch applies when the backend starts. Use **Switch one thread**
to choose a single thread. The play button resumes a quota-stopped thread using
its confirmed account. Existing threads keep their model and options. Project
defaults still apply to new threads.

**Autopilot** is off by default. When enabled, it checks quotas while Modesty and
T3 Code run, even with the panel closed. Set **Switch at** to the percentage used.
Autopilot chooses the compatible account with the most remaining quota for the
default model and waits for a fresh reading if all eligible accounts are at the limit.

<details>
<summary>Luma permissions and supported agent integrations</summary>

- Configure an optional provider key in Settings. Desktop access defaults to
  **Review**, and knowledge folders start empty. Every generic command asks for
  confirmation in Review mode.
- Full access allows broader automatic actions; enable it deliberately. Read
  [security and privacy](.github/SECURITY.md) before enabling AI context/tools.
- With screen-sharing privacy enabled, Luma has a page-scan icon beside Send.
  Click it to send the active application's visible image and supported exposed
  document text to your configured AI provider. The draft stays intact and serves
  as the instruction. Current-window permission and private interaction must be
  available. Luma shows the actual capture scope. Unsupported document access
  falls back to the visible window. Unloaded content and offscreen images may be
  missing. This does not guarantee that websites or monitoring tools cannot
  detect accessibility access or other system activity.
- The island shows T3 Code activity from task status metadata. Standalone CLI
  task tracking is not supported.

</details>

<details>
<summary>Notes, reminders, and desktop actions</summary>

Open **Notes** from the control center or its shortcut. Use **Library** to search
notes and open Archive or Trash. The note menu has pin, archive, trash, and
Markdown export actions. Closing the panel keeps your draft and cursor. Wait for
**Saved** before ending the session.

Create reminders from the clock's calendar. Reminders can run once or repeat
daily, weekly, on weekdays, or monthly. Luma accepts typed and spoken requests
for notes, reminders, media, recording, and supported desktop controls. It asks
when a note or time is ambiguous. Note edits check the saved revision so
unsaved edits stay intact. Passwords, pairing, and administrator prompts stay
in their native panels.

</details>

## Update

[Releases](https://github.com/sandeepbist/Modesty/releases) · [Changelog](CHANGELOG.md)

Open **Settings → System → Updates** from an official Git checkout on `main`.

1. Choose **Check for updates**.
2. Choose **Download** to validate the new revision on your machine.
3. Choose **Install and reload**.

The updater requires passing Checks and CodeQL runs for the exact revision.
It rechecks those results before installation. **Roll back** restores the
revision saved before the last update.

**Reload shell** validates and restarts the current checkout. It also works on
development branches. If Hyprland is newer than the tested update range, Settings
shows a compatibility notice. Reload can still proceed if startup checks pass.

Release archives are installation snapshots. To use Settings updates, install
from the Git checkout.

<details>
<summary>Update requirements and what stays unchanged</summary>

| Requirement | Details |
| --- | --- |
| Checkout | Clean `main` branch with the official origin |
| Local changes | Edits, untracked files, diverged history and forks need manual updates; conflicting ignored files also block installation |
| Session | Finish voice input, assistant work and recording first; reload is refused while the desktop is locked |
| Free space | At least 256 MiB on both checkout and state filesystems; larger downloads can require more |

- Updates preserve installed configs, packages, plugins, keys and model files.
  They do not apply new `setup/` defaults or install dependencies.
- For new configs or packages, review changes and rerun the installer separately.
  It skips identical files and backs up replacements, including customized configs.
- Update Arch separately with a full system upgrade. Rebuild your installed AUR
  Quickshell variant when Qt changes; run `hyprpm update` after compositor updates.
- Do not remove a pacman lock to bypass an active package transaction.

If your installation predates the Updates page, review local edits, then update
the checkout on `main`.

```sh
git pull --ff-only
python3 scripts/session-control.py restart
```

If an update needs new configs or dependencies, review and run `./install.sh`
before restarting.

</details>

### Supported runtime versions

The installer and automatic updates use these ranges.

| Runtime | Supported versions |
| --- | --- |
| Hyprland | 0.56.x |
| Quickshell | 0.3.1 or newer within 0.3.x |
| Package variants | Stable and `-git`, checked by actual runtime version; variants are not changed |

<details>
<summary>Quickshell and Qt compatibility</summary>

- Requirements live in [`runtime-requirements.json`](runtime-requirements.json).
  Missing dependencies, mixed Qt major/minor versions, Quickshell Qt warnings and
  a compositor that differs from the installed binary block installation.
- New minor releases need a reviewed compatibility range. These checks do not
  guarantee every driver or plugin works.
- If Quickshell was built against a different Qt version, the interactive
  installer offers an optional rebuild before applying configs. It preserves
  `quickshell` or `quickshell-git`, builds as your normal user and uses sudo only
  for package dependencies and installation.
- Compilation may take several minutes and needs at least 3 GiB free in the
  temporary filesystem. It defaults to two jobs unless you set
  `CMAKE_BUILD_PARALLEL_LEVEL`.
- Stable 0.3.1-1 needs a checksummed
  [upstream Qt 6.12 fix](https://github.com/quickshell-mirror/quickshell/commit/5d5d49873fe8cf1f99ddfd5006ceb2057c5c9b13),
  which the repair backports without switching to the development package.
- Declining repair or using `--non-interactive` stops before replacing configs.
  OTA never performs this rebuild; rerun the interactive installer to repair Qt.

</details>

<details>
<summary>Interrupted update or unavailable Settings panel</summary>

Run from the checkout:

```sh
python3 scripts/updates.py status
python3 scripts/updates.py rollback
```

Rollback requires the saved revision, a clean checkout and a compatible runtime.
It does not undo a separate system upgrade or installer run.

</details>

## Screenshots and demos

| Dock and control center | Themes and wallpapers |
| --- | --- |
| [![Dock above the control center, with media and a focus timer](assets/showcase/dock.webp)](assets/showcase/dock.mp4) | [![Wallpaper carousel with a centered mountain preview and dimmed side cards](assets/showcase/wallpapers.webp)](assets/showcase/appearance.mp4) |
| [Watch the pills become a dock](assets/showcase/dock.mp4) · 9 seconds | [Watch palette changes and wallpaper browsing](assets/showcase/appearance.mp4) · 12 seconds |

| Modern lock screen and power menu | Theme settings |
| --- | --- |
| [![Translucent lock clock over a mountain wallpaper](assets/showcase/lock.webp)](assets/showcase/lock-power.mp4) | ![Settings page for creating and managing themes](assets/showcase/settings.webp) |
| [Watch the lock transition and a cancelled reboot hold](assets/showcase/lock-power.mp4) · 9 seconds | Save palettes from wallpapers or generated color schemes. |

Recorded from Modesty's native preview with sample media and devices. [Wallpaper photography credits](THIRD_PARTY.md#showcase-photography).

## Customize

Choose **Wallpaper colors** in the theme picker to follow the current wallpaper.
Use **Settings → Personalization → Themes** to create and edit saved palettes.
**Palette folders** can recolor Adwaita and Papirus folder icons. Disabling it
restores the original icon theme.

Choose the **Modern** or **Legacy** layout in **Settings → System → Lock screen & profile**.
Adjust animations in **Settings → Personalization → Motion**.

| Location | Purpose |
| --- | --- |
| `$XDG_STATE_HOME/modesty` (normally `~/.local/state/modesty`) | User preferences |
| `~/.config/modesty/desktop/hypr-vars.lua` | Apps and shortcuts |
| `setup/` | Installation templates |

<details>
<summary>Optional Kitty cursor trail</summary>

The interactive installer can add a separate Kitty profile. It keeps your normal
terminal, shortcuts, and Kitty configuration. If Kitty is missing, package
installation requires separate approval for a full Arch upgrade.

To add the profile later, run `python3 install.py --install-terminal-effects`.
After setup, run `modesty-terminal` in Fish or choose **Open animated terminal**
under **Settings → Terminal**. **Native cursor trail** applies to new Modesty
Kitty windows. Uninstall backs up your changes and restores the original files.

</details>

## Uninstall and restore

Preview removal, then confirm it interactively:

```sh
./install.sh --uninstall --dry-run
./install.sh --uninstall
```

Uninstall backs up current installed files, including later edits, restores the
first recorded originals and removes files Modesty originally created. It stops
the running shell after safety checks. Finish assistant work, voice input and
recording first; **log out before using the restored desktop**.

Unrelated files, packages, accounts, keys, conversations, model caches and the
checkout remain in place.

<details>
<summary>Receipts, backups, interrupted installs and older setups</summary>

| Record | Location |
| --- | --- |
| Installation receipt | `~/.local/state/modesty-install/receipt.json` |
| Backups | `~/.local/state/modesty-install-backups/<timestamp>/`, or your custom state directory |

The installer records files it replaces in the receipt. Keep backups until you
have checked the restored files.

**Interrupted file transaction:** further changes are blocked. Preview recovery
with `./install.sh --recover-install --dry-run`, then run
`./install.sh --recover-install`. Recovery previews affected files, asks for
approval and backs up surviving files first.

**Older installation with no receipt:** review
`./install.sh --adopt-existing --dry-run`, then use `./install.sh --adopt-existing`
to record exact template matches. Customized files are excluded. Original contents
are unknown, so uninstall backs up and removes adopted files; restore pre-Modesty
configs from older backups manually. Adoption cannot reconstruct missing originals.

**Existing Caelestia Lua setup:** `./launch.sh --switch` performs a reversible
shell handoff; `./launch.sh --restore` restores it when its backup exists.
A fresh installation does not require Caelestia.

</details>

## Troubleshooting

| Problem | Try this |
| --- | --- |
| Shell did not start | From the checkout, run `quickshell ipc -p "$PWD/shell.qml" call island health`. If no instance exists, run `python3 scripts/session-control.py restart` and keep its error output |
| Plugin failed to build | Check Hyprland compatibility, then retry `python3 install.py --finish-plugins` |
| Voice is missing | Use Install/Repair under Settings → Luma → Voice |
| Updates page is missing | Follow the manual steps under [Update](#update) |
| External monitor has no brightness slider | Brightness controls require a supported backlight device |

To [report a problem](https://github.com/sandeepbist/Modesty/issues/new/choose),
include the steps, error, and package versions. Remove keys and personal data
from logs and screenshots.

<details>
<summary>Optional AMD shell memory reduction</summary>

The main-shell startup has an opt-in optimization for a verified AMD Mesa
Wayland device. It avoids loading unused EGL vendors inside Quickshell. It
does not change animations, shaders, or the GPU environment passed to apps.
Other desktops keep normal startup by default.

From a working desktop session, enable it locally and restart:

```sh
python3 scripts/shell_renderer.py --enable
python3 scripts/session-control.py restart
```

The selection is saved in local state, outside the dotfiles. Each startup checks
the saved device against normal and Mesa EGL initialization. Changed devices,
explicit GPU or plugin choices, preload libraries, reconnect mode, unavailable
drivers, and missing compiler support keep normal startup. The helper builds
once with the installed C compiler and stays in the user's cache. This applies
only to main-shell startup through `session-control.py`, not direct or preview
launches. It does not promise a higher frame rate.

To return to normal startup:

```sh
python3 scripts/shell_renderer.py --disable
python3 scripts/session-control.py restart
```

</details>

## Contribute

Follow the [contribution guide](.github/CONTRIBUTING.md) to submit a fix or
propose a feature. Maintainers can find the [CI and release checklist](.github/MAINTAINING.md)
in the repository.

<details>
<summary>Checks to run and source layout</summary>

Run offline checks before submitting code:

```sh
python3 tests/check.py
```

- Checks need desktop dependencies, Node.js and Lua. They cover real Git update and
  rollback transactions, installer backups and recovery, template isolation,
  backend behavior, isolated D-Bus services, security boundaries and QML loading.
- Live input/hardware checks require explicit `--live` and are not part of this
  command. QML loading checks do not replace visual review.

With required packages and services already installed, run the real CLI as a
normal user in a disposable home and source copy:

```sh
python3 tests/installer-cli.py --isolated-home
```

This check does not install packages, start a desktop or change your real home.
It checks dry-run, install, repeat install and uninstall, including preservation
of original files, edits, keys and model data.

| Directory | Responsibility |
| --- | --- |
| `services/` | Shared state |
| `modules/` | UI |
| `components/` and `theme/` | Shared visuals |
| `scripts/` | System integration |
| `setup/` | Portable installation defaults |

Research, private notes and disposable outputs stay out of the public source tree.

</details>

## License and credits

Modesty code and adapted configs use [GPL-3.0](LICENSE). Hyprland configs are
adapted from [Caelestia](https://github.com/caelestia-dots/caelestia). Fonts,
icons, vendored code and third-party images retain their own terms; see
[third-party notices](THIRD_PARTY.md).
