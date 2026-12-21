#!/usr/bin/env python3
"""Interactive, backup-first Arch installer for the saved Modesty desktop."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'scripts'))
import compatibility
import installation
from desktop_environment import clean_environment
HOME = Path.home()
SETUP = ROOT / "setup"
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")

APP_PACKAGES = "foot fish starship flameshot qt6ct fastfetch adw-gtk-theme".split()
DESKTOP_PACKAGES = """
    foot fish flameshot qt6ct adw-gtk-theme
    hyprland quickshell hyprpm networkmanager network-manager-applet bluez bluez-utils
    pipewire pipewire-audio pipewire-pulse wireplumber brightnessctl matugen hyprsunset
    fuzzel cliphist wl-clipboard slurp grim wayland wayland-protocols wf-recorder
    gpu-screen-recorder ffmpeg playerctl cava polkit-gnome python-dbus python-gobject
    python-pillow qt6-wayland qt6-imageformats qt6-multimedia xdg-desktop-portal-hyprland
    gnome-keyring gcr json-glib trash-cli jq thunar xdg-utils poppler ttf-material-symbols-variable
    ttf-jetbrains-mono-nerd noto-fonts-emoji git base-devel btop
    libqalculate lm_sensors ripgrep chafa hyprpicker libnotify wtype bubblewrap
    firefox pavucontrol adwaita-cursors adwaita-icon-theme upower xdg-desktop-portal-gtk
