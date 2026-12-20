import sys
from pathlib import Path
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from luma import destinations as dest

TARGET={"class":"gallery","title":"Results","address":"0x01","stableId":"ab","pid":15}
BROWSER=dict(TARGET,**{"class":"browser","title":"Notebook"})
CAPS={"browsers":{"browser.desktop":"Browser"},"managers":{"archive.desktop":"Archive"},"places":["home","pictures"]}


class Destinations(unittest.TestCase):
    def setUp(self):
        self.focus=self.enterContext(patch.object(dest.access,"focused",return_value=TARGET))
        self.enterContext(patch.object(dest.layout,"identities",side_effect=lambda i:{i.split(".")[0]}))
        self.guard=Mock(return_value=True)
        self.launch=self.enterContext(patch.object(dest,"launch"))
        self.open=self.enterContext(patch.object(dest.computer,"open_target",return_value=BROWSER))
        self.enterContext(patch.object(dest,"places",return_value={"home":Path("/test"),"pictures":Path("/test/Photo folder")}))
        self.enterContext(patch.object(dest,"observed",return_value=None))

    def request(self,kind,value="",app=""):
        return dest.run(dict(kind=kind,value=value,id=app),CAPS,TARGET,self.guard)

    def test_resolve_places_and_websites_without_shell(self):
        self.request("folder","pictures")
        self.launch.assert_called_once_with("archive.desktop","file:///test/Photo%20folder")
        self.request("web","https://www.wikipedia.org/","browser.desktop")
        self.launch.assert_called_with("browser.desktop","https://www.wikipedia.org/")

    def test_wrong_role_unlisted_place_focus_loss_and_stop(self):
        for args in (("folder","../Pictures"),("web","https://example.org","archive.desktop")):
            with self.assertRaises(ValueError): self.request(*args)
        self.focus.return_value=BROWSER
        with self.assertRaises(ValueError): self.request("folder","home")
        self.focus.return_value=TARGET
        self.guard.return_value=False
        with self.assertRaises(ValueError): self.request("web","https://example.org")
        self.launch.assert_not_called()

    def test_new_tab_enters_only_requested_text_without_submit(self):
        self.focus.return_value=BROWSER
        field=Mock(path="/1", **{"app.bus_name":":1.10"})
        state=({"new"},field)
        with patch.object(dest.navigation,"press") as press,patch.object(dest,"tab_state",side_effect=[({"old"},None),state,state]), \
                patch.object(dest.access,"write") as write:
            write.side_effect=lambda node,value,check:check()
            reply,_=self.request("tab","snowflakes")
            press.assert_called_once()
            self.assertEqual(press.call_args.args[0],"new_tab")
            self.assertEqual(write.call_args.args[:2],(field,"snowflakes"))
            self.assertNotIn("snowflakes",reply)
            self.launch.assert_not_called()

    def test_unhandled_shortcut_leaves_old_blank_field_intact(self):
        self.focus.return_value=BROWSER
        with patch.object(dest.navigation,"press"),patch.object(dest.time,"sleep"), \
                patch.object(dest,"tab_state",return_value=({"old"},Mock(path="/1", **{"app.bus_name":":1.10"}))), \
                patch.object(dest.access,"write") as write:
            with self.assertRaisesRegex(ValueError,"verify"):
                self.request("tab","snowflakes")
            write.assert_not_called()

    def test_default_browser_wins_over_other_focused_browser(self):
        from gi.repository import Gio
        default=Mock()
        default.get_id.return_value="other.desktop"
        with patch.object(Gio.AppInfo,"get_default_for_type",return_value=default):
            apps=CAPS["browsers"] | {"other.desktop":"Other"}
            self.assertEqual(dest.choose(apps,"browsers","",BROWSER),"other.desktop")

    def test_focus_change_after_shortcut_stops_before_writing(self):
        self.focus.return_value = dict(BROWSER, stableId="cc")
        with patch.object(dest.navigation,"press"), patch.object(dest.access,"write") as write:
            with self.assertRaisesRegex(ValueError,"Focus changed"):
                self.request("tab","snowflakes")
            write.assert_not_called()


if __name__=="__main__":
    unittest.main()
