"""
src/ui/windows/overlay.py
Compact Mini Mode Window for in-game drafting.
"""

import tkinter
import ttkbootstrap as tb
from ttkbootstrap.constants import *
from src import constants
from src.card_logic import row_color_tag, stack_cards, get_deck_metrics
from src.ui.styles import Theme
from src.card_names import display_name as card_title
from src.ui.components import (
    DynamicTreeviewManager,
    CardToolTip,
    SignalMeter,
    ManaCurvePlot,
    TypePieChart,
)
from src.ui.live_picks import LivePicks
from src.ui.ai_panel import AiPanel
from src.ui.pack_labels import PackLabels
from src.ui.overlay_keys import OverlayKeys, set_passthrough
from src.configuration import write_configuration
from src.card_logic import format_win_rate


class CompactOverlay(tb.Toplevel):
    def __init__(self, parent, app_context, configuration, on_restore):
        super().__init__(title="实战悬浮窗", topmost=True)
        self.app_context = app_context
        self.orchestrator = app_context.orchestrator
        self.configuration = configuration
        self.on_restore = on_restore

        self.color_rates = {}
        self.current_pack_cards = []
        self.current_pool_cards = []

        if "overlay_pool_table" not in self.configuration.settings.column_configs:
            self.configuration.settings.column_configs["overlay_pool_table"] = [
                "name",
                "count",
                "gihwr",
            ]

        self.overrideredirect(True)
        settings = configuration.settings
        geom = settings.overlay_geometry
        if settings.overlay_layout_version < 3:
            import re
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            width, height = min(460, sw-20), min(968, sh-88)
            x, y = 50, 30
            match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geom)
            if match and geom != "368x628+50+50":
                old_w, old_h, x, y = map(int, match.groups())
                height = min(sh-88, max(460, old_h))
            if 0 <= x < sw and 0 <= y < sh:
                x = max(0, min(x, sw-width-8))
                y = max(0, min(y, sh-height-60))
            geom = f"{width}x{height}+{x}+{y}"
            settings.overlay_geometry = geom
            settings.overlay_layout_version = 3
        self.geometry(geom)
        self.unlock_bar = None
        self.locked = False
        self.hidden = False
        self.opacity = tkinter.IntVar(self, value=configuration.settings.overlay_opacity)

        self.set_opacity(self.opacity.get(), save=False)
        self._build_ui()
        self.keys = OverlayKeys(self, self._shortcut)
        self.bind("<Destroy>", self._cleanup, add="+")
        self.protocol("WM_DELETE_WINDOW", self._close_overlay)

    def _cleanup(self, event):
        if event.widget is self:
            self.keys.close()

    def set_opacity(self, value, save=True):
        value = max(55, min(int(value), 100))
        self.opacity.set(value)
        try:
            self.attributes("-alpha", value / 100)
        except tkinter.TclError:
            return
        if save:
            self.configuration.settings.overlay_opacity = value
            write_configuration(self.configuration)

    def _unlock(self):
        if not set_passthrough(self, False):
            return
        self.locked = False
        if self.unlock_bar is not None:
            self.unlock_bar.destroy()
            self.unlock_bar = None
        self._shortcut("ready")

    def _show_unlock(self):
        # A separate native window stays clickable when the overlay passes clicks through.
        if self.unlock_bar is None:
            bar = self.unlock_bar = tkinter.Toplevel(self)
            bar.withdraw()
            bar.overrideredirect(True)
            bar.attributes("-topmost", True)
            bar.protocol("WM_DELETE_WINDOW", self._unlock)
            self.unlock_button = tkinter.Button(
                bar, text="鼠标穿透中   ·   点击解锁    Ctrl+Alt+P",
                bg="#ffdc89", fg="#10182b", activebackground="#ffedc0",
                activeforeground="#10182b", cursor="hand2", relief="flat",
                font=("Microsoft YaHei UI", 10, "bold"), command=self._unlock)
            self.unlock_button.pack(fill="both", expand=True)
        x,y = self.winfo_rootx(), self.winfo_rooty()
        self.unlock_bar.geometry(f"{self.winfo_width()}x34+{x}+{y}")
        self.unlock_bar.deiconify()
        self.unlock_bar.lift()

    def _shortcut(self, key):
        if key == "recover" or key == "H" and self.hidden:
            self.deiconify()
            self.lift()
            self.hidden = False
            if self.locked:
                self._unlock()
                return
        elif key == "H" and "H" in self.keys.available:
            if not self.grab_current():
                if self.locked:
                    self._unlock()
                self.advisor_panel.score_browser.close()
                self.withdraw()
                self.hidden = True
            return
        if key == "P" and "P" in self.keys.available and not self.hidden:
            if self.locked:
                self._unlock()
                return
            if self.grab_current():
                return
            self.advisor_panel.score_browser.close()
            self._show_unlock()
            if set_passthrough(self, True):
                self.locked = True
            else:
                self.unlock_bar.destroy()
                self.unlock_bar = None
        hints = []
        if "H" in self.keys.available:
            hints.append("H 显隐")
        if "P" in self.keys.available:
            hints.append("P 解锁" if self.locked else "P 穿透")
        self.hint.config(text="Ctrl+Alt  ·  " + "   ".join(hints) if hints else "拖动顶栏移动")

    def _start_move(self, event):
        self.x = event.x
        self.y = event.y

    def _stop_move(self, event):
        self.x = None
        self.y = None
        self._save_geometry()

    def _do_move(self, event):
        deltax = event.x - self.x
        deltay = event.y - self.y
        x = self.winfo_x() + deltax
        y = self.winfo_y() + deltay
        self.geometry(f"+{x}+{y}")

    def _start_resize(self, event):
        self._start_w = self.winfo_width()
        self._start_h = self.winfo_height()
        self._start_x = event.x_root
        self._start_y = event.y_root

    def _do_resize(self, event):
        new_w = max(
            388, self._start_w + (event.x_root - self._start_x)
        )
        new_h = max(
            460, self._start_h + (event.y_root - self._start_y)
        )
        self.geometry(f"{new_w}x{new_h}")

    def _stop_resize(self, event):
        self._save_geometry()

    def _save_geometry(self):
        self.configuration.settings.overlay_geometry = self.geometry()
        write_configuration(self.configuration)

    def _close_overlay(self):
        self.advisor_panel.score_browser.close()
        self._save_geometry()
        self.on_restore()

    def _build_ui(self):
        # --- HEADER (Draggable) ---
        navy, gold, pale = "#111d31", "#ebd3a2", "#c3cedd"
        self.configure(background=navy,highlightthickness=1,highlightbackground="#c3a16f")
        trim=tkinter.Canvas(self,height=12,width=1,highlightthickness=0,bd=0)
        trim.pack(fill=X)
        def ornament(event):
            w=event.width
            trim.delete("all")
            trim.create_rectangle(0,0,w,12,fill=navy,outline="")
            for sign,start in ((1,0),(-1,w)):
                def x(d):return start+sign*d
                trim.create_line(x(3),10,x(9),4,x(w/2-17),4,x(w/2-12),8,x(w/2-6),8,fill="#a88c5d")
                trim.create_line(x(12),8,x(39),8,x(43),4,fill="#756544")
                trim.create_polygon(x(6),6,x(16),1,x(12),6,fill=gold)
            mid=w/2
            trim.create_polygon(mid-9,6,mid,1,mid+9,6,mid,11,fill="#365d84",outline=gold)
            trim.create_polygon(mid-3,6,mid,3,mid+3,6,mid,9,fill="#bfe6ff")
        trim.bind("<Configure>",ornament)
        trim.bind("<ButtonPress-1>",self._start_move)
        trim.bind("<ButtonRelease-1>",self._stop_move)
        trim.bind("<B1-Motion>",self._do_move)
        header = tkinter.Frame(self,background=navy)
        header.pack(fill=X,pady=(0,2))
        def label(parent,text,fg=gold,size=13):
            return tkinter.Label(parent,text=text,bg=navy,fg=fg,font=("Microsoft YaHei UI",-size,"bold"))
        def button(parent,text,command):
            return tkinter.Button(parent,text=text,command=command,bd=0,relief="flat",
                cursor="hand2",bg="#30284e",fg=gold,activebackground="#534577",
                activeforeground="white",font=("Microsoft YaHei UI",-13,"normal"),padx=6,pady=4)
        self.lbl_status=label(header,"等待轮抽",size=14)
        self.lbl_info=label(header,"",pale,12)
        for widget in (header,self.lbl_status,self.lbl_info):
            widget.bind("<ButtonPress-1>",self._start_move)
            widget.bind("<ButtonRelease-1>",self._stop_move)
            widget.bind("<B1-Motion>",self._do_move)
        button(header,"返回",self._close_overlay).pack(side=RIGHT,padx=3)
        self.btn_settings=button(header,"设置",self._show_settings_menu)
        self.btn_settings.pack(side=RIGHT)
        self.lbl_status.pack(side=LEFT,padx=5)
        self.lbl_info.pack(side=LEFT,fill=X,expand=True)
        footer=tkinter.Frame(self,bg=navy)
        footer.pack(side=BOTTOM,fill=X)
        grip=label(footer,"✧  ◢ ",gold,14)
        grip.configure(cursor="size_nw_se")
        grip.pack(side=RIGHT)
        self.score_button = button(footer, "推荐分明细 ›", self._open_score)
        self.score_button.configure(state="disabled")
        self.score_button.pack(side=RIGHT, padx=4)
        self.hint=label(footer,"拖动顶栏移动","#bcb6de",11)
        self.hint.pack(side=LEFT,padx=9)
        grip.bind("<ButtonPress-1>",self._start_resize)
        grip.bind("<B1-Motion>",self._do_resize)
        grip.bind("<ButtonRelease-1>",self._stop_resize)
        bar=tkinter.Frame(self,bg=navy)
        bar.pack(fill=X,padx=2,pady=(0,4))
        def outlined(text,command,side,expand):
            edge=tkinter.Frame(bar)
            edge.pack(side=side,padx=1,expand=expand,fill=BOTH)
            btn=button(edge,text,command)
            btn.pack(fill=BOTH,expand=True,padx=1,pady=1)
            self.tk.call(btn,"configure","-bg",navy,"-fg",gold,"-activebackground","#283d57","-activeforeground","white","-bd",0,"-relief","flat","-highlightthickness",0,"-pady",4,"-padx",2)
            return btn
        self.filter_btn=outlined("色组 ▾",self._filter_popup,RIGHT,False)
        self.tk.call(self.filter_btn,"configure","-font",("Microsoft YaHei UI",-12,"bold"),"-padx",3)
        from tkinter import ttk
        style=ttk.Style(self)
        style.layout("Arc.TNotebook.Tab",[])
        style.configure("Arc.TNotebook",background=navy,borderwidth=0,tabmargins=0)
        self.notebook = ttk.Notebook(self,style="Arc.TNotebook")
        self.nav=[]
        for i,title in enumerate(("补充包","实战","统计","牌池","AI")):
            btn=outlined(title,lambda n=i:self.notebook.select(n),LEFT,True)
            self.nav.append(btn)
        tkinter.Frame(self,bg="#b79970",height=1).pack(fill=X,padx=3)
        self.notebook.tk.call(self.notebook,"configure","-style","Arc.TNotebook")
        self.tk.call("ttk::style","layout","Arc.TNotebook.Tab","null")
        self.notebook.pack(
            fill=BOTH,
            expand=True,
            padx=Theme.scaled_val(2),
            pady=Theme.scaled_val(2),
            side=TOP,
        )

        self.tab_pack = tb.Frame(self.notebook, padding=Theme.scaled_val(2))
        self.tab_advisor = tb.Frame(self.notebook, padding=0)
        self.tab_stats = tb.Frame(self.notebook, padding=Theme.scaled_val(10))
        self.tab_pool = tb.Frame(self.notebook, padding=Theme.scaled_val(2))

        self.notebook.add(self.tab_pack, text=" 补充包 ")
        self.notebook.add(self.tab_advisor, text=" 实战 ")
        self.notebook.add(self.tab_stats, text=" 统计 ")
        self.notebook.add(self.tab_pool, text=" 牌池 ")
        self.ai_panel = AiPanel(self.notebook, self.orchestrator.scanner)
        self.notebook.add(self.ai_panel, text=" AI ")

        # 1. Pack Tab (Dynamic Grid)
        self.tab_pack.columnconfigure(0, weight=1)
        self.tab_pack.rowconfigure(0, weight=1)

        # Pack Table
        self.pack_frame = tb.Frame(self.tab_pack)
        self.pack_frame.grid(row=0, column=0, sticky="nsew")
        self.table_manager = DynamicTreeviewManager(
            self.pack_frame,
            view_id="overlay_table",
            configuration=self.configuration,
            on_update_callback=self._trigger_refresh,
            height=1,
        )
        self.table_manager.pack(fill=BOTH, expand=True)

        # Missing Table (Hidden initially)
        self.missing_frame = tb.Frame(self.tab_pack)
        tb.Label(
            self.missing_frame,
            text="已见卡牌（回传）",
            foreground=None,
            bootstyle="primary",
        ).pack(anchor="w", pady=Theme.scaled_val((4, 2)), padx=Theme.scaled_val(2))
        self.missing_manager = DynamicTreeviewManager(
            self.missing_frame,
            view_id="missing_table",
            configuration=self.configuration,
            on_update_callback=self._trigger_refresh,
            height=1,
        )
        self.missing_manager.pack(fill=BOTH, expand=True)
        self.missing_frame.grid_remove()

        # 2. Pool Table
        self.pool_manager = DynamicTreeviewManager(
            self.tab_pool,
            view_id="overlay_pool_table",
            configuration=self.configuration,
            on_update_callback=self._trigger_refresh,
            height=1,
        )
        self.pool_manager.pack(fill=BOTH, expand=True)

        # 3. Advisor Tab
        self.advisor_panel = LivePicks(
            self.tab_advisor, self._show_live_card, self.configuration
        )
        self.advisor_panel.pack(fill=BOTH, expand=True)
        self.set_advisor_visible(self.configuration.settings.advisor_enabled)

        # 4. Stats Tab
        tb.Label(
            self.tab_stats,
            text="开放色组",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w", pady=(0, Theme.scaled_val(5)))
        self.signal_meter = SignalMeter(self.tab_stats)
        self.signal_meter.pack(fill=X, pady=(0, Theme.scaled_val(15)))

        tb.Label(
            self.tab_stats,
            text="法术力曲线",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w", pady=(0, Theme.scaled_val(5)))
        self.curve_plot = ManaCurvePlot(
            self.tab_stats,
            ideal_distribution=self.configuration.card_logic.deck_mid.distribution,
        )
        self.curve_plot.pack(fill=X, pady=(0, Theme.scaled_val(15)))

        tb.Label(
            self.tab_stats,
            text="牌池分布",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w", pady=(0, Theme.scaled_val(5)))
        self.type_chart = TypePieChart(self.tab_stats)
        self.type_chart.pack(fill=X, pady=(0, Theme.scaled_val(15)))

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.tk.call(self,"configure","-background",navy,"-highlightbackground","#8c795a")
        for parent in (bar,header,footer):
            self.tk.call(parent,"configure","-background",navy)
            for widget in parent.winfo_children():
                if parent is bar:
                    self.tk.call(widget,"configure","-bg","#977f58")
                elif isinstance(widget,tkinter.Button):
                    self.tk.call(widget,"configure","-bg","#111d31","-fg",gold,"-activebackground","#283d57","-activeforeground","white","-bd",0,"-relief","flat","-highlightthickness",0,"-pady",5,"-padx",4)
                else:
                    self.tk.call(widget,"configure","-bg",navy,"-fg",gold if widget in (self.lbl_status,grip) else pale)
        self.tk.call(self.advisor_panel.meter,"configure","-bg","#142238")

    def _open_score(self):
        panel = self.advisor_panel
        if self.notebook.select() == str(self.tab_pack):
            panel.score_browser.open_selected(self.table_manager.tree)
        else:
            panel.score_browser.open(panel.selected)

    def _on_tab_changed(self, event):
        """Forces Tkinter to redraw the contents of the newly selected tab."""
        if self.notebook.select() == str(self.ai_panel):
            self.ai_panel.activate()
        for i,btn in enumerate(self.nav):
            active=self.notebook.index("current")==i
            self.tk.call(btn.master,"configure","-bg","#e5c68e" if active else "#6e6759")
            self.tk.call(btn,"configure","-font",("Microsoft YaHei UI",-12,"bold" if active else "normal"),"-bg","#263951" if active else "#111d31","-fg","#ebd3a2" if active else "#b5c4d5")
        self.update_idletasks()
        if hasattr(self, "signal_meter"):
            self.signal_meter.redraw()
        if hasattr(self, "curve_plot"):
            self.curve_plot.redraw()
        if hasattr(self, "type_chart"):
            self.type_chart.redraw()

    def _force_stats_redraw(self):
        """Deep redraw to ensure canvases appear even if the tab was hidden."""
        for i,btn in enumerate(self.nav):
            active=self.notebook.index("current")==i
            self.tk.call(btn.master,"configure","-bg","#e5c68e" if active else "#6e6759")
            self.tk.call(btn,"configure","-font",("Microsoft YaHei UI",-12,"bold" if active else "normal"),"-bg","#263951" if active else "#111d31","-fg","#ebd3a2" if active else "#b5c4d5")
        self.update_idletasks()
        if hasattr(self, "signal_meter"):
            self.signal_meter.redraw()
        if hasattr(self, "curve_plot"):
            self.curve_plot.redraw()
        if hasattr(self, "type_chart"):
            self.type_chart.redraw()

    @staticmethod
    def _color_title(code):
        if code in ("Auto","All Decks"):
            return "自动" if code=="Auto" else "全样本"
        return "".join(dict(zip("WUBRG","白蓝黑红绿")).get(k,k) for k in code)

    def _rate_suffix(self,code):
        value=self.color_rates.get(code)
        # Earlier dataset exports store the summary under the empty color key.
        if code == "All Decks" and not value:
            value = self.color_rates.get("")
        if isinstance(value,(int,float)) and 0 < value <= 100:
            return f" {value:.1f}%"
        return ""

    def _filter_popup(self):
        from tkinter import ttk
        from itertools import combinations
        old=getattr(self,"color_popup",None)
        if old and old.winfo_exists():
            old.destroy()
            return
        variable=self.app_context.vars["deck_filter"]
        by_code={v:k for k,v in self.app_context.deck_filter_map.items()}
        if not by_code:
            by_code={key:key for key in constants.DECK_FILTERS}
        by_code.setdefault("All Decks","All Decks")
        order=["Auto","All Decks"]+["".join(group) for n in range(1,6)
                                     for group in combinations("WUBRG",n)]
        codes=[code for code in order if code in by_code]
        if not codes:
            return
        b=self.filter_btn
        win=self.color_popup=tkinter.Toplevel(self)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost",True)
        win.configure(highlightthickness=1,highlightbackground="#bda272")
        width=248
        row=30
        navy="#101d30"
        gold="#efd6a0"
        muted="#a6b9d1"
        header=tkinter.Canvas(win,height=32,bd=0,highlightthickness=0,width=1)
        header.pack(fill="x")
        header.create_rectangle(0,0,width,32,fill="#1d3049",outline="")
        for x,title,anchor in [(15,"色组","w"),(88,"名称","w"),(218,"整体胜率","e")]:
            header.create_text(x,16,text=title,anchor=anchor,fill=gold,font=("Microsoft YaHei UI",-12,"bold"))
        header.create_line(0,31,width,31,fill="#8c795a")
        scroll=ttk.Scrollbar(win,orient="vertical")
        scroll.pack(side="right",fill="y")
        box=self.color_list=tkinter.Canvas(win,width=1,height=1,bd=0,highlightthickness=0,
            yscrollincrement=row,yscrollcommand=scroll.set,cursor="hand2")
        box.pack(fill="both",expand=True)
        box.configure(scrollregion=(0,0,224,len(codes)*row))
        scroll.configure(command=box.yview)
        current=next((i for i,k in enumerate(codes) if by_code[k]==variable.get()),0)
        selected=current
        palette=dict(zip("WUBRG",["#f7e8b3","#7fb8ee","#bc9ad9","#ed9284","#86ccaa"]))
        def paint(index):
            code=codes[index]
            tag=f"line{index}"
            box.delete(tag)
            y=index*row
            bg=("#2b425d" if index==current else "#213653" if index==selected
                else navy if index%2==0 else "#142338")
            box.create_rectangle(0,y,width,y+row,fill=bg,outline="",tags=tag)
            if index==current:
                box.create_rectangle(0,y,3,y+row,fill=gold,outline="",tags=tag)
            def label(x,text,color,anchor="w",bold=False):
                box.create_text(x,y+row/2,text=text,anchor=anchor,fill=color,tags=tag,
                    font=("Microsoft YaHei UI",-13,"bold" if bold else "normal"))
            active=self.advisor_panel.color_filter
            title=self._color_title(code)
            if code=="Auto":
                label(15,"自动",gold,bold=True)
                label(88,self._color_title(active) if variable.get()==by_code[code] else "跟随牌池",muted)
                rate=self._rate_suffix(active) if variable.get()==by_code[code] else ""
            elif code=="All Decks":
                label(15,"全样本",gold,bold=True)
                label(88,"全部色组",muted)
                rate=self._rate_suffix(code)
            else:
                if index==2 or len(codes[index-1])!=len(code):
                    box.create_line(10,y,221,y,fill="#3b4c61",tags=tag)
                for j,symbol in enumerate(code):
                    label(15+13*j,symbol,palette[symbol],bold=True)
                label(88,title,"#eef2fb")
                rate=self._rate_suffix(code)
            label(218,rate.strip() or "—",gold if index==current else "#d6e3f2","e",True)
        for i in range(len(codes)):
            paint(i)
        def move(index,see=True):
            nonlocal selected
            old=selected
            selected=max(0,min(len(codes)-1,index))
            paint(old)
            paint(selected)
            if see:
                top=box.canvasy(0)
                count=max(1,box.winfo_height()//row)
                if selected*row<top:
                    box.yview_moveto(selected/len(codes))
                elif selected*row>=top+count*row:
                    box.yview_moveto((selected-count+1)/len(codes))
        def choose(index):
            if 0<=index<len(codes):
                value=by_code[codes[index]]
                win.destroy()
                variable.set(value)
            return "break"
        box.bind("<Button-1>",lambda e:choose(int(box.canvasy(e.y)//row)))
        box.bind("<Motion>",lambda e:move(int(box.canvasy(e.y)//row),False))
        box.bind("<Down>",lambda e:move(selected+1))
        box.bind("<Up>",lambda e:move(selected-1))
        box.bind("<Return>",lambda e:choose(selected))
        box.bind("<MouseWheel>",lambda e:(box.yview_scroll(-3 if e.delta>0 else 3,"units"),"break")[1])
        win.bind("<Escape>",lambda e:win.destroy())
        def outside(event):
            if event.widget is win:
                win.destroy()
        win.bind("<Button-1>",outside,add="+")
        def blur(event):
            if win.winfo_exists() and win.focus_displayof() is None:
                win.destroy()
        win.bind("<FocusOut>",lambda e:win.after_idle(blur,e) if win.winfo_exists() else None)
        y=b.winfo_rooty()+b.winfo_height()+3
        space=win.winfo_screenheight()-y-8
        height=34+min(12,len(codes))*row
        if space<height and b.winfo_rooty()>height:
            y=b.winfo_rooty()-height-3
        else:
            height=min(height,space)
        x=max(0,b.winfo_rootx()+b.winfo_width()-width)
        win.geometry(f"{width}x{height}+{x}+{y}")
        win.deiconify()
        win.update_idletasks()
        move(current)
        win.grab_set()
        box.focus_force()

    def _show_settings_menu(self):
        menu = tkinter.Menu(self, tearoff=0)
        self.advisor_panel.menu(menu)
        opacity = tkinter.Menu(menu, tearoff=0)
        for percent in (55, 70, 85, 94, 100):
            opacity.add_radiobutton(label=f"{percent}%", variable=self.opacity, value=percent,
                                    command=lambda p=percent: self.set_opacity(p))
        menu.add_cascade(label="不透明度", menu=opacity)
        if "P" in self.keys.available:
            menu.add_command(label="鼠标穿透  Ctrl+Alt+P", command=lambda: self.after_idle(self._shortcut, "P"))
        if "H" in self.keys.available:
            menu.add_command(label="隐藏悬浮窗  Ctrl+Alt+H", command=lambda: self._shortcut("H"))
        menu.add_separator()
        menu.add_command(label="颜色筛选",command=lambda:self.after_idle(self._filter_popup))

        event_menu = tkinter.Menu(menu, tearoff=0)
        for e in self.app_context.current_set_data_map.keys():
            event_menu.add_command(
                label=e,
                command=lambda ev=e: self.app_context.vars["selected_event"].set(ev),
            )
        menu.add_cascade(label="赛事类型", menu=event_menu)

        group_menu = tkinter.Menu(menu, tearoff=0)
        evt = self.app_context.vars["selected_event"].get()
        if evt in self.app_context.current_set_data_map:
            for grp in self.app_context.current_set_data_map[evt].keys():
                group_menu.add_command(
                    label=grp,
                    command=lambda g=grp: self.app_context.vars["selected_group"].set(
                        g
                    ),
                )
        menu.add_cascade(label="玩家群体", menu=group_menu)
        menu.add_separator()
        menu.add_command(
            label="偏好设置…", command=self.app_context._open_settings
        )

        menu.post(
            self.btn_settings.winfo_rootx(),
            self.btn_settings.winfo_rooty() + self.btn_settings.winfo_height(),
        )

    def _trigger_refresh(self):
        if hasattr(self.orchestrator, "refresh_callback"):
            self.orchestrator.refresh_callback()

    def set_advisor_visible(self, visible):
        # A hidden tab keeps its slot; add() restores it between Pack and Stats.
        self.nav[1].configure(state="normal" if visible else "disabled")
        if visible:
            self.notebook.add(self.tab_advisor)
            self.notebook.select(self.tab_advisor)
        else:
            self.notebook.hide(self.tab_advisor)

    def update_data(
        self,
        pack_cards,
        colors,
        metrics,
        tier_data,
        current_pick,
        recommendations=None,
        picked_cards=None,
        scores=None,
    ):
        evt = self.app_context.vars["selected_event"].get()
        grp = self.app_context.vars["selected_group"].get()
        # Graceful fallback if no data is loaded
        if not evt:
            _, evt = (
                self.app_context.orchestrator.scanner.retrieve_current_limited_event()
            )
            grp = "暂无数据"

        events = {"PremierDraft": "高级轮抽", "QuickDraft": "快速轮抽",
                  "TradDraft": "传统轮抽", "Sealed": "现开", "TradSealed": "传统现开",
                  "PickTwoDraft": "双抓轮抽", "ContenderDraft": "挑战者轮抽"}
        groups = {"All": "全部", "Top": "顶尖", "Middle": "中游", "Bottom": "下游"}
        self.lbl_info.config(text=(events.get(evt,evt) or "等待赛事")+" · "+groups.get(grp,grp))
        key=self.app_context.vars["deck_filter"].get()
        code=dict(self.app_context.deck_filter_map).get(key,key)
        auto=code == "Auto"
        if auto:
            code=colors[0] if colors else "All Decks"
        if code not in constants.DECK_COLORS:
            code="All Decks"
        self.advisor_panel.color_filter=code
        dataset=getattr(self.orchestrator.scanner,"set_data",None)
        rates=dataset.get_color_ratings() if dataset is not None else {}
        self.color_rates=dict(rates) if isinstance(rates,dict) else {}
        if code=="All Decks":
            label=("自动·全样本" if auto else "全样本")+self._rate_suffix(code)
        else:
            title=self._color_title(code) if len(code)<=2 else code
            label=("自动·" if auto else "")+title+self._rate_suffix(code)
        self.filter_btn.configure(text=label+" ▾")

        self.current_pack_cards = pack_cards or []
        if hasattr(self, "ai_panel"):
            self.ai_panel.refresh()
        taken_cards = self.orchestrator.scanner.retrieve_taken_cards()
        self.current_pool_cards = stack_cards(taken_cards) if taken_cards else []
        missing_cards = self.orchestrator.scanner.retrieve_current_missing_cards()
        self.current_missing_cards = missing_cards

        pk, pi = self.orchestrator.scanner.retrieve_current_pack_and_pick()
        self.lbl_status.config(text=f"✦ 第{pk}包 · 第{pi}抓" if pk else "等待轮抽")

        self.advisor_panel.refresh(self.current_pack_cards, recommendations,
                                   getattr(self.app_context, "active_advisor", None),
                                   scores, pk, pi, picked_cards)
        self.score_button.configure(state="normal" if recommendations else "disabled")
        self.signal_meter.update_values(scores if scores is not None else {})

        if taken_cards:
            deck_metrics = get_deck_metrics(taken_cards)
            self.curve_plot.update_curve(deck_metrics.distribution_all)

            type_counts = {
                "Creature": 0,
                "Planeswalker": 0,
                "Battle": 0,
                "Instant": 0,
                "Sorcery": 0,
                "Enchantment": 0,
                "Artifact": 0,
                "Land": 0,
            }
            for card in taken_cards:
                name = card.get("name", "")
                types = card.get("types", [])

                # EXCLUDE BASIC LANDS
                if "Basic" in types or name in constants.BASIC_LANDS:
                    continue

                if "Creature" in types:
                    type_counts["Creature"] += 1
                elif "Planeswalker" in types:
                    type_counts["Planeswalker"] += 1
                elif "Battle" in types:
                    type_counts["Battle"] += 1
                elif "Instant" in types:
                    type_counts["Instant"] += 1
                elif "Sorcery" in types:
                    type_counts["Sorcery"] += 1
                elif "Enchantment" in types:
                    type_counts["Enchantment"] += 1
                elif "Artifact" in types:
                    type_counts["Artifact"] += 1
                elif "Land" in types:
                    type_counts["Land"] += 1
            self.type_chart.update_counts(type_counts)
        else:
            self.curve_plot.update_curve([0] * 8)
            self.type_chart.update_counts({})

        self._force_stats_redraw()

        # Dynamic Grid Weights for Pack Tab (Wheel Tracker Logic)
        if not missing_cards:
            self.missing_frame.grid_remove()
            self.tab_pack.rowconfigure(0, weight=1)
            self.tab_pack.rowconfigure(1, weight=0, minsize=0)
        else:
            self.missing_frame.grid(row=1, column=0, sticky="nsew")
            pack_w = max(1, len(self.current_pack_cards))
            miss_w = max(1, len(missing_cards))
            self.tab_pack.rowconfigure(0, weight=pack_w, minsize=108)
            self.tab_pack.rowconfigure(1, weight=miss_w, minsize=130)
            self.tab_pack.update_idletasks()

        # Update Tables
        active_filter = code
        rec_map = {r.card_name: r for r in (recommendations or [])}

        def _populate_tree(
            tree, manager, card_list, show_recs=False, is_pool=False, picked_cards=None
        ):
            for item in tree.get_children():
                tree.delete(item)
            if not is_pool:
                if not hasattr(tree,"pack_labels"):
                    tree.pack_labels = PackLabels(manager)
                tree.pack_labels.reset()
            if not card_list:
                return

            processed_rows = []
            for idx, card in enumerate(card_list):
                name = card.get(constants.DATA_FIELD_NAME, "未知")
                stats = card.get("deck_colors", {}).get(active_filter, {})
                rec = rec_map.get(name) if show_recs else None

                row_tag = "bw_odd" if idx % 2 == 0 else "bw_even"
                if self.configuration.settings.card_colors_enabled:
                    row_tag = row_color_tag(
                        card.get(constants.DATA_FIELD_MANA_COST, "")
                    )

                is_picked = False
                if picked_cards and show_recs:
                    if any(
                        c.get(constants.DATA_FIELD_NAME) == name for c in picked_cards
                    ):
                        is_picked = True

                display_name = card_title(name, card.get("set"))
                if rec:
                    if rec.is_elite:
                        display_name = f"⭐ {display_name}"
                        if not self.configuration.settings.card_colors_enabled:
                            row_tag = "elite_bomb"

                if is_picked:
                    row_tag = "picked"

                row_values = []
                for field in manager.active_fields:
                    if field == "name":
                        short_name = (
                            display_name
                            if len(display_name) <= 22
                            else display_name[:20] + ".."
                        )
                        row_values.append(short_name)
                    elif field == "count":
                        row_values.append(str(card.get("count", 1) if is_pool else "-"))
                    elif field == "value":
                        if rec:
                            row_values.append(f"{rec.contextual_score:.0f}")
                        else:
                            row_values.append("-")
                    elif field == "colors":
                        row_values.append("".join(card.get("colors", [])))
                    elif field == "tags":
                        raw_tags = card.get("tags", [])
                        if raw_tags:
                            icons = [
                                constants.TAG_VISUALS.get(t, t).split(" ")[0]
                                for t in raw_tags
                            ]
                            row_values.append(" ".join(icons))
                        else:
                            row_values.append("-")
                    elif field == "wheel":
                        row_values.append(
                            f"{rec.wheel_chance:.0f}%"
                            if rec and rec.wheel_chance > 0
                            else "-"
                        )
                    elif "TIER" in field:
                        tier_obj = tier_data.get(field) if tier_data else None
                        if tier_obj and name in tier_obj.ratings:
                            row_values.append(tier_obj.ratings[name].rating)
                        else:
                            row_values.append("NA")
                    else:
                        val = stats.get(field, 0.0)
                        row_values.append(
                            format_win_rate(
                                val,
                                active_filter,
                                field,
                                metrics,
                                self.configuration.settings.result_format,
                            )
                        )

                sort_val = rec.contextual_score if rec else stats.get("gihwr", 0.0)
                processed_rows.append(
                    {
                        "card_name": name,
                        "card": card,
                        "elite": bool(rec and rec.is_elite),
                        "vals": row_values,
                        "tag": row_tag,
                        "sort_key": sort_val,
                    }
                )

            if not is_pool:
                processed_rows.sort(key=lambda x: x["sort_key"], reverse=True)

            for i, row in enumerate(processed_rows):
                if (
                    not self.configuration.settings.card_colors_enabled
                    and row["tag"] in ("bw_odd", "bw_even")
                ):
                    row["tag"] = "bw_odd" if i % 2 == 0 else "bw_even"
                iid = tree.insert(
                    "",
                    "end",
                    text=row.get("card_name", ""),
                    values=row["vals"],
                    tags=(row["tag"],),
                )

                if not is_pool:
                    tree.pack_labels.cards[iid] = (row["card"], row["elite"])

            if hasattr(tree, "reapply_sort"):
                tree.reapply_sort()

        self.tree = self.table_manager.tree
        if not getattr(self.tree, "_selection_bound", False):
            self.tree.bind(
                "<ButtonRelease-1>",
                lambda e: self._on_card_select(e, self.current_pack_cards),
                add="+",
            )
            self.tree._selection_bound = True

        _populate_tree(
            self.tree,
            self.table_manager,
            self.current_pack_cards,
            show_recs=True,
            is_pool=False,
            picked_cards=picked_cards,
        )

        self.missing_tree = self.missing_manager.tree
        if not getattr(self.missing_tree, "_selection_bound", False):
            self.missing_tree.bind(
                "<ButtonRelease-1>",
                lambda e: self._on_card_select(e, self.current_missing_cards),
                add="+",
            )
            self.missing_tree._selection_bound = True

        _populate_tree(
            self.missing_tree,
            self.missing_manager,
            missing_cards,
            show_recs=False,
            is_pool=False,
        )

        self.pool_tree = self.pool_manager.tree
        if not getattr(self.pool_tree, "_selection_bound", False):
            self.pool_tree.bind(
                "<ButtonRelease-1>",
                lambda e: self._on_card_select(e, self.current_pool_cards),
                add="+",
            )
            self.pool_tree._selection_bound = True

        _populate_tree(
            self.pool_tree,
            self.pool_manager,
            self.current_pool_cards,
            show_recs=False,
            is_pool=True,
        )

    def _show_live_card(self, name, canvas):
        card = next((v for v in self.current_pack_cards if v.get("name")==name), None)
        if card:
            CardToolTip.create(canvas, card, self.configuration.features.images_enabled, Theme.current_scale)

    def _on_card_select(self, event, source_list):
        tree = event.widget
        if hasattr(event, "x") and hasattr(event, "y"):
            if tree is self.table_manager.tree and self.advisor_panel.score_browser.score_click(event):
                return
            region = tree.identify_region(event.x, event.y)
            if region not in ("tree", "cell"):
                return

        selection = tree.selection()
        if not selection:
            return

        item = tree.item(selection[0])
        card_name = item.get("text")

        if not card_name:
            item_vals = item["values"]
            try:
                name_idx = getattr(
                    tree, "active_fields", self.table_manager.active_fields
                ).index("name")
                card_name = (
                    str(item_vals[name_idx])
                    .replace("⭐ ", "")
                    .replace("..", "")
                    .strip()
                )
            except (ValueError, AttributeError, IndexError):
                return

        card = next((c for c in source_list if c.get("name") == card_name), None)
        if card:
            CardToolTip.create(
                tree,
                card,
                self.configuration.features.images_enabled,
                Theme.current_scale,
            )