""".split()
CORE = list(dict.fromkeys(DESKTOP_PACKAGES + APP_PACKAGES))
STATE_DEFAULTS = (
    "appearance.json", "bindings.json", "control-layout.json", "preferences.json",
    "sequences.txt", "theme.json", "wallpaper.json", "wallpaper-data.json", "wallpaper-palette.json",
)
PLUGINS = {
    "dynamic-cursors": "https://github.com/VirtCode/hypr-dynamic-cursors.git",
    "scrolloverview": "https://github.com/yayuuu/hyprland-scroll-overview.git",
}
PLUGIN_QUEUE = STATE / "modesty/plugins-pending.json"

DEFAULT_FEATURES = ("desktop", "shell", "apps", "wallpapers", "spotify", "fonts")
FEATURES = {
    "desktop": "Hyprland startup, keybinds, rules and layout",
    "shell": "Modesty settings, themes, island and terminal artwork",
    "apps": "Foot, Fish, Starship, GTK, Qt, Flameshot and Fastfetch settings",
    "wallpapers": "Bundled wallpapers",
    "spotify": "Spicetify theme files only",
    "fonts": "Bundled fonts",
    "terminal-effects": "Animated Kitty profile alongside Foot",
    "local-voice": "Luma offline English speech recognition (Moonshine)",
    "openai-live": "Luma GPT-Live audio and video runtime (WebRTC)",
    "gemini-live": "Luma Gemini Live streaming dependencies",
    "window-control": "Luma accessibility, typing and pointer tools",
    "dynamic-cursors": "Hyprland cursor effects",
    "scrolloverview": "Hyprland Super+Tab overview",
    "discord": "Discord",
    "obsidian": "Obsidian",
    "ocr": "English text recognition (Tesseract)",
    "spotify-app": "Spotify and Spicetify CLI (AUR)",
    "zen": "Zen Browser (AUR)",
    "pwvucontrol": "Pwvucontrol audio mixer (AUR)",
    "extra-fonts": "Rubik and Phosphor fonts (AUR)",
}
PACKAGES = {
    "desktop": DESKTOP_PACKAGES, "shell": DESKTOP_PACKAGES, "apps": APP_PACKAGES,
    "terminal-effects": ["fish", "kitty"],
    "local-voice": ["pipewire-audio"],
    "openai-live": ["pipewire-audio", "grim", "python-pillow"],
    "gemini-live": ["pipewire-audio", "python-websockets"],
    "window-control": "at-spi2-core python-gobject python-pillow wtype grim wayland wayland-protocols base-devel".split(),
    **{name: ["hyprland", "hyprpm", "git", "base-devel", "cmake", "ninja", "meson"] for name in PLUGINS},
    "discord": ["discord"], "obsidian": ["obsidian"],
    "ocr": ["tesseract", "tesseract-data-eng"],
}
AUR_PACKAGES = {
    "spotify-app": ["spotify", "spicetify-cli"], "zen": ["zen-browser-bin"],
    "pwvucontrol": ["pwvucontrol"], "extra-fonts": ["ttf-rubik-vf", "ttf-phosphor-icons"],
}
RUNTIMES = ("local-voice", "openai-live")


def show_features():
    print("Choose features by name or number. * marks the default desktop.\n")
    for number, (name, label) in enumerate(FEATURES.items(), 1):
        mark = "*" if name in DEFAULT_FEATURES else " "
        print(f" {number:2} {mark} {name:18} {label}")
    print("\nUse commas or spaces, e.g. fonts,wallpapers or default,openai-live.")


def parse_features(values):
    names = list(FEATURES)
    selected = set()
    for value in values:
        for item in value.lower().split(","):
            if item == "default":
                selected.update(DEFAULT_FEATURES)
            elif item in FEATURES:
                selected.add(item)
            elif item.isdecimal() and 1 <= int(item) <= len(names):
                selected.add(names[int(item)-1])
            else:
                raise ValueError(f"Unknown feature {item!r}. Use --list-features to see the choices.")
    return [name for name in names if name in selected]


def choose_features():
    show_features()
    while True:
        answer = input("Features [Enter for default, q to cancel] > ").strip()
        if answer.lower() in ("q", "quit"):
            return []
        try:
            return parse_features(re.sub(r"\s*,\s*", ",", answer).split() or ["default"])
        except ValueError as error:
            print(error)


def ask(label, default=True):
    suffix = "Y/n" if default else "y/N"
    while True:
        answer = input(f"{label} [{suffix}] ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Enter y or n.")


def run(*args, cwd=None, env=None):
    print("$", " ".join(args))
    subprocess.run(args, check=True, cwd=cwd, env=env)


def install_voice(feature="local-voice"):
    missing_uv = not shutil.which("uv")
    if feature == "openai-live":
        print("GPT-Live downloads an isolated WebRTC runtime to $XDG_DATA_HOME/modesty/gpt-live.")
        script, option = "luma-live.py", "--install-openai"
    else:
        print("Local voice downloads Moonshine Small English and an isolated Python runtime.")
        print("Runtime: $XDG_DATA_HOME/modesty/stt-moonshine-venv (default ~/.local/share).")
        print("Models: $XDG_CACHE_HOME/modesty/voice-moonshine (default ~/.cache).")
        script, option = "luma-voice.py", "--install"
    if missing_uv:
        print('Missing uv: installing it requires sudo pacman -Syu --needed uv, a full Arch upgrade.')
    if not ask(f"Download and install {FEATURES[feature]}?", False):
        print(f'{feature} skipped.')
        return False
    if missing_uv:
        run("sudo", "pacman", "-Syu", "--needed", "uv")
    run("python3", str(ROOT / "scripts" / script), option)
    return True


def rebuild_quickshell(installed, unattended=False):
    package = next((p for p in ('quickshell', 'quickshell-git') if p in installed), None)
    if package is None:
        raise RuntimeError('No recognized Quickshell package to rebuild. Repair your custom package manually.')
    origin = ('https://gitlab.archlinux.org/archlinux/packaging/packages/quickshell.git'
              if package == 'quickshell' else 'https://aur.archlinux.org/quickshell-git.git')
    print(f'Rebuilding {package} for installed Qt; its package variant is preserved.')
    with tempfile.TemporaryDirectory(prefix='modesty-quickshell-') as folder:
        if shutil.disk_usage(folder).free < 3*1024**3:
            raise RuntimeError('Free at least 3 GiB in the temporary filesystem before rebuilding Quickshell. No dotfiles were changed.')
        checkout = Path(folder)/package
        run('git', 'clone', '--depth', '1', origin, str(checkout))
        build = checkout/'PKGBUILD'
        recipe = build.read_text()
        if package == 'quickshell' and re.search(r'(?m)^pkgver=0\.3\.1$', recipe) and re.search(r'(?m)^pkgrel=1$', recipe):
            # Official stable 0.3.1 predates this upstream Qt 6.12 fix. Keep
            # the release and backport the immutable, checksummed upstream patch.
            if re.search(r'(?m)^prepare\s*\(', recipe):
                raise RuntimeError('Stable package preparation changed. Repair it manually; no dotfiles were changed.')
            build.write_text(recipe+'''\n# Backport upstream Qt 6.12 compatibility to stable 0.3.1.
pkgrel="${pkgrel}.1"
source+=("quickshell-qt6.12.patch::https://github.com/quickshell-mirror/quickshell/commit/5d5d49873fe8cf1f99ddfd5006ceb2057c5c9b13.patch")
sha256sums+=("b8a7eab0f883070a26283140e06d252a0aa3483287c54bbb0c3aacb6e82eb0b2")
prepare() {
    GIT_CEILING_DIRECTORIES="$srcdir" git -C "$srcdir/quickshell" apply --exclude=changelog/next.md "$srcdir/quickshell-qt6.12.patch"
}
''')
        build_env = clean_environment()
        build_env.setdefault('CMAKE_BUILD_PARALLEL_LEVEL', '2')
        run('makepkg', '-si', *(['--noconfirm'] if unattended else []), cwd=checkout, env=build_env)


def aur_helper():
    helper = shutil.which("paru") or shutil.which("yay")
    if helper:
        return helper
    print('No AUR helper found. Proposed fix: build yay from https://aur.archlinux.org/yay.git as your user, then install it with sudo.')
    if not ask("Install yay from the AUR for optional apps?", False):
        return None
    with tempfile.TemporaryDirectory(prefix="modesty-yay-") as folder:
        checkout = Path(folder) / "yay"
        run("git", "clone", "https://aur.archlinux.org/yay.git", str(checkout))
        run("makepkg", "-si", cwd=checkout)
    return shutil.which("yay")


def installed_packages():
    result = subprocess.run(["pacman", "-Qq"], capture_output=True, text=True, check=True)
    return set(result.stdout.splitlines())


def missing_packages(installed, packages=CORE):
    alternatives = {"hyprland": ("hyprland-git",), "quickshell": ("quickshell-git",),
                    "hyprpm": ("hyprpm-git",), "firefox": ("zen-browser-bin", "zen-browser"),
                    "zen-browser-bin": ("zen-browser",), "pavucontrol": ("pwvucontrol",)}
    return [p for p in packages if p not in installed and not any(name in installed for name in alternatives.get(p, ()))]


def prepare_packages(features, dry_run, non_interactive):
    packages = list(dict.fromkeys(p for name in features for p in PACKAGES.get(name, ())))
    aur = [p for name in features for p in AUR_PACKAGES.get(name, ())]
    installed = installed_packages() if packages or aur else set()
    extras = missing_packages(installed, aur)
    if extras and not (shutil.which("paru") or shutil.which("yay")):
        packages.extend(p for p in ("git", "base-devel") if p not in packages)
    core = missing_packages(installed | set(aur), packages)
    if packages:
        print("Required packages:", ", ".join(core) or "all installed")
    if aur:
        print("AUR packages:", ", ".join(extras) or "all installed")
    if dry_run:
        return True
    if core:
        print('Proposed fix: install the listed required packages with a full Arch upgrade. File rollback does not undo package changes.')
        if non_interactive or not ask("Update Arch and install the listed packages?", False):
            raise RuntimeError("Required packages are missing; no dotfiles were changed.")
        run("sudo", "pacman", "-Syu", "--needed", *core)
        core = missing_packages(installed_packages() | set(aur), packages)
        if core:
            raise RuntimeError("Required packages still missing: " + ", ".join(core))
    if extras:
        if not ask("Install the selected AUR packages with paru or yay?", False):
            print("AUR packages skipped. No dotfiles changed.")
            return False
        helper = aur_helper()
        if not helper:
            raise RuntimeError("Install paru or yay to install selected AUR packages. No dotfiles changed.")
        run(helper, "-S", "--needed", *extras)
        missing = missing_packages(installed_packages(), packages + aur)
        if missing:
            raise RuntimeError("Selected packages still missing: " + ", ".join(missing))
    return True


def plugin_status():
    if not shutil.which("hyprpm"):
        return {}
    result = subprocess.run(["hyprpm", "list"], capture_output=True, text=True)
    output = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout + result.stderr)
    status = {}
    for match in re.finditer(r"^[^\w\n]*Plugin\s+([^\s:]+)(.*?)(?=^[^\w\n]*Plugin\s+|\Z)", output, re.S | re.M):
        enabled = re.search(r"enabled:\s*(true|false)", match.group(2))
        status[match.group(1)] = bool(enabled and enabled.group(1) == "true")
    return status


def missing_plugins():
    status = plugin_status()
    return [name for name in PLUGINS if not status.get(name)]


def install_plugins(names):
    # hyprpm needs a running compositor with the same ABI as its installed binary.
    if not os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
        raise RuntimeError('Plugin setup needs a running Hyprland session. Log in, then rerun --finish-plugins.')
    compatibility.require(ROOT)
    print('Selected plugins:', ', '.join(names))
    for name in names:
        print('Source:', PLUGINS[name])
    print('hyprpm update refreshes all registered plugin repositories and headers. Selected plugins will be built/enabled; Hyprland will reload.')
    if not ask('Proceed with these plugin changes?', False):
        print('Plugin setup deferred; the pending selection was kept.')
        return False
    run("hyprpm", "update")
    for name in names:
        if name not in plugin_status():
            run("hyprpm", "add", PLUGINS[name])
        if not plugin_status().get(name):
            run("hyprpm", "enable", name)
    if any(name in missing_plugins() for name in names):
        raise RuntimeError("Selected plugins did not build or enable. Rerun the installer to retry.")
    run("hyprpm", "reload")
    run("hyprctl", "reload")
    return True


def pending_plugins():
    if not PLUGIN_QUEUE.exists():
        return []
    names = json.loads(PLUGIN_QUEUE.read_text())
    if not isinstance(names, list) or not names or any(not isinstance(name, str) or name not in PLUGINS for name in names):
        raise RuntimeError("Invalid pending plugin selection.")
    return names


def save_plugin_queue(names):
    if not names:
        PLUGIN_QUEUE.unlink(missing_ok=True)
        return
    PLUGIN_QUEUE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=PLUGIN_QUEUE.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(json.dumps(names).encode())
    os.replace(temporary, PLUGIN_QUEUE)


def missing_services():
    return [name for name in ("NetworkManager", "bluetooth")
            if subprocess.run(["systemctl", "is-enabled", "--quiet", name]).returncode != 0]


def files_for(group):
    if group == "desktop":
        return [SETUP / "desktop/main-shell"] + sorted((SETUP / "config/hypr").rglob("*")) + sorted((SETUP / "config/modesty/desktop").rglob("*"))
    if group == "shell":
        paths = [SETUP / "config/modesty/cava.conf", SETUP / "config/modesty/emoji-list.txt", SETUP / "config/modesty/session.json"]
        paths += sorted((SETUP / "config/modesty/terminal").rglob("*"))
        paths += [SETUP / "state/modesty" / name for name in STATE_DEFAULTS]
        return paths
    if group == "apps":
        paths = []
        for name in ("foot", "fish", "gtk-3.0", "qt6ct", "flameshot", "fastfetch"):
            paths += sorted((SETUP / "config" / name).rglob("*"))
        paths.append(SETUP / "config/starship.toml")
        return [path for path in paths if path != SETUP / "config/fish/functions/modesty-terminal.fish"]
    if group == "terminal-effects":
        return [SETUP / "config/kitty" / name for name in ("modesty.conf", "modesty-effects.conf", "modesty-generated.conf")] + [SETUP / "config/fish/functions/modesty-terminal.fish"]
    if group == "spotify":
        return sorted((SETUP / "config/spicetify").rglob("*"))
    if group == "wallpapers":
        return sorted((SETUP / "wallpapers").rglob("*"))
    if group == "fonts":
        return sorted((ROOT / "assets/fonts").glob("*.ttf"))
    raise ValueError(group)


def destination(source, group):
    if source == SETUP / "desktop/main-shell":
        return STATE / "modesty/main-shell"
    if group == "wallpapers":
        return HOME / "Pictures/Wallpapers" / source.relative_to(SETUP / "wallpapers")
    if group == "fonts":
        return HOME / ".local/share/fonts/modesty" / source.name
    relative = source.relative_to(SETUP)
    if relative.parts[0] == "config":
        return CONFIG.joinpath(*relative.parts[1:])
    return STATE.joinpath(*relative.parts[1:])


def rendered(source):
    raw = source.read_bytes()
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    return value.replace("@MODESTY_ROOT@", str(ROOT)).replace("@HOME@", str(HOME)).encode()


def planned_files(groups):
    files = [(source, destination(source, group)) for group in groups
             for source in files_for(group) if source.is_file()]
    if "wallpapers" not in groups:
        # Keep the user's current wallpaper selection and its matching palettes.
        files = [(source, target) for source, target in files if source.name not in
                 {"wallpaper.json", "wallpaper-data.json", "wallpaper-palette.json"}]
    return files


def install_files(groups, dry_run):
    files = planned_files(groups)
    approved = {target for source, target in planned_files(["terminal-effects"])} if "terminal-effects" in groups else set()
    return installation.install(files, rendered, ROOT, HOME, STATE, dry_run, record_identical=approved)


def choose_terminal_effects():
    spec = importlib.util.spec_from_file_location("terminal_effects", ROOT / "scripts/terminal-effects.py")
    effects = importlib.util.module_from_spec(spec); spec.loader.exec_module(effects)
    print("Foot cannot animate cursor movement. This optional Kitty profile opens separately with modesty-terminal or Settings.")
    print("Foot, Super+T, launcher defaults and normal Kitty configuration stay unchanged.")
    if not ask("Install optional animated Kitty profile?", False):
        print("Terminal effects skipped.")
        return False
    effects.require_mutation()
    if not shutil.which("fish"):
        print("Fish is required by this profile. Run the desktop installer to review required package setup. Terminal effects skipped.")
        return False
    if not shutil.which("kitty"):
        print("Missing Kitty. Proposed command: sudo pacman -Syu --needed kitty.")
        print("This performs a full Arch upgrade and may change Qt/Quickshell compatibility. Uninstall does not undo package changes.")
        if not ask("Update Arch and install Kitty?", False):
            print("Terminal effects skipped; Kitty was not approved.")
            return False
        try:
            run("sudo", "pacman", "-Syu", "--needed", "kitty")
        except (subprocess.CalledProcessError, OSError) as error:
            print(f"Optional Kitty package setup failed: {error}. Terminal effects skipped.")
            return False
        if shutil.which("quickshell"):
            try:
                output = compatibility.capture(["quickshell", "--version"])
                if compatibility.qt_mismatch(output):
                    raise compatibility.QtMismatch("Quickshell reports a Qt mismatch after the Arch upgrade.")
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                print(f"{error} Optional profile setup skipped; approved packages are retained.")
                print("Run the desktop installer to review validation and rebuilding the installed stable/git Quickshell package for current Qt.")
                return False
        if not shutil.which("kitty"):
            print("Kitty is still unavailable. Terminal effects skipped.")
            return False
    try:
        effects.validate_profile(SETUP / "config/kitty/modesty.conf", expected=1)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"Kitty does not support this native profile: {error}. Terminal effects skipped.")
        return False
    return True


def prepare_desktop(non_interactive):
    services = missing_services()
    if services:
        print("Disabled system services:", ", ".join(services))
        print("Enabling starts them now and on future boots. Check your current network manager first.")
        if non_interactive or not ask("Enable these services before dotfiles?", False):
            raise RuntimeError("Required services are disabled; no dotfiles were changed.")
        run("sudo", "systemctl", "enable", "--now", *services)
        if missing_services():
            raise RuntimeError("Required services could not be enabled; no dotfiles were changed.")
    compatibility.require(ROOT, live=False)
    spec = importlib.util.spec_from_file_location('install_session', ROOT/'scripts/session-control.py')
    control = importlib.util.module_from_spec(spec); spec.loader.exec_module(control)
    try:
        control.validate_shell(headless=not bool(os.environ.get('WAYLAND_DISPLAY')))
    except compatibility.QtMismatch as error:
        print(error)
        print('Proposed fix: rebuild the installed stable/git Quickshell variant as your user, installing build dependencies and the rebuilt package with sudo. Needs at least 3 GiB temporary space; configs wait for validation.')
        if non_interactive or not ask('Rebuild your installed Quickshell variant for current Qt? Source compilation may take several minutes.', False):
            raise
        rebuild_quickshell(installed_packages())
        compatibility.require(ROOT, live=False)
        control.validate_shell(headless=not bool(os.environ.get('WAYLAND_DISPLAY')))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--dry-run", action="store_true", help="show changes without installing")
    parser.add_argument("--non-interactive", action="store_true", help="apply selected files only when dependencies are ready")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list-features", action="store_true", help="list features and exit")
    mode.add_argument("--features", nargs="+", action="extend", metavar="NAME", help="feature names or numbers, separated by commas or spaces. Use default for the six saved groups")
    mode.add_argument("--finish-plugins", action="store_true", help="build the plugins selected during installation after Hyprland starts")
    mode.add_argument("--install-terminal-effects", action="store_true", help="interactively install only the optional animated Kitty profile")
    mode.add_argument("--install-voice", action="store_true", help="install only optional local voice and its dependencies")
    mode.add_argument("--uninstall", action="store_true", help="back up current installed files and restore recorded originals")
    mode.add_argument("--adopt-existing", action="store_true", help="record exact template matches from an older installation; originals remain unknown")
    mode.add_argument("--recover-install", action="store_true", help="back up surviving files and restore an interrupted file transaction")
    args = parser.parse_args()
    if args.list_features:
        show_features()
        return
    try:
        features = parse_features(args.features) if args.features else list(DEFAULT_FEATURES)
    except ValueError as error:
        parser.error(str(error))
    if os.geteuid() == 0:
        parser.error("Run as your desktop user, not root; the installer uses sudo only for packages.")
    maintenance = args.uninstall or args.adopt_existing or args.recover_install
    if not maintenance and not shutil.which("pacman"):
        parser.error("This installer needs Arch Linux and pacman.")
    if not (args.uninstall or args.recover_install) and any(c.isspace() for c in str(ROOT) + str(HOME)):
        parser.error("Clone path and home directory must not contain whitespace because Hyprland keybind commands use them.")
    if not (args.uninstall or args.recover_install) and re.search(r"[^\w/.@+-]", str(ROOT) + str(HOME)):
        parser.error("Clone path and home directory contain characters unsafe for the saved shell/Lua commands. Use letters, numbers, /, _, ., @, + or -; no files were changed.")
    if CONFIG != HOME / ".config":
        parser.error("This saved Hyprland config requires the default ~/.config directory; unset XDG_CONFIG_HOME before installing.")
    if maintenance:
        if args.adopt_existing:
            files = planned_files([*DEFAULT_FEATURES, "terminal-effects"])
            installation.adopt(files, rendered, ROOT, HOME, STATE, True)
            if not args.dry_run and (args.non_interactive or ask('Adopt exact matches? Originals are unknown; uninstall will back up these files before removal.', False)):
                installation.adopt(files, rendered, ROOT, HOME, STATE)
        elif args.uninstall:
            installation.uninstall(ROOT, HOME, STATE, True)
            if not args.dry_run and (args.non_interactive or ask('Back up installed files, restore originals and uninstall?', False)):
                # Refuse before stopping anything if a required original is unavailable.
                files = installation.uninstall_plan(ROOT, HOME, STATE)
                installation.require_space(files, STATE, removing=True)
                spec = importlib.util.spec_from_file_location('uninstall_session', ROOT/'scripts/session-control.py')
                control = importlib.util.module_from_spec(spec); spec.loader.exec_module(control)
                running = control.health()
                if running:
                    control.assert_unlocked()
                    from updates import busy_work
                    busy_work()
                    control.stop_modesty()
                try:
                    import folder_theme
                    folder_theme.restore(STATE/'modesty')
                    installation.uninstall(ROOT, HOME, STATE)
                except Exception:
                    if running and not (STATE/'modesty-install/transaction.json').exists():
                        control.start()
                    raise
        else:
            pending = (STATE/'modesty-install/transaction.json').is_file()
            installation.recover(ROOT, HOME, STATE, True)
            if pending and not args.dry_run and (args.non_interactive or ask('Back up surviving files and recover the interrupted transaction?', False)):
                with installation.locked(STATE):
                    installation.recover(ROOT, HOME, STATE)
        return
    if args.install_terminal_effects:
        if args.non_interactive:
            parser.error("--install-terminal-effects requires a separate interactive setup")
        if args.dry_run:
            install_files(["terminal-effects"], True)
            return
        if not choose_terminal_effects():
            return
        install_files(["terminal-effects"], True)
        print("Existing files will be backed up before replacement. Backup location:", STATE / "modesty-install-backups")
        if not ask("Apply these files with backups for existing files?", False):
            print("No dotfiles changed. Earlier approved Kitty package changes are retained.")
            return
        install_files(["terminal-effects"], False)
        print("Terminal effects installed. Run modesty-terminal in Fish or open the animated terminal from Settings.")
        return
    if args.install_voice:
        if args.dry_run or args.non_interactive:
            parser.error("--install-voice requires interactive setup")
        try:
            if install_voice():
                print("Local English voice installed. Press Ctrl + backtick to start or stop listening.")
            else:
                raise SystemExit(130)
        except (RuntimeError, subprocess.CalledProcessError, OSError) as error:
            print(f"Voice setup failed: {error}. Retry from Settings → Voice.")
            raise
        finally:
            if sys.stdin.isatty():
                input("Press Enter to close setup.")
        return
    if args.finish_plugins:
        if args.dry_run or args.non_interactive:
            parser.error("--finish-plugins requires an interactive terminal")
        names = pending_plugins()
        if not names:
            print("No plugin installation pending.")
            return
        try:
            completed = install_plugins(names)
        except (subprocess.CalledProcessError, RuntimeError) as error:
            print(f"Plugin setup failed: {error}. Your desktop still works. Rerun with --finish-plugins to retry.")
            input("Press Enter to close this window.")
            raise
        if completed:
            PLUGIN_QUEUE.unlink()
        input("Selected plugins installed. Press Enter to close this window." if completed else "Plugin setup deferred. Press Enter to close this window.")
        return
    print(f"Modesty desktop installer\nRepository: {ROOT}\nHome: {HOME}")

    if not (args.features or args.dry_run or args.non_interactive):
        features = choose_features()
        if not features:
            print("Cancelled. No changes made.")
            return
    groups = [name for name in features if name in DEFAULT_FEATURES or name == "terminal-effects"]
    plugins = [name for name in features if name in PLUGINS]
    desktop = "desktop" in groups or "shell" in groups
    if args.non_interactive and not args.dry_run and any(name not in DEFAULT_FEATURES for name in features):
        parser.error("--non-interactive only supports saved file groups. Run interactive setup for optional features.")
    print("Selected:", ", ".join(features))
    if plugins:
        print("Hyprland plugins:", ", ".join(plugins))
    for name in RUNTIMES:
        if name in features:
            print("Download with uv:", FEATURES[name])
    if any(name in features for name in ("openai-live", "gemini-live", "window-control")):
        print("Configure providers and permissions in Voice settings. Setup does not start capture.")
    if args.dry_run and any(name in features for name in RUNTIMES) and not shutil.which("uv"):
        print("Voice downloads require uv. Setup will ask before installing it with pacman.")
    if not prepare_packages(features, args.dry_run, args.non_interactive):
        return
    if args.dry_run:
        if desktop:
            print("System services:", ", ".join(missing_services()) or "both enabled")
            for error in compatibility.inspect(ROOT, live=False, probe_startup=False)["errors"]:
                print("Desktop prerequisite:", error)
        if groups:
            install_files(groups, True)
        return

    for name in RUNTIMES:
        if name in features:
            install_voice(name)
    if "terminal-effects" in groups and not choose_terminal_effects():
        groups.remove("terminal-effects")
    if desktop:
        prepare_desktop(args.non_interactive)
    if groups and not args.non_interactive:
        install_files(groups, True)
        print('Existing files will be backed up before replacement. Backup location:', STATE/'modesty-install-backups')
        if not ask("Apply these files with backups for existing files?", False):
            print('No dotfiles changed. Earlier approved package, service or voice steps are retained.')
            return
    if groups:
        install_files(groups, False)
    if plugins:
        pending = [name for name in pending_plugins() if name not in plugins]
        save_plugin_queue(pending + plugins)
        # Fresh TTY installs cannot use hyprpm until the first compositor login.
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            try:
                if install_plugins(plugins):
                    save_plugin_queue(pending)
            except (subprocess.CalledProcessError, RuntimeError) as error:
                print(f"Optional plugins need a retry: {error}")
        if PLUGIN_QUEUE.exists():
            print("Plugin setup pending. Modesty’s Hyprland startup will offer to finish it at login.")
            print("Manual retry:", shlex.join(["python3", str(ROOT / "install.py"), "--finish-plugins"]))
    if "fonts" in groups and shutil.which("fc-cache"):
        run("fc-cache", "-f", str(HOME / ".local/share/fonts/modesty"))
    if desktop:
        print("Desktop files installed. Start a compatible Hyprland session to load Modesty.")
    elif groups:
        print("Selected files installed.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        sys.exit(130)
    except (RuntimeError, ValueError, subprocess.CalledProcessError, OSError) as exc:
        print("Install stopped:", exc, file=sys.stderr)
        sys.exit(1)
