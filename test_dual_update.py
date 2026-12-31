from types import SimpleNamespace
import unittest
from unittest.mock import patch, MagicMock
from src import cn_update as u


class TestChannels(unittest.TestCase):
    def test_download_periods(self):
        from src import constants as c
        self.assertEqual(len(c.DOWNLOAD_PERIODS), 7)
        self.assertEqual(set(c.DOWNLOAD_PERIODS.values()), set(c.TIME_PERIOD_OPTIONS.values()))
        for label, value in c.TIME_PERIOD_OPTIONS.items():
            cn = c.download_period_label(value)
            self.assertIn(cn, c.DOWNLOAD_PERIODS)
            self.assertEqual(c.time_period_value(cn), value)
            self.assertEqual(c.time_period_value(label), value)
        self.assertEqual(c.TIME_PERIOD_RECENT_PICKS, c.time_period_value("最近一周"))
        self.assertEqual(c.time_period_value("未知"), "ALL_TIME")

    def test_tag(self):
        with patch.object(u.requests, "get") as get:
            response = get.return_value.__enter__.return_value
            response.is_redirect = True
            for tag, version in [("MTGA_Draft_Tool_V0441","4.41"),("MTGA_Draft_Tool_V0440","4.40"),("v4.41","4.41"),("v4.40.1","4.40.1"),("V0500","5.00")]:
                response.headers={"Location":"https://github.com/unrealities/MTGA_Draft_17Lands/releases/tag/"+tag}
                self.assertEqual(u.official_version(),version)

    def test_fallback(self):
        with patch.object(u.requests, "get") as get:
            response = get.return_value.__enter__.return_value
            response.is_redirect=False
            response.json.return_value={"tag_name":"MTGA_Draft_Tool_V0440"}
            self.assertEqual(u.official_version(),"4.40")
            response.json.return_value={"tag_name":"v4.41","prerelease":True}
            with self.assertRaises(ValueError):
                u.official_version()

    def test_channel_failures(self):
        info=dict(version="4.40",build=u.BUILD)
        with patch.object(u,"official_version",side_effect=TimeoutError),patch.object(u,"latest",return_value=info):
            self.assertEqual(u.query_versions(u.REPO),(None,info))
        with patch.object(u,"official_version",return_value="4.41"),patch.object(u,"latest",side_effect=ValueError):
            self.assertEqual(u.query_versions(u.REPO),("4.41",None))

    def exercise(self, original, info, manual=False):
        root=MagicMock()
        root.after.side_effect=lambda ms,fn,*args:fn(*args)
        menu=SimpleNamespace(root=root)
        with patch.object(u,"query_versions",return_value=(original,info)),patch.object(u.threading,"Thread") as thread,patch.object(u.messagebox,"showinfo") as show,patch.object(u.messagebox,"askyesno",return_value=False) as ask,patch.object(u,"download") as dl:
            u.check(menu,manual)
            thread.call_args.kwargs["target"]()
            dl.assert_not_called()
            self.assertFalse(menu.cn_busy)
            return show,ask

    def test_no_popup_if_current(self):
        show,ask=self.exercise(u.APPLICATION_VERSION,dict(version=u.APPLICATION_VERSION,build=u.BUILD))
        show.assert_not_called()
        ask.assert_not_called()

    def test_manual(self):
        show,ask=self.exercise("4.40",dict(version="4.40",build=u.BUILD),True)
        for name in ("当前汉化版","最新原版","最新汉化版"):
            self.assertIn(name,show.call_args.args[1])

    def test_upstream_only(self):
        show,ask=self.exercise("99.99",dict(version=u.APPLICATION_VERSION,build=u.BUILD))
        self.assertIn("等待",show.call_args.args[1])
        ask.assert_not_called()

    def test_cn_update_still_offered(self):
        show,ask=self.exercise(None,dict(version="4.41",build=u.BUILD+1,size=100))
        ask.assert_called_once()
        self.assertEqual(ask.call_args.kwargs["default"],"no")
        show.assert_not_called()

    def test_cn_unverified(self):
        show,ask=self.exercise(u.APPLICATION_VERSION,None,True)
        self.assertIn("未能获取或验证",show.call_args.args[1])
        ask.assert_not_called()
