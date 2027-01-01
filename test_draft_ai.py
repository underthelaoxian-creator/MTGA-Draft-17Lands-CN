import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import unittest
import numpy as np
from src.ai_session import Session, snapshot, evaluate, resolve
from src.draft_ai import Engine, MODELS, ROOT


class SnapshotTests(unittest.TestCase):
    def test_history_is_copied(self):
        history = [{"Pack":1,"Pick":1,"Cards":[11,22]}]
        scanner = SimpleNamespace(lock=threading.RLock(), taken_cards=[], current_draft_id="private",
            cards_per_pick=1, number_of_players=8, retrieve_current_limited_event=lambda: ("SOS","PremierDraft"),
            retrieve_current_pack_and_pick=lambda:(1,1), retrieve_draft_history=lambda:history)
        state = snapshot(scanner)
        history[0]["Cards"].append(33)
        self.assertEqual(state[5][1,1], ("11","22"))
        self.assertNotIn("private",str(state))

    def test_unsupported_and_unknown(self):
        for kind in [("TradDraft",1,8), ("PremierDraft",2,4), ("QuickDraft",1,8)]:
            r=Session().update(("SOS",kind,1,1,"x",{},[]),{},"N21")
            self.assertIsNone(r[1])
        engine=SimpleNamespace(by_id={},by_name={"Magus of the Library":3})
        self.assertEqual(resolve(engine,"1",{"1":"Magus of the Library"}),3)
        with self.assertRaises(ValueError):
            resolve(engine,"1",{})

    def test_missing_and_tail(self):
        engine=SimpleNamespace(width=14)
        for pick,prev in [(2,[]),(2,["1"]),(9,["1"]*8),(1,["1"])]:
            with self.assertRaises(ValueError):
                evaluate(engine,1,pick,{},prev,{})

    def test_no_peeking_at_next_pack(self):
        engine=SimpleNamespace(width=3,by_id={"1":0,"2":1,"3":2},names=["a","b","c"],
                               predict=lambda p,h,c:{"N21":np.array([.1,.9])})
        result=evaluate(engine,1,1,{(1,1):["1","2","2"],(1,2):["unknown"]},[],{})
        self.assertEqual(result["N21"][0],["b",.9])


@unittest.skipUnless((ROOT/"ai-data/SOS.npz").exists() and (ROOT/"ai-data/models.npz").exists(),
                     "optional AI packs not installed")
class PackTests(unittest.TestCase):
    def test_full_draft(self):
        with TemporaryDirectory() as folder:
            session=Session(Path(folder))
            engine=Engine("SOS")
            session.engine=engine
            session.code="SOS"
            pool=list(engine.by_id)[:14]
            packs={};picks=[]
            for b in range(1,4):
                for t in range(1,15):
                    packs[b,t]=pool[t-1:]
                    state=("SOS",("PremierDraft",1,8),b,t,"demo",packs,picks)
                    _,result,path=session.update(state,{},"N21")
                    if t<=8:
                        self.assertEqual(tuple(result),MODELS)
                        for values in result.values():
                            self.assertAlmostEqual(sum(x[1] for x in values),1,places=5)
                    else:
                        self.assertIsNone(result)
                    picks.append(pool[t-1])
            session.update(state,{},"N21")
            log=json.loads(path.read_text(encoding="utf8"))
            self.assertEqual(len(log["turns"]),24)
            self.assertEqual(len(log["picks"]),42)
            self.assertEqual(len(log["packs"]),42)
            self.assertTrue(all("choice" in v for v in log["turns"].values()))
            self.assertEqual(log["turns"]["1-1"]["choice"],engine.names[engine.by_id[pool[0]]])
