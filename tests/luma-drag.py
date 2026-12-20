import base64
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from luma import pointer

WINDOW = dict(address="0x1",stableId="a1",pid=17,at=[-640,40],size=[600,400])


def image(changed=None):
    screenshot = Image.new("RGB",(600,400))
    if changed:
        screenshot.putpixel(changed,(255,255,255))
    with BytesIO() as output:
        screenshot.save(output,"PNG")
        return base64.b64encode(output.getvalue()).decode()


class Drag(unittest.TestCase):
    def setUp(self):
        self.capture = Mock(return_value=image())
        self.guard = Mock(return_value=True)
        self.enterContext(patch.object(pointer.navigation,"_target",return_value=WINDOW))
        self.dispatch = self.enterContext(patch.object(pointer.navigation,"_dispatch"))
        self.process = self.enterContext(patch.object(pointer,"_frame"))
        self.enterContext(patch.object(pointer,"frame_sender"))

    def drag(self,x=200,y=250,end_x=800,end_y=500):
        return pointer.drag(image(),x,y,end_x,end_y,self.capture,self.guard)

    def test_bad_coordinate_or_cancelled_request_never_dispatches(self):
        for invalid in (0,1000,-1,True,2.0,None):
            with self.assertRaises(ValueError):
                self.drag(end_x=invalid)
        with self.assertRaises(ValueError):
            self.drag(end_x=200,end_y=250)
        self.guard.return_value = False
        with self.assertRaises(ValueError):
            self.drag()
        self.capture.assert_not_called()
        self.dispatch.assert_not_called()
        self.process.assert_not_called()

    def test_stale_source_or_destination_never_dispatches(self):
        for point in ((120,100),(480,200)):
            self.capture.return_value = image(point)
            with self.assertRaises(ValueError):
                self.drag()
        self.dispatch.assert_not_called()
        self.process.assert_not_called()

    def test_same_window_drag_is_one_dispatch_with_a_guaranteed_release(self):
        self.dispatch.side_effect = lambda window,action,check,**kwargs: check()
        self.assertEqual(self.drag(),(-160,240))
        self.dispatch.assert_called_once()
        call = self.dispatch.call_args
        self.assertEqual(call.args[:2],(WINDOW,"cursor.move({x=-520,y=140})"))
        self.assertIn("window.accepts_input",call.kwargs["before"])
        code = call.kwargs["verify"]
        self.assertLess(code.index("hl.get_cursor_pos()"),code.index('state="down"'))
        self.assertIn("cursor.move({x=-160,y=240})",code)
        self.assertEqual(code.count('window=selector,mods="",key="mouse:272"'),2)
        self.assertLess(code.index('state="down"'),code.index("pcall(hl.dispatch, motion)"))
        self.assertLess(code.index("pcall(hl.dispatch, motion)"),code.index("hl.dispatch(up)"))
        self.guard.side_effect = [True,False]
        with self.assertRaises(ValueError):
            self.drag()

    def test_only_a_verified_warp_advances_the_expected_cursor(self):
        with patch.object(pointer,"position",return_value=(-310,170)) as position:
            self.guard = pointer.InputGuard(self.guard)
            self.dispatch.side_effect = lambda window,action,check,**kwargs: check()
            end = self.drag()
            self.assertIn("math.abs(pos.x-(-310))>12",self.dispatch.call_args.kwargs["before"])
            self.assertIn("math.abs(pos.x-(-160))>1",self.dispatch.call_args.kwargs["verify"])
            position.return_value = end
            self.assertTrue(self.guard())
            self.dispatch.side_effect = None
            self.dispatch.return_value = False
            with self.assertRaises(ValueError):
                self.drag(end_y=750)
            self.assertTrue(self.guard())
            position.return_value = (-160,340)
            with self.assertRaisesRegex(ValueError,"Pointer moved"):
                self.guard()


if __name__=="__main__":
    unittest.main()
