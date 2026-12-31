import os,sys,tkinter as tk,time,json,random
from pathlib import Path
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
 for code in ['TDM']:
    ds=Dataset()
    assert ds.open_file(str(Path('../Sets')/(code+'_PremierDraft_All_Data.json')))==Result.VALID
    catalog={v['name']:v for v in ds.get_card_ratings().values()}
    print(code,len(catalog),'miss:',[c for c in catalog if chinese_name(c)==c][:10])
    m=SetMetrics(ds)
    cands=[v for v in catalog.values() if v.get('deck_colors',{}).get('All Decks',{}).get('samples',0)>50 and 'Land' not in v.get('types',[])]
    print(len(cands),[(v['name'],chinese_name(v['name'])) for v in cands[5:12]])
    rng=random.Random(80)
    pool=rng.sample([v for v in cands if v['colors'] and set(v['colors'])<=set('WU')],18)
    advisor=DraftAdvisor(m,pool)
    pack=rng.sample(cands,9)+[catalog[n] for n in ['Ugin, Eye of the Storms','Bloomvine Regent','Defibrillating Current']]
    recs=advisor.evaluate_pack(pack,5,2)
    print([(r.card_name,r.contextual_score,r.reasoning) for r in recs[:3]])
    app=MagicMock()
    app.vars={k:tk.StringVar(root,value=v) for k,v in zip(['selected_event','selected_group','deck_filter'],['PremierDraft','All','All Decks'])}
    app.active_advisor=advisor
    scanner=app.orchestrator.scanner
    scanner.set_data=ds
    from src.log_scanner import ArenaScanner
    scanner._has_win_rate = ArenaScanner._has_win_rate
    app.deck_filter_map=ArenaScanner.retrieve_color_win_rate(scanner,"codes")
    assert "BG" in app.deck_filter_map.values()
    scanner.retrieve_current_pack_and_pick.return_value=(2,5)
    scanner.retrieve_taken_cards.return_value=pool
    scanner.retrieve_current_missing_cards.return_value=[]
    config=Configuration()
    config.settings.overlay_geometry="368x628+50+50"
    overlay=CompactOverlay(root,app,config,lambda:None)
    def refresh(*args):
        overlay.update_data(pack,['WU'],m,{},5,recs,[],{'W':8,'U':13,'B':2,'R':1,'G':6})
    app.vars["deck_filter"].trace_add("write",refresh)
    refresh()
    overlay.set_opacity(100,False)
    def pump():
        for _ in range(14):
            root.update()
            time.sleep(.02)
    pump()
    pan=overlay.advisor_panel
    canvas=pan.canvas

    hwnd=ctypes.windll.user32.GetAncestor(overlay.winfo_id(),2)
    from src.ui.live_picks import columns,last_seen
    def sort(key):
        a,b=columns(pan.heading.winfo_width())[key]
        pan.heading.event_generate('<Button-1>', x=int((a+b)/2),y=15)
        pump()
        assert pan.sort_stat==key
    assert overlay.winfo_width()==460
    def check_layout():
        headings=[pan.heading.itemcget(i,'text') for i in pan.heading.find_all() if pan.heading.type(i)=='text']
        assert [h.rstrip('▼▲↕') for h in headings[1:]] == ['推荐分','末见抓位','上手胜率','胜率提升']
        items=canvas.find_withtag('card:Ugin, Eye of the Storms')
        coords=[canvas.coords(i) for i in items if canvas.type(i)=='text']
        assert coords[0][1]<coords[1][1]<coords[2][1] and coords[2][0]==12
    def check_wheel(target, area):
        area.yview_moveto(0)
        pump()
        assert area.yview()[1] < 1
        target.event_generate("<MouseWheel>", delta=-120, x=4, y=5)
        pump()
        assert area.yview()[0] > 0
        target.event_generate("<MouseWheel>", delta=120, x=4, y=5)
        pump()
        assert area.yview()[0] == 0
    check_layout()
    check_wheel(canvas, canvas)
    check_wheel(pan.scroll, canvas)
    sort('score')
    assert pan.descending
    values=[r.contextual_score for r in pan.visible_recs]
    assert values==sorted(values,reverse=True)
    ImageGrab.grab(window=hwnd).save('实战预览.png')
    from unittest.mock import patch
    browser = pan.score_browser
    def click_score(row):
        a,b = columns(canvas.winfo_width())["score"]
        canvas.event_generate("<Button-1>", x=int((a+b)/2), y=int((row+.5)*pan.row_height))
        pump()
        assert browser.name == pan.visible_recs[row].card_name == pan.selected
        assert browser.window.steps[-1].amount == f"{pan.visible_recs[row].contextual_score:.1f}"
    def capture_score(filename):
        view=browser.window
        for tag in ("amount", "reason"):
            items=view.body.find_withtag(tag)
            assert len(items)==7
            for i in items:
                left,top,right,bottom=view.body.bbox(i)
                assert 0 <= left < right <= view.body.winfo_width(), (tag,view.body.bbox(i))
        ImageGrab.grab(window=ctypes.windll.user32.GetAncestor(view.winfo_id(),2)).save(filename)
    with patch("src.ui.windows.overlay.CardToolTip.create") as tip:
        click_score(0)
        capture_score("推荐分明细.png")
        view=browser.window
        view.controls[1].invoke()
        pump()
        assert browser.name==recs[1].card_name
        view.controls[0].invoke()
        assert browser.name==recs[0].card_name
        click_score(1)
        assert browser.window is view
        tip.assert_not_called()
        view.geometry("328x425+530+70")
        pump()
        capture_score("窄窗明细.png")
        check_wheel(view.body, view.body)
        view.body.yview_moveto(1)
        pump()
        assert view.body.yview()[1]==1
        capture_score("窄窗明细底部.png")
        browser.close()
        canvas.event_generate("<Button-1>", x=27,y=15)
        assert tip.call_args.args[1]["name"]==pan.visible_recs[0].card_name
        overlay.score_button.invoke()
        pump()
        assert browser.name==pan.selected
        browser.close()
        overlay.notebook.select(overlay.tab_pack)
        pump()
        tree=overlay.tree
        iid=tree.get_children()[1]
        x,y,w,h=tree.bbox(iid,"value")
        for ev in ("<ButtonPress-1>","<ButtonRelease-1>"):
            tree.event_generate(ev,x=x+w//2,y=y+h//2)
        pump()
        assert browser.name==tree.item(iid,"text") and tip.call_count==1
        browser.close()
        overlay.score_button.invoke()
        pump()
        assert browser.name==tree.item(iid,"text")
        browser.close()
        overlay.notebook.select(overlay.tab_advisor)
        pump()
    sort('score')
    assert [r.contextual_score for r in pan.visible_recs]==sorted(values)
    sort('alsa')
    values=[last_seen(catalog[r.card_name],'All Decks') for r in pan.visible_recs]
    assert values==sorted(values)
    sort('alsa')
    assert pan.descending
    sort('iwd')
    sort('gihwr')
    overlay.geometry('688x800+40+40')
    pump()
    check_layout()
    overlay.geometry('395x750+40+40')
    pump()
    sort('alsa')
    check_layout()
    ImageGrab.grab(window=hwnd).save('窄窗预览.png')
    assert pan.canvas.yview()[1]<1
    pan.canvas.yview_moveto(1)
    pump()
    assert pan.canvas.yview()[1]==1
    overlay.geometry('460x910+40+40')
    pump()
    sort('gihwr')
    def select_filter(row, expected):
        overlay._filter_popup()
        pump()
        box=overlay.color_list
        box.yview_moveto(0)
        pump()
        if expected == "All Decks":
            labels=[box.itemcget(i,"text") for i in box.find_withtag("line1") if box.type(i)=="text"]
            assert labels==["全样本","全部色组","54.8%"], labels
            ImageGrab.grab(window=ctypes.windll.user32.GetAncestor(overlay.color_popup.winfo_id(),2)).save("色组选项.png")
        box.yview_moveto(0)
        if row*30+15 >= box.winfo_height():
            box.yview_moveto(row/len(available))
        pump()
        box.event_generate('<Button-1>',x=52,y=int(row*30+15-box.canvasy(0)))
        pump()
        assert pan.color_filter == expected, (pan.color_filter,expected,available)
        ordered=[catalog[r.card_name]['deck_colors'][expected]['gihwr'] for r in pan.visible_recs]
        assert ordered==sorted(ordered,reverse=True)
        for r in pan.visible_recs:
            wr=catalog[r.card_name]['deck_colors'][expected]['gihwr']
            txt=[canvas.itemcget(i,"text") for i in canvas.find_withtag("card:"+r.card_name) if canvas.type(i)=="text"]
            assert (f"{wr:.1f}%" if wr else "—") in txt
    from itertools import combinations
    available = ["Auto","All Decks"] + ["".join(pair) for n in range(1,6)
                 for pair in combinations("WUBRG",n) if "".join(pair) in app.deck_filter_map.values()]
    click_score(0)
    before=browser.window.steps
    select_filter(available.index("BG"),"BG")
    assert browser.window.steps==before
    browser.close()
    select_filter(1,"All Decks")
    assert "全样本 54.8%" in overlay.filter_btn.cget("text")
    pan.canvas.yview_moveto(0)
    pump()
    ImageGrab.grab(window=hwnd).save("全样本预览.png")
    select_filter(0,"WU")
    click_score(0)
    scanner.retrieve_current_pack_and_pick.return_value=(2,6)
    refresh()
    assert browser.window is None
    overlay.destroy()
    from src.ui.dashboard import DashboardFrame
    root.geometry("1000x720+20+35")
    root.deiconify()
    card_click, advisor_click = MagicMock(), MagicMock()
    dashboard = DashboardFrame(root, config, card_click, MagicMock(), advisor_click)
    dashboard.pack(fill="both", expand=True)
    dashboard._current_pack = 2
    dashboard.update_recommendations(recs)
    dashboard.update_pack_data(pack, ["All Decks"], m, {}, 5, recommendations=recs)
    pump()
    tree=dashboard.pack_manager.tree
    browser=dashboard.score_browser
    tree["displaycolumns"]=("value","name","gihwr","add_btn")
    pump()
    iid=tree.get_children()[1]
    def click_cell(field):
        x,y,w,h=tree.bbox(iid,field)
        for ev in ("<ButtonPress-1>","<ButtonRelease-1>"):
            tree.event_generate(ev,x=x+w//2,y=y+h//2)
        pump()
    click_cell("value")
    assert browser.name==tree.item(iid,"text")
    card_click.assert_not_called()
    browser.close()
    click_cell("name")
    card_click.assert_called_once()
    dashboard.score_button.invoke()
    assert browser.name==tree.item(iid,"text")
    browser.close()
    row=dashboard.advisor_panel._rows[0]
    row._lbl_score.event_generate("<Button-1>", x=5, y=5)
    pump()
    assert browser.name==recs[0].card_name
    advisor_click.assert_not_called()
    row._lbl_name.event_generate("<Button-1>", x=5, y=5)
    advisor_click.assert_called_once()
    browser.close()
    pump()
    ImageGrab.grab(window=ctypes.windll.user32.GetAncestor(root.winfo_id(),2)).save("主窗口明细入口.png")
    dashboard.update_pack_data([], [], m, {}, 0)
    assert str(dashboard.score_button["state"])=="disabled"
    print('PASS')
finally:
 root.destroy()
