#!/usr/bin/env python3
"""Exercise the island accounts panel in a disposable Hyprland window."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MARKER = 'PASS Accounts overlay contract and keyboard'

if not os.environ.get('WAYLAND_DISPLAY'):
    print('SKIP AI Accounts Wayland panel: no Wayland display')
    raise SystemExit(0)

for motion in ('0', '1'):
    with tempfile.TemporaryDirectory(prefix='modesty-accounts-ui-') as directory:
        workspace = Path(directory)
        for name in ('components', 'modules', 'assets', 'theme', 'services', 'scripts'):
            (workspace / name).symlink_to(ROOT / name, target_is_directory=True)
        fixture = (ROOT / 'tests/fixtures/ai-accounts.qml').read_text()
        (workspace / 'shell.qml').write_text(fixture.replace('"../../modules/island"', '"modules/island"'))
        config = workspace / 'hyprland.lua'
        config.write_text('''hl.monitor({output="",mode="1000x760@60",position="0x0",scale=1})
    hl.config({misc={disable_watchdog_warning=true,disable_hyprland_logo=true,disable_splash_rendering=true},
               ecosystem={no_donation_nag=true,no_update_news=true},animations={enabled=false}})
    ''')
        env = dict(os.environ, QT_QPA_PLATFORM='wayland', MODESTY_PREVIEW='1', QS_NO_RELOAD_POPUP='1',
                   AQ_DRM_DEVICES='/dev/dri/modesty-no-kms', HYPRLAND_NO_SD_NOTIFY='1', HYPRLAND_NO_SD_VARS='1',
                   XDG_CONFIG_HOME=str(workspace / 'config'), XDG_STATE_HOME=str(workspace / 'state'),
                   XDG_DATA_HOME=str(workspace / 'data'), XDG_CACHE_HOME=str(workspace / 'cache'),
                   DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent-modesty-accounts-test-bus')
        with (workspace / 'compositor.log').open('w+') as log:
            compositor = subprocess.Popen(['Hyprland', '-c', str(config)], env=env, stdout=log, stderr=log)
            try:
                for _ in range(60):
                    instances = json.loads(subprocess.check_output(['hyprctl', 'instances', '-j'], timeout=3))
                    nested = next((instance for instance in instances if instance['pid'] == compositor.pid), None)
                    if nested or compositor.poll() is not None:
                        break
                    time.sleep(.1)
                if not nested or nested['instance'] == os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
                    log.seek(0)
                    raise AssertionError('Could not start isolated Hyprland\n' + log.read()[-2000:])
                env.update(WAYLAND_DISPLAY=nested['wl_socket'], HYPRLAND_INSTANCE_SIGNATURE=nested['instance'])
                for _ in range(40):
                    monitors = json.loads(subprocess.check_output(['hyprctl', 'monitors', '-j'], env=env, timeout=3))
                    if monitors:
                        break
                    time.sleep(.1)
                assert monitors and monitors[0]['hardwareDetails']['backend'] == 'wayland'
                result = subprocess.run(['quickshell', '--no-color', '-p', directory],
                                        env=dict(env, MODESTY_REDUCED_MOTION=motion),
                                        capture_output=True, text=True, timeout=20)
                output = result.stdout + result.stderr
                if result.returncode or MARKER not in output or any(
                        error in output for error in ('ReferenceError', 'TypeError', 'FAIL!')):
                    raise AssertionError(output)
                print(f'{MARKER} (reduced motion: {motion})')
            finally:
                compositor.terminate()
                try:
                    compositor.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    compositor.kill()
                    compositor.wait(timeout=5)
