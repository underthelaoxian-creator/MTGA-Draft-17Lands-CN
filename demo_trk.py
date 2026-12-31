import os,sys,tkinter as tk,time,json,random
from pathlib import Path
base=Path(__file__).resolve().parent
os.chdir(base)
os.environ["MTGA_DRAFT_TOOL_CONFIG_DIR"]=str(base/"模拟设置")
from unittest.mock import MagicMock
from PIL import ImageGrab
import ctypes
import ttkbootstrap as tb
from src.ui.styles import Theme
from src.ui.windows.overlay import CompactOverlay
from src.configuration import Configuration
from src.dataset import Dataset
from src.set_metrics import SetMetrics
from src.advisor.engine import DraftAdvisor
from src.card_names import chinese_name
from src.utils import Result
from src.ui.live_picks import score_lines
from src.ui.overlay_keys import set_passthrough
root=tb.Window(themename="cyborg")
root.withdraw()
Theme.apply(root, 'Neutral')
try:
 for code in ['TRK']:
    ds=Dataset()
    from src.cn_update import BUILD
    assert ds.open_file(str(next(d for d in (base/f'release-cn-{BUILD}/Sets',base/'Sets',base.parent/'Sets') if (d/'TRK_PremierDraft_All_Data.json').exists())/(code+'_PremierDraft_All_Data.json')))==Result.VALID
    catalog={v['name']:v for v in ds.get_card_ratings().values()}
    m=SetMetrics(ds)
    cands=[v for v in catalog.values() if v.get('deck_colors',{}).get('All Decks',{}).get('samples',0)>50 and 'Land' not in v.get('types',[])]
    rng=random.Random(14 if "--check" in sys.argv else None)
    pool=[]
    def booster():
        rare="mythic" if rng.random()<.125 else "rare"
        return [v for rarity,n in (("common",10),("uncommon",3),(rare,1)) for v in rng.sample([c for c in cands if c['rarity']==rarity],n)]
    packs=[booster() for _ in range(8)]
    pack=packs[0]
    advisor=DraftAdvisor(m,pool)
    app=MagicMock()
    app.vars={k:tk.StringVar(root,value=v) for k,v in zip(['selected_event','selected_group','deck_filter'],['PremierDraft','All','自动'])}
    app.deck_filter_map={'全部':'All Decks','白蓝':'WU','自动':'Auto'}
    app.active_advisor=advisor
    scanner=app.orchestrator.scanner
    scanner.set_data=ds
    scanner.retrieve_current_pack_and_pick.return_value=(2,5)
    scanner.retrieve_taken_cards.return_value=pool
    scanner.retrieve_current_missing_cards.return_value=[]
    config=Configuration()
    seen={}

    from src.constants import DECK_COLORS
    app.deck_filter_map={CompactOverlay._color_title(k):k for k in ["Auto"]+DECK_COLORS}
    overlay=CompactOverlay(root,app,config,root.destroy)
    overlay.notebook.select(overlay.tab_pack)
    pan=overlay.advisor_panel
    pan.detail_hint="选中后按回车抓取"
    round_no=1
    def refresh(*args):
        global advisor,recs
        advisor=DraftAdvisor(m,pool)
        app.active_advisor=advisor
        pick=15-len(pack)
        scanner.retrieve_current_pack_and_pick.return_value=(round_no,pick)
        recs=advisor.evaluate_pack(pack,pick,round_no)
        colors="".join(k for k in "WUBRG" if k in advisor.main_colors[:2])
        signals={k:sum(max(0,c["deck_colors"]["All Decks"]["gihwr"]-52) for c in pack if k in c["colors"]) for k in "WUBRG"}
        earlier=seen.get(id(pack),[])
        scanner.retrieve_current_missing_cards.return_value=[c for c in earlier if c not in pack]
        overlay.update_data(pack,[colors or "All Decks"],m,{},pick,recs,[],signals)
        overlay.lbl_info.configure(text=f"星际迷航 · 模拟 CN-{BUILD}")
    def take(event=None):
        global packs,pack,round_no
        if not pack: return
        if overlay.notebook.select()==str(overlay.tab_pack):
            tree=overlay.tree
            if not tree.selection() or overlay.focus_get() is overlay.missing_tree:return
            name=tree.item(tree.selection()[0],"text")
        elif overlay.notebook.select()==str(overlay.tab_advisor):
            name=pan.selected
        else:return
        choice=next((v for v in pack if v["name"]==name),None)
        if not choice:return
        from src.ui.components import CardToolTip
        tip = CardToolTip._active_tooltip
        if tip and tip.winfo_exists():
            tip._close()
        pool.append(choice)
        pack.remove(choice)
        seen[id(pack)]=pack.copy()
        for other in packs[1:]:
            other.remove(max(other,key=lambda c:c["deck_colors"]["All Decks"]["gihwr"]+rng.gauss(0,3)))
        if not pack:
            seen.clear()
            round_no+=1
            if round_no>3:
                overlay.notebook.select(overlay.tab_pool)
                overlay.lbl_status.configure(text="轮抽完成")
                overlay.current_pool_cards=pool[:]
                overlay.update_data([],[],m,{},14,[],[],{})
                overlay.lbl_status.configure(text="轮抽完成")
                return
            packs=[booster() for _ in range(8)]
        else:
            step=-1 if round_no==2 else 1
            packs=packs[step:]+packs[:step]
        pack=packs[0]
        refresh()
    app.orchestrator.refresh_callback=refresh
    refresh()
    app.vars["deck_filter"].trace_add("write",refresh)
    overlay.bind("<Return>",take)
    overlay.bind("<Escape>",lambda e:root.destroy())
    overlay.after(350,lambda:overlay.hint.configure(text="模拟抓牌   ·   回车抓取   /   Esc 退出"))
    pan.canvas.bind("<Button-1>",lambda e:pan.canvas.focus_set(),add="+")
    overlay.after(300,overlay.tree.focus_force)
    if "--check" in sys.argv:
        def pump():
            for _ in range(8):
                root.update()
                time.sleep(.035)
        pump()
        hwnd=ctypes.windll.user32.GetAncestor(overlay.winfo_id(),2)
        def shot(file):
            pump()
            ImageGrab.grab(window=hwnd).save(file)
        shot("补充包预览.png")
        from unittest.mock import patch
        with patch("src.ui.windows.overlay.CardToolTip.create") as tip:
            tree=overlay.tree
            c=tree.pack_labels.cells[1]
            for ev in ("<ButtonPress-1>","<ButtonRelease-1>"):
                c.event_generate(ev,x=22,y=28)
            pump()
            assert tree.selection()==(tree.get_children()[1],), tree.selection()
            assert tip.call_args.args[1]["name"]==tree.item(tree.selection()[0],"text")
            tree.event_generate("<Return>")
            pump()
            assert len(pool)==1
        
        print(overlay.geometry(),overlay.tree.bbox(overlay.tree.get_children()[0],"name"))
        assert overlay.winfo_width()==460
        overlay.tree.yview_moveto(1)
        pump()
        overlay.tree.yview_moveto(0)
        pump()
        for i in range(1,42):
            t=overlay.tree
            t.focus_set()
            t.selection_set(t.get_children()[0])
            take()
            root.update()
            if i==9:
                shot("回传预览.png")
                assert len(overlay.missing_tree.get_children())==7
        assert len(pool)==42
        print("PASS")
        root.destroy()
    else:
        root.mainloop()
finally:
 pass
