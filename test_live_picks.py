import unittest
from types import SimpleNamespace
from src.ui.live_picks import LivePicks, card_colors, last_seen, mana_text, columns


class TestPickTable(unittest.TestCase):
    def setUp(self):
        self.card = {"deck_colors":{"All Decks":{"alsa":2.34}, "WU":{"alsa":0,"gihwr":0}}}
        self.rec = SimpleNamespace(card_name="Test", contextual_score=-1.5)
        self.view = SimpleNamespace(data=({"Test":self.card},), color_filter="WU",
                                    sort_stat="alsa", descending=False)

    def test_last_seen_without_win_data(self):
        self.assertEqual(last_seen(self.card,"WU"), 2.34)
        self.assertEqual(LivePicks._sort_value(self.view,self.rec),(0,2.34))

    def test_missing_last(self):
        self.card["deck_colors"]["All Decks"]["alsa"]=0
        for order in [True,False]:
            self.view.descending=order
            self.assertEqual(LivePicks._sort_value(self.view,self.rec),(1,0))

    def test_score_without_win_data(self):
        self.view.sort_stat="score"
        self.assertEqual(LivePicks._sort_value(self.view,self.rec),(0,-1.5))
        self.view.descending=True
        self.assertEqual(LivePicks._sort_value(self.view,self.rec),(0,1.5))

    def test_cost(self):
        self.assertEqual(mana_text({"mana_cost":"{X}{W/U} // {2}{R}"}),"X W/U // 2 R")
        self.assertEqual(mana_text({"types":["Land"]}),"—")
        self.assertEqual(mana_text({"mana_cost":"{0}"}),"0")
        self.assertEqual(card_colors({"colors":["U","R"]}),["U","R"])
        self.assertEqual(card_colors({"colors":[],"mana_cost":"{3}"}),[])

    def test_columns(self):
        for w in (367, 563, 564, 667, 900):
            bounds=columns(w)
            for key,(a,b) in bounds.items():
                obj=SimpleNamespace(heading=SimpleNamespace(winfo_width=lambda:w))
                self.assertEqual(LivePicks._stat_at(obj, (a+b)/2),key)
            self.assertIsNone(LivePicks._stat_at(obj, 12))
