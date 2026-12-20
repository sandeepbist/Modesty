import base64
import hashlib
import io
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
from contextlib import contextmanager

from . import navigation


def position():
    data = json.loads(navigation.layout.hypr("-j","cursorpos"))
    if not isinstance(data,dict) or any(type(data.get(k)) is not int for k in ("x","y")):
        raise ValueError("Could not verify the pointer position.")
    return data["x"],data["y"]


class InputGuard:
    tolerance = 12

    def __init__(self, check):
        self.check = check
        self.expected = position()

    def stationary(self):
        if any(abs(a-b)>self.tolerance for a,b in zip(self.expected,position())):
            raise ValueError("Pointer moved. Stopped before the next input.")
        return True

    def __call__(self):
        return self.check() and self.stationary()


def frame_sender():
    source = Path(__file__).with_name("pointer-frame.c")
    cache = Path(os.getenv("XDG_CACHE_HOME") or Path.home()/".cache")/"modesty"/"window-context"
    cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    binary = cache/("frame-"+hashlib.sha256(source.read_bytes()).hexdigest()[:16])
    if not binary.exists():
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            output = Path(directory)/"frame"
            subprocess.run(["cc","-O2",str(source),"-lwayland-client","-o",str(output)],
                           check=True,capture_output=True,timeout=10)
            output.replace(binary)
    return binary


def pixels(image,x,y):
    from PIL import Image
    with Image.open(io.BytesIO(base64.b64decode(image,validate=True))) as screenshot:
        w,h = screenshot.size
        cx,cy = w*x//1000,h*y//1000
        return (w,h,screenshot.crop((cx-45,cy-18,cx+45,cy+18)).tobytes())


def click(image,x,y,current,check):
    move(image,x,y,current,check,click_after=True)


def move(image,x,y,current,check,*,click_after=False):
    if not image or any(type(v) is not int or not 0<v<1000 for v in (x,y)):
        raise ValueError("Invalid visual target.")
    sender = frame_sender()
    check()
    if pixels(image,x,y)!=pixels(current(),x,y):
        raise ValueError("The control moved. Pointer action cancelled.")
    window = navigation._target()
    bounds = _bounds(window)
    point = _point(bounds,x,y)
    with _frame(sender):
        _warp(window,bounds,point,check,verify=_PRESS if click_after else "")
    return point


_PRESS = 'if not hl.dispatch(hl.dsp.send_shortcut({window=selector,mods="",key="mouse:272"})).ok then return "refused" end'


def click_control(size, point, check, validate):
    window = navigation._target()
    bounds = _bounds(window)
    x,y = point
    if bounds[2:]!=size or not (0<=x<size[0] and 0<=y<size[1]):
        raise ValueError("Could not match the control to this window.")
    with _frame(frame_sender()):
        validate()
        _warp(window,bounds,(bounds[0]+x,bounds[1]+y),check,verify=_PRESS)


def _bounds(window):
    try:
        left,top = window["at"]
        width,height = window["size"]
    except (KeyError,TypeError,ValueError) as error:
        raise ValueError("Window dimensions unavailable.") from error
    if any(type(v) is not int for v in (left,top,width,height)) or min(width,height)<=0:
        raise ValueError("Window dimensions unavailable.")
    return left,top,width,height


def _point(bounds,x,y):
    left,top,width,height = bounds
    return left+width*x//1000,top+height*y//1000


def _cursor_at(point, tolerance=1):
    x,y = point
    return f"""
local active, pos = hl.get_active_window(), hl.get_cursor_pos()
if not active or active.address ~= window.address or not pos or math.abs(pos.x-({x}))>{tolerance}
    or math.abs(pos.y-({y}))>{tolerance} then return "changed" end
"""


def _warp(window,bounds,point,check,*,before="",verify="",end=None):
    left,top,width,height = bounds
    x,y = point
    geometry = f"""
if window.at.x ~= {left} or window.at.y ~= {top} or window.size.x ~= {width}
    or window.size.y ~= {height} then return "changed" end
"""
    if isinstance(check,InputGuard):
        before += _cursor_at(check.expected,check.tolerance)
    if end is not None:
        verify += _cursor_at(end)
    if not navigation._dispatch(window,f'cursor.move({{x={x},y={y}}})',check,
                                before=geometry+before,verify=_cursor_at(point)+verify):
        raise ValueError("Pointer action cancelled.")
    if isinstance(check,InputGuard):
        check.expected = end or point


def _drag_route(start,end):
    x1,y1 = start
    x2,y2 = end
    # Refuse overlap even when the compositor keeps keyboard focus on the target.
    return f"""
local first, last = hl.get_monitor_at({x1}, {y1}), hl.get_monitor_at({x2}, {y2})
if not window.accepts_input or not first or not last or not window.monitor
    or first.id ~= window.monitor.id or last.id ~= first.id then return "changed" end
for _, other in ipairs(hl.get_windows()) do
    if other.address ~= window.address and other.visible and not other.hidden
        and other.at.x <= {max(x1,x2)+1} and other.at.x + other.size.x >= {min(x1,x2)-1}
        and other.at.y <= {max(y1,y2)+1} and other.at.y + other.size.y >= {min(y1,y2)-1} then
        return "changed"
    end
end
"""


@contextmanager
def _frame(sender):
    with subprocess.Popen([str(sender),"--wait"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          bufsize=0) as device:
        try:
            if not select.select([device.stdout],[],[],2)[0] or device.stdout.read(1)!=b"+":
                raise ValueError("Could not prepare the pointer.")
            yield
            device.stdin.write(b"+")
            if device.wait(timeout=2):
                raise ValueError("Could not confirm the pointer frame.")
        finally:
            if device.poll() is None:
                device.kill()


def drag(image,x,y,end_x,end_y,current,check):
    if not image or any(type(v) is not int or not 0<v<1000 for v in (x,y,end_x,end_y)):
        raise ValueError("Invalid visual target.")
    if not check():
        raise ValueError("Pointer action cancelled.")
    window = navigation._target()
    bounds = _bounds(window)
    start,end = _point(bounds,x,y),_point(bounds,end_x,end_y)
    if start==end:
        raise ValueError("Drag needs two distinct points.")
    fresh = current()
    if any(pixels(image,a,b)!=pixels(fresh,a,b) for a,b in ((x,y),(end_x,end_y))):
        raise ValueError("A drag target moved. Pointer action cancelled.")

    ex,ey = end
    gesture = f"""
local up = hl.dsp.send_key_state({{window=selector,mods="",key="mouse:272",state="up"}})
local motion = hl.dsp.cursor.move({{x={ex},y={ey}}})
if not hl.dispatch(hl.dsp.send_key_state({{window=selector,mods="",key="mouse:272",state="down"}})).ok then
    return "refused"
end
local ok, result = pcall(hl.dispatch, motion)
if not hl.dispatch(up).ok or not ok or not result.ok then return "refused" end
"""
    with _frame(frame_sender()):
        _warp(window,bounds,start,check,before=_drag_route(start,end),verify=gesture,end=end)
    return end
