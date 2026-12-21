#!/usr/bin/env python3
"""Run offline regression checks; native input tests require explicit --live."""
import importlib.util
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
commands = [
    ['node', 'tests/ai-accounts.mjs'],
    ['node', 'tests/layout.cjs'], ['node', 'tests/search.cjs'], ['node', 'tests/palette.cjs'],
    *[[sys.executable, f'tests/{name}.py'] for name in
      ('release', 'install', 'installation', 'updates', 'structure', 'backend', 'file-urls', 'desktop-configs', 'display', 'privacy-camera', 'recording', 'appearance', 'terminal', 'terminal-effects-qml', 'wallpaper-colors', 'gtk-theme', 'folder-theme', 'session-control', 'pill-auth', 'night-light',
       'launcher', 'launcher-ui', 'motion', 'frame-spring', 'input-caret', 'voice', 'luma', 'luma-light', 'luma-system', 't3-status', 'status-orb', 'levels', 'conversation', 'calculator', 'control-tiles', 'live-media', 'file-drop', 'companion')],
    ['node', 'tests/wallpaper-palette.cjs'],
    [sys.executable, 'tests/shell-renderer.py'],
    [sys.executable, 'tests/native-egl-bootstrap.py'],
    [sys.executable, 'tests/luma-native.py'],
    [sys.executable, 'tests/luma-modes.py'],
    [sys.executable, 'tests/luma-repeat.py'],
    [sys.executable, 'tests/luma-window.py'],
    [sys.executable, 'tests/luma-live-qml.py'],
    [sys.executable, 'tests/luma-cloud.py'],
    [sys.executable, 'tests/luma-realtime.py'],
    [sys.executable, 'tests/luma-openai.py'],
    [sys.executable, 'tests/luma-codex-server.py'],
    [sys.executable, 'tests/luma-mail.py'],
    [sys.executable, 'tests/luma-navigation.py'],
    [sys.executable, 'tests/luma-controls.py'],
    [sys.executable, 'tests/luma-computer.py'],
    [sys.executable, 'tests/luma-drag.py'],
    [sys.executable, 'tests/luma-planner.py'],
    [sys.executable, 'tests/luma-destinations.py'],
    [sys.executable, 'tests/notes.py'],
    [sys.executable, 'tests/notes-qml.py'],
    [sys.executable, 'tests/notes-ui.py'],
    [sys.executable, 'tests/control-center-ui.py'],
    [sys.executable, 'tests/notification-popup-ui.py'],
    [sys.executable, 'tests/notes-popup.py'],
    [sys.executable, 'tests/notes-bindings.py'],
    [sys.executable, 'tests/ai-accounts-ui.py'],
    [sys.executable, 'tests/reminders.py'],
    [sys.executable, 'tests/reminders-qml.py'],
    [sys.executable, 'tests/luma-native-qml.py'],
    [sys.executable, 'tests/luma-page.py'],
    [sys.executable, 'tests/luma-page-qml.py'],
    [sys.executable, 'tests/luma-capture-loader.py'],
    [sys.executable, 'tests/luma-capture-settings.py'],
    [sys.executable, 'tests/luma-capture-callbacks.py'],
    [sys.executable, 'tests/lock-screen-ui.py'],
    [sys.executable, 'tests/inactive-content.py'],
    [sys.executable, 'tests/palette-cache.py'],
    *[['dbus-run-session', '--', sys.executable, f'tests/{name}.py'] for name in
      ('bluetooth', 'notifications', 'session-events', 'dock-ui')],
]
native_ui_tests = (
    'settings',
    'activity-header-ui', 'dock-balance-ui', 'dock-bindings', 'dock-contour-gl',
    'dock-corrections', 'dock-data', 'dock-identity', 'dock-input', 'dock-media',
    'dock-order-ui', 'focus-countdown-ui', 'island-appearance-ui', 'island-controls-ui',
    'island-geometry-ui', 'island-polish-ui', 'power-menu-ui', 'provider-privacy-ui', 'tray-hover-ui',
)
native_ui_commands = [[sys.executable, '-u', f'tests/{name}.py'] for name in native_ui_tests]
commands.extend(native_ui_commands)
for command in commands:
    print('CHECK ' + ' '.join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True, timeout=180 if command in native_ui_commands else 60)
spec = importlib.util.spec_from_file_location('session_control', ROOT / 'scripts/session-control.py')
session = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session)
session.validate_shell()
print('PASS all offline checks and QML validation')
