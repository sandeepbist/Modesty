# Modesty

A Quickshell desktop for **Arch Linux and Hyprland**. Hold the clock to turn
three small pills into a dock. Switch workspaces, change tracks, check a timer
or open the control center without leaving your current window.

**[Install](#install) · [Visual tour](SHOWCASE.md) · [Shortcuts](#shortcuts) ·
[AI Accounts](#codex-accounts) · [Update](#update) · [Uninstall](#uninstall-and-restore) ·
[Get help](https://github.com/sandeepbist/Modesty/issues/new/choose)**

<a href="SHOWCASE.md">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="assets/showcase/controls.webp">
    <img src="assets/showcase/motion/dock.webp" alt="The island expands into a dock, starts a focus timer and opens the control center" width="840">
  </picture>
</a>

[**Watch the desktop tour**](SHOWCASE.md) · [Workspace overview](SHOWCASE.md#desktop) ·
[Luma and voice](SHOWCASE.md#luma) · [All 25 settings pages](SHOWCASE.md#settings)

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

Run the installer as your desktop user. **Enter** selects the six starred
groups. To customize, type names or numbers separated by commas or spaces.
Type `q` to cancel. Review the proposed changes before approving them.

```sh
./install.sh --list-features
./install.sh --features fonts,wallpapers --dry-run
./install.sh --features desktop,shell,apps,fonts
./install.sh --features default,openai-live,window-control
```

| Selection | What it installs |
| --- | --- |
| `default` | `desktop`, `shell`, `apps`, `wallpapers`, `spotify` and `fonts` |
| `desktop`, `shell` | Hyprland startup and shortcuts, or Modesty settings and themes. Both require the desktop runtime. |
| `apps`, `terminal-effects` | App configs, or a separate animated Kitty profile |
| `wallpapers`, `fonts`, `spotify` | Bundled artwork, fonts or Spicetify theme files |
| `local-voice`, `openai-live`, `gemini-live`, `window-control` | Individual Luma runtimes and tools. Set up keys and permissions in **Settings → Luma → Voice**. |
| `dynamic-cursors`, `scrolloverview` | Optional Hyprland plugins |
| `discord`, `obsidian`, `ocr` | Individual Arch packages for apps or English text recognition |
| `spotify-app`, `zen`, `pwvucontrol`, `extra-fonts` | Optional AUR packages |

Rerun with just the features you want to add. Skipped groups stay in place.
Omit `wallpapers` to keep your current wallpaper and its palette. For example,
`./install.sh --features openai-live` adds the WebRTC runtime without replacing
your settings or starting a paid session.

After installing the desktop, select **Hyprland** in your login manager or run
`start-hyprland` from a TTY. Keep the checkout at the same path because startup
and shortcuts use it.

<details>
<summary>Install previews, backups and path requirements</summary>

- Use `--dry-run` to preview the named features. With no selection it previews the default desktop.
- Existing files are backed up before replacement. Package installation uses a
  full Arch update; AUR apps and local voice are separate choices.
- Declining or cancelling stops that step. Earlier approved package, service and
  model changes are retained; file rollback only restores configs.
- `--non-interactive` approves only the named file groups or the six defaults
  if none are named. It refuses optional setup, missing dependencies, disabled
  required services and Qt repairs.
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

- The feature menu offers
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
<summary>Password prompts in the pill</summary>

Modesty handles Polkit and GNOME Keyring prompts while the desktop is unlocked.
Open the info button for request details. GNOME Keyring may omit the app that
triggered an unlock. Cancel unexpected requests with **Esc**.

In Fish, use `pill-sudo <command>` for sudo's graphical password prompt.
Ordinary `sudo` still uses the terminal. Login, screen unlock and passwords
inside apps and websites stay with their own interfaces.

The shell builds its GNOME prompt helper in the user's runtime directory with
`base-devel`, `gcr`, `systemd-libs` and `json-glib`. When Modesty releases the
system prompt service, GNOME can activate its usual prompter again.

</details>

<details>
<summary>Voice in the pill, provider settings and privacy</summary>

Open **Settings → Luma → Voice** to choose how the pill listens. Cloud features and hands-free window control
start off on a fresh install.

- **GPT-Live-1.2** uses an OpenAI API project. Put its key in
  `~/.config/modesty/openai.key` with permissions `0600`. Install the
  WebRTC dependencies from Voice setup or run
  `python3 scripts/luma-live.py --install-openai` with `uv` available.
  This provider takes priority when both live providers are enabled.
  Press Ctrl + backtick to start a paid session. Press again to stop.
  While active, Luma sends microphone audio to OpenAI, displays replies
  in the pill and returns task outcomes to the live session. OpenAI
  session storage is disabled. Connection failure stops the session.
  The selected Codex account still handles plans. Gemini can inspect
  the target window and operate its controls under the existing window
  permission. A follow-up in the same verified window can skip a fresh
  Codex plan. These services have separate usage limits.
- **GPT-Live · Entire desktop** requires **Share live video**, hands-free
  window control, Full access and Codex. While listening, this shares
  every display with OpenAI, including other apps and notifications,
  and sends brief task results back to the session. Turn it off for
  focused-window video. Turn off **Share live video** for audio alone
  on the live connection. Individual tasks still use their own permissions.
  Stop the pill before showing private content. Locking stops the session.
- **Gemini Live transcription** requires a Gemini key, AI for voice sessions,
  and `python-websockets`. While listening, the pill streams microphone audio,
  including nearby speech, to Google. Gemini detects the language automatically
  and uses Gemini quota. On a temporary connection failure the pill shows
  **Reconnecting** and tries twice. Accepted requests stay in order. Repeat
  interrupted speech once the pill shows **Listening**. If Gemini rejects
  the key or quota for transcription, listening stops. To use local recognition,
  turn both live providers off and install local voice.
  With Codex planning and hands-free window control enabled, Luma opens a
  second Gemini Live connection for tool calls. It receives partial and final
  text while you speak and can consume additional Gemini quota. Only the
  transcription connection receives audio. If only the tool connection runs
  out of quota, the pill shows **Live quota reached**. Speech continues and
  Codex plans requests while live routing recovers.
- **Share live video** is off by default. With Gemini Live, it requires
  Codex planning and hands-free window control. While the pill listens,
  Luma sends changed images of the focused window to Gemini up to once
  a second, even during silence. This uses additional Gemini quota.
  The pill shows **Sharing window**. Switching apps changes what you share.
  Stop listening before you open private content. Luma keeps stream frames
  in memory and never falls back to a full desktop capture.
  Luma checks the current window again before it acts. A label from a
  streamed frame can help identify a control, but cannot trigger a click.
  **Live view paused** means the live feed is inactive. Voice commands and
  individual window requests can still use your existing permissions.
- **Use selected Codex account** sends general spoken requests and relevant
  app names to Codex. With hands-free window control on, the planner also
  gets the focused app class, whether this is a follow-up, available browser
  and file manager names and IDs, and standard folder names. Folder paths
  stay local. Each new plan uses the account selected in Modesty
  and consumes that account’s quota. During live window control, Luma reuses
  one Codex process with a fresh temporary thread per plan. Switching accounts
  discards an unfinished plan. The next plan starts on the selected account.
  This connection requires a file-backed sign-in and Codex CLI `0.177.4`.
  Luma checks that tools are disabled before submitting a prompt. It validates
  each proposed action locally. Direct window tasks can skip Codex.
  For a single navigation command or search, Luma can use the live model's
  choice after checking the focused window. Search requires spoken terms
  and a matching form. If the form is missing, Gemini can inspect the window.
  **Codex planning** appears while the selected account handles a plan.
  **Recent requests** in **Models & memory** counts Codex plans and Gemini
  requests separately. The totals exclude live streams.
- **Learn voice shortcuts** works with Codex planning and hands-free window
  control. After two verified runs of the same phrase and standalone desktop
  actions, repeating it skips planning. Luma checks the result each time.
  Eligible actions include launching or focusing a named app, switching
  workspaces and setting brightness. A launch receipt confirms the launcher
  accepted the request. Window tasks, dictation and requests that need
  context always go through planning.
  Luma keeps up to 48 phrase fingerprints and action lists in memory.
  The shortcut list stores no speech, transcript, screenshots or typed text.
  Failed shortcuts drop out. **Forget shortcuts**, turning off learning,
  locking and restarting the shell clear the list. Gemini Live still
  transcribes audio when enabled.
- **AI for voice sessions** allows general requests. With Codex planning off,
  Luma uses the configured AI provider and enabled context. Nearby speech can
  trigger actions. Luma keeps pill transcripts out of chat history.

For local recognition, choose **Install local voice** or run the installer.

```sh
python3 install.py --install-voice
```

- Setup downloads and verifies Moonshine Small English and installs an isolated
  CPU runtime. Models and the Python environment stay outside the checkout.
- Press **Ctrl + backtick** once to listen in the pill. Speak normally.
  Try “Click Settings and then tell me which options are selected.”
  With live routing, Luma can start a clearly named click, point or
  inspection while you continue speaking. Early clicks require one exact
  accessible label in the original window. Edits, typing and app launches
  wait for final speech. A correction can cancel pending work, but cannot
  undo an input already delivered. The local shortcut route can start some workspace,
  media and named-window commands from stable Gemini Live partials.
  Keep speaking while tasks run. Up to eight commands can wait in the queue.
  Say “Cancel that” to cancel pending work and keep listening.
  Press the shortcut again, tap the pill, or say “Stop listening” to stop.
  Locking the desktop ends the session.
- Say “Show details” or right-click the pill for longer answers and approvals.
  The mic pauses until you close details.
- Try “Switch to workspace two”, “Minimize Spotify”, “Restore Spotify” or
  “Move Zen to workspace three”. Luma verifies each change with Hyprland.
  Music apps stay on their existing special workspace. Other minimized windows
  wait on `special:luma` until restored to the current numbered workspace.
- Try “Open Spotify”, “Volume to sixty percent”, or “Put T3 Code on workspace
  one and Zen on two”. To save a layout, say “Remember development mode, T3 Code
  on workspace one and Zen on two”, review it, and select **Apply**. Say
  “Development mode” to reuse it. Only explicitly saved layouts are remembered.
- **Hands-free window control** requires Full access, system tools, desktop
  context, current-window access and voice AI. This permission persists
  across listening sessions. While the pill listens, describe the result you
  want in an app. Luma can focus a named app, share its window images and
  visible control labels with Gemini, click controls and append text to
  accessible fields. The pill shows when Luma shares the window. Nearby
  speech can trigger these actions without another approval.
- Full hands-free window control enables desktop accessibility at shell
  startup. If an app was already open when you enabled it and exposes no
  fields, quit and reopen that app once. Stopping voice leaves the shared
  desktop accessibility service available to other apps.
- Dictation appends to the selected field and checks the text locally.
  Luma reads paragraph contents to verify rich editors. If the app exposes
  an editable text field without a direct editing method, Luma can focus it
  and type printable text through the Wayland keyboard. Leave the caret at
  the end with nothing selected. This path never presses Enter or Tab.
  Avoid switching windows during dictation. A change of focus can interrupt
  the write after part of the text has arrived.
- With both options on, try “Open Wikipedia in my browser”, “Open a new tab
  and type lunar eclipse” or “Show my Pictures folder”. Luma hands public
  HTTPS addresses and standard folders to installed graphical apps. The
  browser controls how links open. Dictation into a new tab requires an
  empty, focused, accessible browser toolbar field and leaves the text
  unsubmitted. The browser may use its own search suggestions.
- While a page is open, try “Search for winter stars”, then “Open the second
  result”. For a search, Luma can replace the current query and submit it
  when the app exposes a matching field and button in one search form.
  Otherwise it can inspect the window with Gemini. A single selection gets
  one click. A change on screen doesn’t prove the right item opened.
- For “Go forward 23 seconds” or “Go back a minute”, Luma checks for a
  single seekable media player in the focused app. In a browser it also
  checks the active document URL against the player's media URL. Some
  players omit this information. Luma checks the resulting playback position.
  If Gemini cuts a duration across two turns, only a playback change with
  the same repeated number and matching duration can use the incomplete turn.
- You can name the app once, then refer to what you see. If Luma asks
  which item you mean, describe it. Luma checks a fresh view for each
  window task. It keeps short excerpts of up to three window requests
  and replies in memory for two minutes so Gemini can interpret a follow-up
  in that window. Stop, cancel and lock clear this context. With streaming
  off, Luma captures window images only when a task needs them.
- During a window task, Gemini can keep a short note about visible facts
  needed on a later page. These notes last for the current task. For example,
  Luma can read a reference number before opening a form that hides it.
- Luma can group up to six independent edits to visible empty fields and
  toggles. It checks each result locally and rechecks the next control
  before editing it. If a control moves, Luma can inspect the window again.
  If it cannot verify an edit, it stops. Check the fields before repeating
  the request. Before each input, Luma checks the pointer against its
  starting position or the last move Luma verified. If it has moved more
  than 12 pixels on either axis, Luma stops the task. Use **Ctrl + backtick**
  to stop listening and clear queued requests.
- Luma checks the target before each upload and action. The window agent
  can continue a task after verifying a newly opened site or folder.
  Each task has up to 24 views, 23 actions and a 150-second budget
  checked between steps. Each edit in a group counts as one action.
  A focus change, lock or stop cancels further actions. Stopping does not undo
  earlier actions. Ask Luma to point to a visible item to move the pointer
  without clicking. It can use the window image when the accessible control
  list is incomplete. Typing requires an accessible field. A drag needs
  two verified points in the same window and on the same monitor.
- To diagnose a missed request, run `qs ipc -p "$PWD/shell.qml" call voice diagnostics`
  from the checkout. The last 40 events show steps and elapsed milliseconds.
  They stay in memory until the next session, lock or shell restart. They
  contain no speech, window titles, addresses or screenshots. A changed
  view only means the screen or controls changed.
  `no_accessibility` means the window couldn't be inspected, `no_editor`
  means no eligible field was found, and `editor` means a field was available.
  `typing` marks an attempt and `type` records a verified dictation edit.
- Say “Open Gmail and write an email to lee@example.com saying I’ll be there
  at five.” The dedicated draft tool uses desktop accessibility
  to click Compose and fill a new draft in your signed-in browser. It expects
  English control labels. Within two minutes say “Subject, dinner” or
  “Add to the email, see you soon.” Give a full address for the recipient.
  With Codex planning on, the planner can receive the dictation. For instructions such as “Draft an
  email asking to reschedule”, the selected Codex account writes the text
  when enabled. Gmail can autosave drafts. Review and send mail yourself.
- The optional Freefall client handles reviewed window tasks outside
  hands-free control. It uses a separate window picker. Select the exact
  window you reviewed. Gemini receives the window you select.
- Application launching, calculations and local search work without an AI key.

**Optional GPU recognition** uses English Whisper Small on a Vulkan GPU.
After the standard voice setup, systems with a C++ build toolchain, Vulkan
headers, SPIR-V headers and `glslc` can build [pywhispercpp](https://github.com/absadiki/pywhispercpp)
and install the [quantized model](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.en-q5_1.bin).

```sh
(
  set -eu
  data="${XDG_DATA_HOME:-$HOME/.local/share}/modesty"
  env -i HOME="$HOME" PATH="$PATH" GGML_VULKAN=1 CMAKE_BUILD_PARALLEL_LEVEL=3 \
    CMAKE_ARGS="-DGGML_VULKAN=ON -DGGML_NATIVE=OFF -DCMAKE_BUILD_TYPE=Release" \
    uv pip install --no-cache --python "$data/stt-moonshine-venv/bin/python" \
      --no-binary pywhispercpp 'pywhispercpp==1.5.1' 'webrtcvad-wheels==2.0.14.post1'
  mkdir -p "$data/voice"
  model="$(mktemp "$data/voice/whisper.XXXXXXXX")"
  trap 'rm -f "$model"' EXIT
  curl -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin -o "$model"
  echo "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30  $model" | sha256sum -c -
  mv "$model" "$data/voice/ggml-small.en-q5_1.bin"
  python3 scripts/luma-voice.py --prepare
)
```

Refresh an idle voice worker with `qs ipc -p "$PWD/shell.qml" call voice refresh`.
Set `MODESTY_VOICE_CPU=1` in the shell's environment to force Moonshine.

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
| Super + Tab | Open the optional ScrollOverview. Use arrow keys to navigate and Enter to keep the highlighted window. |
| Tap Super | Application launcher |
| Super + Space | Luma search and assistant |
| Ctrl + backtick | Start or stop a configured voice session in the pill |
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
| Hyprland | 0.56.x and 0.57.x |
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

Open a screenshot to see it move. The [full visual tour](SHOWCASE.md) includes
short MP4s, full-size stills and a playlist for offline viewing.

| [Workspace overview](SHOWCASE.md#desktop) | [Quick Notes](SHOWCASE.md#daily-tools) |
| --- | --- |
| [![Three workspaces with Settings, Kitty and the installer](assets/showcase/overview.webp)](assets/showcase/motion/overview.webp) | [![Pinned notes beside a Markdown field journal](assets/showcase/library.webp)](assets/showcase/motion/notes.webp) |
| **[Luma](SHOWCASE.md#luma)** | **[Themes and wallpapers](SHOWCASE.md#appearance)** |
| [![Luma planning a photo walk in the command canvas](assets/showcase/conversation.webp)](assets/showcase/motion/assistant.webp) | [![A mountain photograph selected in the wallpaper carousel](assets/showcase/wallpapers.webp)](assets/showcase/motion/palette.webp) |
| **[Lock and power](SHOWCASE.md#security-and-power)** | **[Settings](SHOWCASE.md#settings)** |
| [![Translucent clock on the modern lock screen](assets/showcase/modern-lock.webp)](assets/showcase/motion/locks.webp) | [![Editing the control center grid](assets/showcase/set-controls.webp)](assets/showcase/motion/customize.webp) |

The recordings use sample data and simulated service responses.
[Artwork and photography credits](THIRD_PARTY.md#showcase-photography).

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
