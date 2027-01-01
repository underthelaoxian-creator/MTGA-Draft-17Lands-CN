"""Windows UI integration test, synthetic pack and disposable review files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import threading
from unittest.mock import MagicMock, patch

import ttkbootstrap as tb
from src.ui.styles import Theme
from src.ui.windows.overlay import CompactOverlay
from src.configuration import Configuration
from src.draft_ai import Engine


def run():
    root = tb.Window(themename="cyborg")
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *e: errors.append(e)
    Theme.apply(root, "Neutral")
    try:
        with TemporaryDirectory() as folder, patch("src.ui.windows.overlay.OverlayKeys"):
            app = MagicMock()
            scanner = app.orchestrator.scanner
            scanner.lock = threading.RLock()
            scanner.current_draft_id = "test"
            scanner.taken_cards = []
            scanner.cards_per_pick = 1
            scanner.number_of_players = 8
            scanner.retrieve_current_limited_event.return_value = ("SOS", "PremierDraft")
            scanner.retrieve_current_pack_and_pick.return_value = (1,1)
            scanner.set_data.get_data_by_id.return_value = []
            ids = list(Engine("SOS").by_id)[:14]
            scanner.retrieve_draft_history.return_value = [dict(Pack=1,Pick=1,Cards=ids)]
            overlay = CompactOverlay(root, app, Configuration(), lambda: None)
            overlay.withdraw()
            ai = overlay.ai_panel
            ai.session.folder = Path(folder)
            overlay.nav[4].invoke()
            end = time.monotonic() + 8
            while ai.result is None and time.monotonic() < end and not errors:
                root.update()
                time.sleep(.02)
            assert not errors, errors
            assert len(ai.table.get_children()) == 14, ai.status.cget("text")
            ai.model.set("JEPA-BD")
            ai.draw()
            scanner.taken_cards = ids[:1]
            ai.refresh()
            assert not ai.table.get_children()
            ai.pending.result(timeout=5)
            root.update()
            ai.review()
            win = ai.winfo_children()[-1]
            win.withdraw()
            body = win.winfo_children()[0]
            widgets = body.winfo_children()
            rating = [w for w in widgets if w.winfo_class()=="TCombobox"][-1]
            rating.current(1)
            widgets[-1].invoke()
            assert not errors, errors
            review = json.loads(next(Path(folder).glob("*.feedback")).read_text(encoding="utf8"))
            assert "多个合理选择" in review["1-1"]["JEPA-BD"]["rating"]
            print("PASS overlay, inference, switch, clearing, review, save")
    finally:
        root.destroy()


if __name__=="__main__":
    run()
