"""Record a nested Hyprland monitor through the real ScreenCast portal."""
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import time

from PIL import Image


def capture(directory, environment, monitor):
    directory.mkdir()
    config = directory/'config'
    (config/'hypr').mkdir(parents=True)
    picker = directory/'picker'
    selection = shlex.quote('[SELECTION]/screen:'+monitor)
    picker.write_text(f'#!/bin/sh\nprintf "%s\\n" {selection}\n')
    picker.chmod(0o700)
    (config/'hypr'/'xdph.conf').write_text(f'screencopy {{\n custom_picker_binary = {picker}\n}}\n')
    socket = Path(environment['XDG_RUNTIME_DIR'])/environment['WAYLAND_DISPLAY']
    with tempfile.TemporaryDirectory(prefix='modesty-portal-') as runtime:
        address = 'unix:path='+runtime+'/bus'
        env = dict(environment, WAYLAND_DISPLAY=str(socket), XDG_RUNTIME_DIR=runtime,
                   PIPEWIRE_RUNTIME_DIR=runtime, XDG_CONFIG_HOME=str(config),
                   XDG_CURRENT_DESKTOP='Hyprland', XDG_SESSION_TYPE='wayland',
                   GIO_USE_VFS='local', GVFS_DISABLE_FUSE='1',
                   DBUS_SESSION_BUS_ADDRESS=address,
                   DBUS_SYSTEM_BUS_ADDRESS='unix:path='+runtime+'/no-system-bus')
        processes = []

        def launch(name, *command):
            with (directory/(name+'.log')).open('w') as log:
                processes.append(subprocess.Popen(command, env=env, stdout=log,
                                                  stderr=subprocess.STDOUT, start_new_session=True))

        def wait_for(path):
            deadline = time.monotonic()+8
            while not path.exists():
                if time.monotonic() >= deadline or any(p.poll() is not None for p in processes):
                    raise RuntimeError(f'Portal fixture did not create {path.name}. See {directory}')
                time.sleep(.05)

        try:
            launch('bus', 'dbus-daemon', '--session', '--nofork', '--address='+address)
            wait_for(Path(runtime)/'bus')
            launch('pipewire', 'pipewire')
            wait_for(Path(runtime)/'pipewire-0')
            launch('wireplumber', 'wireplumber')
            launch('hyprland-portal', '/usr/lib/xdg-desktop-portal-hyprland')
            launch('portal', '/usr/lib/xdg-desktop-portal', '--verbose')
            with (directory/'receiver.log').open('w') as log:
                subprocess.run([sys.executable, __file__, str(directory)], env=env, check=True,
                               stdout=log, stderr=subprocess.STDOUT, timeout=40)
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=4)
    return sorted(directory.glob('frame-*.png'))


def receive(directory):
    import gi
    gi.require_version('Gst', '1.0')
    gi.require_version('GstVideo', '1.0')
    from gi.repository import Gio, GLib, Gst, GstVideo

    portal = 'org.freedesktop.portal.Desktop'
    desktop = '/org/freedesktop/portal/desktop'
    screencast = 'org.freedesktop.portal.ScreenCast'
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    sender = bus.get_unique_name()[1:].replace('.', '_')

    def request(method, signature, *prefix, **options):
        token = 'modesty'+method
        path = desktop+'/request/'+sender+'/'+token
        results = []
        subscription = bus.signal_subscribe(
            portal, 'org.freedesktop.portal.Request', 'Response', path, None,
            Gio.DBusSignalFlags.NONE, lambda *args: results.append(args[5].unpack()))
        try:
            options['handle_token'] = GLib.Variant('s', token)
            response = bus.call_sync(portal, desktop, screencast, method,
                                     GLib.Variant(signature, (*prefix, options)),
                                     GLib.VariantType.new('(o)'), Gio.DBusCallFlags.NONE, 10000)
            assert response.unpack() == (path,), (method, response)
            context = GLib.MainContext.default()
            deadline = time.monotonic()+10
            while not results and time.monotonic() < deadline:
                while context.pending():
                    context.iteration(False)
                time.sleep(.02)
            assert results and results[0][0] == 0, (method, results)
            return results[0][1]
        finally:
            bus.signal_unsubscribe(subscription)

    Gst.init(None)
    session = request('CreateSession', '(a{sv})', session_handle_token=GLib.Variant('s', 'modesty'))['session_handle']
    request('SelectSources', '(oa{sv})', session, types=GLib.Variant('u', 1), cursor_mode=GLib.Variant('u', 2))
    selection = request('Start', '(osa{sv})', session, '')
    node, source = selection['streams'][0]
    assert source['source_type'] == 1, source
    print(selection, flush=True)
    reply, fds = bus.call_with_unix_fd_list_sync(
        portal, desktop, screencast, 'OpenPipeWireRemote', GLib.Variant('(oa{sv})', (session, {})),
        GLib.VariantType.new('(h)'), Gio.DBusCallFlags.NONE, 10000, None)
    fd = fds.get(reply.unpack()[0])
    pipeline = Gst.parse_launch(f'pipewiresrc fd={fd} path={node} ! '
                                'video/x-raw,format=(string){BGRx,RGBx,BGRA,RGBA} ! '
                                'appsink name=receiver sync=false drop=true max-buffers=1')
    receiver = pipeline.get_by_name('receiver')
    pipeline.set_state(Gst.State.PLAYING)
    try:
        for index in range(5):
            sample = receiver.emit('try-pull-sample', 4*Gst.SECOND)
            assert sample is not None, pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
            info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
            fmt = info.finfo.name.upper()
            buffer = sample.get_buffer()
            pixels = buffer.extract_dup(0, buffer.get_size())
            image = Image.frombytes('RGBA' if fmt.endswith('A') else 'RGB', (info.width, info.height),
                                    pixels, 'raw', fmt, info.stride[0])
            image.convert('RGB').save(directory/f'frame-{index}.png')
    finally:
        pipeline.set_state(Gst.State.NULL)
        bus.call_sync(portal, session, 'org.freedesktop.portal.Session', 'Close',
                      None, None, Gio.DBusCallFlags.NONE, 5000)


if __name__ == '__main__':
    receive(Path(sys.argv[1]))
