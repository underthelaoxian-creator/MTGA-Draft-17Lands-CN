"""A read-only live view of the same recommendations as the main window."""
import sys
from pathlib import Path
from PIL import Image, ImageTk
from src.configuration import write_configuration
import tkinter as tk
from tkinter import ttk

from src.card_utils import PAIR_RATE_GAMES
from src.card_names import display_name
from src.ui.styles import Theme
from src.ui.score_panel import ScoreBrowser
from src.utils import bind_scroll


COLORS = {"W": ("白", "#ffeab8"), "U": ("蓝", "#72b9ff"), "B": ("黑", "#c6a2ec"),
          "R": ("红", "#ff8b77"), "G": ("绿", "#65dbad")}
BG, PANEL, TEXT, MUTED, ACCENT = "#0e192b", "#142344", "#f3f7ff", "#b3c6e7", "#aecded"


def last_seen(card, group):
    decks = card.get("deck_colors", {})
    for key in ("All Decks", group):
        value = decks.get(key, {}).get("alsa")
        if value and value > 0:
            return value
    return None


def card_colors(card):
    colors = card.get("colors")
    if colors is None:
        colors = card.get("mana_cost") or ""
    return [key for key in COLORS if key in colors]


def mana_text(card):
    cost = (card.get("mana_cost") or "").strip()
    # Keep hybrid, split and variable costs distinct.
    if cost:
        return cost.replace("}{", " ").replace("{", "").replace("}", "")
    if "Land" not in (card.get("types") or []):
        if card.get("cmc"):
            return f"法术力值 {card['cmc']}"
    return "—"


STAT_TITLES = {"score": "推荐分", "alsa": "末见抓位", "gihwr": "上手胜率", "iwd": "胜率提升"}


def columns(width):
    # Reserve space for numbers before allocating the flexible name column.
    sizes = (58, 68, 68, 68)
    scale = min(1.25, max(.92, width / 446))
    x = width - round(sum(sizes)*scale)
    result = {}
    for key, size in zip(STAT_TITLES, sizes):
        result[key] = (x, x + size*scale)
        x += size*scale
    return result


def draw_card_label(c, line, card, name, y, stats_left, active=False, elite=False):
    gold = "#efd9ab"
    name_width = stats_left - 18
    title = display_name(name,card.get("set"))
    bilingual = title != name
    if elite:
        title = "★ " + title
    mid = y-9
    line(12,mid-10 if bilingual else mid,title,gold if active else TEXT,14,tag=name,limit=name_width)
    if bilingual:
        line(12,mid+10,name,MUTED,12,tag=name,limit=name_width)
    keys = card_colors(card)
    cy = y + 19
    for k,key in enumerate(keys):
        label,color = COLORS[key]
        line(12+15*k,cy,label,color,13,"w",name)
    if not keys:
        line(12,cy,"无色",MUTED,12,"w",name)
    cost_start = 12 + (15*len(keys) if keys else 26) + 6
    cost = mana_text(card)
    symbols = cost.split()
    available = stats_left - cost_start - 3
    if len(symbols)*17 <= available and all(
            len(sym) <= 2 and (sym.isdigit() or sym in (*COLORS, "X", "C", "S"))
            for sym in symbols):
        for k,sym in enumerate(symbols):
            mx = cost_start + 8 + 17*k
            color = COLORS[sym][1] if sym in COLORS else "#c5cfde"
            c.create_oval(mx-7,cy-7,mx+7,cy+7,fill=color,outline="",
                          tags=("action","card:"+name))
            c.create_text(mx,cy,text=sym,font=("Segoe UI",-10,"bold"),fill=BG,
                          tags=("action","card:"+name))
    else:
        line(cost_start,cy,cost,TEXT,12,"w",name,available)


def rating_line(stats):
    wr = float(stats.get("gihwr") or 0)
    n = int(stats.get("samples") or 0)
    if not wr:
        return "暂无上手胜率"
    return f"{wr:.1f}%  ·  {n:,} 局" if n else f"{wr:.1f}%  ·  样本未知"


def score_lines(rec, card):
    if "Basic" in card.get("types", []) and "Land" in card.get("types", []):
        return ["基本地不参与评分"]
    lines = []
    if rec.archetype != "All Decks":
        pair = card.get("deck_colors", {}).get(rec.archetype, {})
        n = int(pair.get("samples", pair.get("gih", 0)) or 0)
        if n and pair.get("gihwr"):
            lines.append(f"{rec.archetype} 上手  {rating_line(pair)}")
            lines.append(f"色组差值保留 {n/(n+PAIR_RATE_GAMES):.0%}")
        else:
            lines.append("色组数据不足，采用整体胜率")
    lines += [f"基础 {rec.base_points:.1f}   色组 {rec.pair_delta:+.1f}",
              f"包内强度 +{rec.power_bonus:.1f}   施放 ×{rec.cast_factor:g}   套牌贡献 {rec.deck_shift:+.1f}"]
    return lines


class LivePicks(ttk.Frame):
    def __init__(self, parent, on_card, configuration=None):
        super().__init__(parent)
        self.on_card = on_card
        self.score_browser = ScoreBrowser(self)
        self.config_data = configuration
        self.sort_stat="gihwr"
        self.descending=True
        self.visible_recs=[]
        self.selected = None
        self.background_size = None
        self.options = {}
        settings = getattr(configuration, "settings", None)
        self.guide = getattr(settings, "vertical_guide", "thalia_full")
        if self.guide not in ("thalia_full","thalia","narset","wanderer","off"):
            self.guide="thalia_full"
        with Image.open(Path(__file__).resolve().parents[1]/"portraits"/("thalia_hall.png" if self.guide in ("off","thalia_full") else self.guide+".png")) as img:
            self.art = img.convert("RGB")
        for key in ("samples","wheel","alsa","ohwr","gpwr"):
            self.options[key] = tk.BooleanVar(self, key in getattr(settings,"overlay_metrics",[]))
        self.snapshot = None
        self.data = None
        self.color_filter="All Decks"
        self.meter=tk.Canvas(self,height=62,width=1,highlightthickness=0,bg="#171931")
        self.meter.pack(side="bottom",fill="x")
        self.meter.bind("<Configure>",self.draw_meter)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, background=BG,
                                width=1, height=1, yscrollincrement=16)
        self.canvas.live_preview=True
        self.detail=tk.Canvas(self,height=152,width=1,highlightthickness=0,bd=0,bg=BG,yscrollincrement=8)
        self.detail.pack(side="bottom",fill="x")
        bind_scroll(self.detail,self.detail.yview_scroll)
        self.detail.bind("<Configure>",self.draw)
        self.scroll=tk.Canvas(self,width=13,height=1,highlightthickness=0,bd=0)
        self.scroll.pack(side="right",fill="y")
        self.canvas.configure(yscrollcommand=self._scroll_thumb)
        self.scroll.bind("<Configure>",lambda e:self._scroll_thumb(*self.canvas.yview()))
        self.scroll.bind("<Button-1>",self._scroll_press)
        self.scroll.bind("<B1-Motion>",self._scroll_drag)
        self.scroll.configure(cursor="hand2")
        bind_scroll(self.scroll,self.canvas.yview_scroll)
        self.heading=tk.Canvas(self,width=1,height=28,highlightthickness=0,bd=0)
        self.heading.pack(fill="x")
        self.heading.bind("<Button-1>",self._sort_click)
        self.heading.bind("<Motion>",lambda e:self.heading.configure(cursor="hand2" if self._stat_at(e.x) else ""))
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.draw)
        bind_scroll(self.canvas, self.canvas.yview_scroll)
        self.canvas.tag_bind("action", "<Enter>", lambda e: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("action", "<Leave>", lambda e: self.canvas.configure(cursor=""))
        self.canvas.bind("<Button-1>", self._select)

    def _scroll_thumb(self,first,last):
        rail=self.scroll
        h=rail.winfo_height()
        first,last=float(first),float(last)
        rail.delete("all")
        rail.create_rectangle(0,0,14,h,fill="#142338",outline="")
        rail.create_line(0,0,0,h,fill="#425166")
        rail.create_line(3,10,7,5,11,10,fill="#dec697")
        rail.create_line(3,h-10,7,h-5,11,h-10,fill="#dec697")
        track=max(1,h-32)
        self.thumb_top=16+first*track
        self.thumb_bottom=16+last*track
        if last-first<.999:
            rail.create_rectangle(4,self.thumb_top,10,self.thumb_bottom,fill="#b49a70",outline="")
            mid=(self.thumb_top+self.thumb_bottom)/2
            for dy in (-3,0,3):
                rail.create_line(4,mid+dy,11,mid+dy,fill="#604c35")
        else:
            rail.create_line(7,16,7,h-16,fill="#4d5d72")

    def _scroll_press(self,event):
        self.drag_offset=None
        if event.y<15 or event.y>self.scroll.winfo_height()-15:
            self.canvas.yview_scroll(-1 if event.y<15 else 1,"units")
        elif self.thumb_top<=event.y<=self.thumb_bottom:
            self.drag_offset=event.y-self.thumb_top
        else:
            self.canvas.yview_scroll(-1 if event.y<self.thumb_top else 1,"pages")

    def _scroll_drag(self,event):
        if getattr(self,"drag_offset",None) is not None:
            self.canvas.yview_moveto((event.y-16-self.drag_offset)/max(1,self.scroll.winfo_height()-32))

    def menu(self, parent):
        menu = tk.Menu(parent, tearoff=False)
        for key,title in zip(self.options, ("样本量","回传率","详情显示末见抓位","起手胜率","出场胜率")):
            menu.add_checkbutton(label=title, variable=self.options[key], command=self.save_options)
        menu.add_separator()
        for key,title in (("thalia_full","莎利亚 · 圣堂"),("thalia","莎利亚"),("wanderer","飘萍"),("narset","娜尔施"),("off","关闭背景")):
            menu.add_command(label=title,command=lambda k=key:self.choose(k))
        parent.add_cascade(label="推荐信息与背景",menu=menu)

    def choose(self,key):
        self.guide = key
        self.background_size = None
        if key != "off":
            with Image.open(Path(__file__).resolve().parents[1]/"portraits"/("thalia_hall.png" if key=="thalia_full" else key+".png")) as img:
                self.art = img.convert("RGB")
        self.save_options()

    def save_options(self):
        self.draw()
        if self.config_data:
            self.config_data.settings.overlay_metrics = [k for k,v in self.options.items() if v.get()]
            self.config_data.settings.vertical_guide = self.guide
            write_configuration(self.config_data)

    def _stat_at(self, x):
        return next((key for key, (a, b) in columns(self.heading.winfo_width()).items()
                     if a <= x < b), None)

    def _sort_click(self,event):
        stat = self._stat_at(event.x)
        if not stat or not self.data:
            return
        self.descending = not self.descending if stat == self.sort_stat else stat != "alsa"
        self.sort_stat = stat
        self.canvas.yview_moveto(0)
        self.draw()

    def _sort_value(self,rec):
        card = self.data[0][rec.card_name]
        if self.sort_stat == "score":
            value = rec.contextual_score
        elif self.sort_stat == "alsa":
            value = last_seen(card, self.color_filter)
        else:
            st = card.get("deck_colors", {}).get(self.color_filter, {})
            value = st.get(self.sort_stat)
            if not st.get("gihwr") or (self.sort_stat == "iwd" and not st.get("samples", 1)):
                value = None
        if value is None:
            return (1, 0)
        return (0, -value if self.descending else value)

    def _select(self,event):
        index = int((self.canvas.canvasy(event.y)-self.list_start)//self.row_height) if self.data and hasattr(self,"list_start") else -1
        if self.data and 0 <= index < len(self.visible_recs):
            name=self.visible_recs[index].card_name
            if self.selected != name:
                self.detail.yview_moveto(0)
                self.selected = name
                self.draw()
            a, b = columns(self.canvas.winfo_width())["score"]
            if a <= event.x < b:
                self.score_browser.open(name)
            else:
                self.on_card(name,self.canvas)

    def refresh(self, cards, recs, advisor, scores, pack, pick, picked):
        snap = (pack, pick, tuple(c.get("name") for c in cards))
        if self.snapshot != snap:
            from src.ui.components import CardToolTip
            tip=CardToolTip._active_tooltip
            if tip and tip.parent is self.canvas and tip.winfo_exists():
                tip._close()
            self.snapshot = snap
            self.selected = None
            self.canvas.yview_moveto(0)
            self.detail.yview_moveto(0)
        by_name = {c.get("name"): c for c in cards}
        unique = {}
        for rec in recs or []:
            if rec.card_name in by_name:
                unique.setdefault(rec.card_name, rec)
        self.data = (by_name, list(unique.values()), advisor, scores or {}, pack,
                     {c.get("name") for c in picked or []})
        self.score_browser.update(unique.values(), pack, pick)
        self.draw()

    def draw_meter(self,event=None):
        c=self.meter
        c.delete("all")
        w=c.winfo_width()
        scores=self.data[3] if self.data else {}
        ceiling=max(5,max(scores.values(),default=0))
        c.create_line(5,1,w-5,1,fill="#b29468")
        c.create_text(w/2,13,text="◇   颜色开放度   ◇",fill="#ffdfa1",font=("Microsoft YaHei UI",-13,"bold"))
        for i,(key,(title,color)) in enumerate(COLORS.items()):
            x=9+i*(w-10)/5
            length=(w-10)/5-9
            v=scores.get(key,0)
            c.create_text(x+length/2,35,text=title+" "+(f"{v:.1f}".removesuffix(".0") if scores else "—"),fill=color,font=("Microsoft YaHei UI",-13,"bold"))
            c.create_line(x,51,x+length,51,width=3,fill="#34425a")
            if v>0:
                c.create_line(x,51,x+length*v/ceiling,51,width=3,fill=color)

    def draw(self, event=None):
        self.draw_meter()
        c = self.canvas
        width = c.winfo_width()
        if width < 50 or self.data is None:
            return
        cards, recs, advisor, scores, pack, picked = self.data
        self.visible_recs=recs=sorted(recs,key=self._sort_value)
        c.delete("all")
        c.configure(cursor="")
        from PIL import ImageOps, ImageDraw
        from tkinter.font import Font
        w,h = width,c.winfo_height()
        if h < 10:
            return
        scale = min(1.05, max(.89, w/465))
        row = max(62, round(66*scale))
        top = -row
        self.list_start,self.row_height = top+row,row
        end = top+row*(1+len(recs))
        dw=self.detail.winfo_width()
        detail=round(172*scale)
        if int(self.detail.cget("height"))!=detail:
            self.detail.configure(height=detail)
        if dw<10:return
        size = (w,h,dw,detail,end,row)
        if size != self.background_size:
            bg = Image.new("RGB",(w,max(h,end)),BG)
            panel=Image.new("RGB",(dw,detail),BG)
            if self.guide != "off":
                panel=ImageOps.fit(self.art,(dw,detail),centering=(.94,.02))
                mask=Image.new("L",(dw,1))
                mask.putdata([int(143*max(0,min(1,(.75-x/dw)/.23))) for x in range(dw)])
                panel.paste(BG,(0,0,dw,detail),mask.resize((dw,detail)))
            self.detail_photo=ImageTk.PhotoImage(panel,master=self.detail)
            d=ImageDraw.Draw(bg,"RGBA")
            for x in range(w):
                glow=int(10*(1-abs(2*x/w-1)))
                d.line((x,0,x,end),fill=(14+glow,25+glow,43+glow,255))
            for y in range(0,end,row*2):
                d.rectangle((0,y,w,y+row-1),fill=(81,107,137,34))
            self.photo = ImageTk.PhotoImage(bg,master=c)
            self.background_size = size
        c.create_image(0,0,image=self.photo,anchor="nw")
        def line(x,y,value,color=TEXT,px=14,anchor="w",tag=None,limit=None):
            font = ("Microsoft YaHei UI",-round(px*scale),"bold" if px==15 or color==gold else "normal")
            if limit:
                f = Font(root=c,font=font)
                if f.measure(value)>limit:
                    while value and f.measure(value+"…")>limit:
                        value=value[:-1]
                    value+="…"
            c.create_text(x,y,text=value,font=font,fill=color,anchor=anchor,
                          tags=("action","card:"+tag) if tag else ())
        gold="#efd9ab"
        bounds = columns(w)
        centers = {key:(a+b)/2 for key,(a,b) in bounds.items()}
        stats_left = bounds["score"][0]
        head = self.heading
        head.delete("all")
        hh = 35
        if int(head.cget("height")) != hh:
            head.configure(height=hh)
        head.create_rectangle(0,0,w,hh,fill="#1a2b40",outline="")
        head.create_line(0,hh-1,w,hh-1,fill="#a28b63")
        head_font = ("Microsoft YaHei UI", -11 if w < 430 else -12 if w < 510 else -13, "bold")
        head.create_text(12,hh/2,text="牌名 · 颜色 / 费用",fill=gold,anchor="w",font=head_font)
        for key,title in STAT_TITLES.items():
            a,b = bounds[key]
            x = (a+b)/2
            active = key == self.sort_stat
            if active:
                head.create_rectangle(a,0,b,hh-2,fill="#30445e",outline="")
                head.create_line(a,hh-2,b,hh-2,fill=gold,width=2)
            arrow = ("▼" if self.descending else "▲") if active else "↕"
            head.create_text(x,hh/2,text=title+arrow,fill=gold,font=head_font)
        if self.selected not in [r.card_name for r in recs]:
            self.selected = recs[0].card_name if recs else None
        for j,r in enumerate(recs):
            name=r.card_name
            card=cards[name]
            st=card.get("deck_colors",{}).get(self.color_filter,{})
            y=top+row*(j+1.5)
            active=name==self.selected
            if active:
                chosen=r,card,st
                c.create_rectangle(0,y-row/2,w,y+row/2,outline="",fill="#334760",tags=("action","card:"+name))
                c.create_rectangle(0,y-row/2,3,y+row/2,fill=gold,outline="")
            draw_card_label(c, line, card, name, y, stats_left, active)
            a,b = bounds["score"]
            c.create_rectangle(a+2,y-21,b-2,y+21,fill="#273d56" if active else "#1e324b",
                               outline="#987e55" if active else "#334b66",tags=("action","card:"+name))
            line(centers["score"],y-8,f"{r.contextual_score:.1f}",gold,15,"center",name)
            line(centers["score"],y+10,"明细 ›",ACCENT,12,"center",name)
            line(centers["gihwr"],y,f"{st['gihwr']:.1f}%" if st.get("gihwr") else "—",TEXT,14,"center",name)
            v=st.get("iwd")
            if not st.get("samples",1) or not st.get("gihwr"):
                v=None
            line(centers["iwd"],y,f"{v:+.1f}" if v is not None else "—","#eca89b" if v and v<0 else "#98d8bf",14,"center",name)
            alsa = last_seen(card, self.color_filter)
            line(centers["alsa"],y,f"{alsa:.2f}" if alsa else "—",ACCENT,14,"center",name)
        c.configure(scrollregion=(0,0,w,max(h,end)))
        c=self.detail
        c.delete("all")
        w=dw
        end=0
        y=9
        c.create_image(0,0,image=self.detail_photo,anchor="nw")
        c.create_line(0,1,w,1,fill="#ae9566")
        for x,direction in ((5,1),(w-6,-1)):
            c.create_line(x,end+46,x,end+6,x+direction*40,end+6,fill="#95774c")
            c.create_line(x,end+17,x+direction*11,end+6,fill=gold)
        c.create_text(w-16,end+24,text="✧",fill="#b89b70",font=("Segoe UI Symbol",-12))
        def paragraph(value,color=TEXT,px=14):
            nonlocal y
            item=c.create_text(13,y,text=value,fill=color,anchor="nw",width=int(w*.60)-12 if self.guide!="off" else w-36,
                               font=("Microsoft YaHei UI",-round(px*scale),"bold"))
            y=c.bbox(item)[3]+3
        if recs:
            r,card,st=chosen
            paragraph("◇  "+display_name(r.card_name,card.get("set")),gold,16)
            if display_name(r.card_name,card.get("set")) != r.card_name:
                paragraph(r.card_name,MUTED,12)
            colors = "".join(COLORS[k][0] for k in card_colors(card)) or "无色"
            paragraph(f"{colors}  ·  费用  {mana_text(card)}",TEXT,13)
            roles={"removal":"去除","fixing_ramp":"调色加速","card_advantage":"牌张优势","evasion":"躲避式异能","combat_trick":"战斗诡计"}
            types={"Creature":"生物","Instant":"瞬间","Sorcery":"法术","Artifact":"神器","Enchantment":"结界","Land":"地","Planeswalker":"鹏洛客"}
            parts=[types[k] for k in card.get("types",[]) if k in types]+[roles[k] for k in r.tags if k in roles]
            paragraph("定位  ·  "+" / ".join(parts or ["其他"]),ACCENT)
            extra=[]
            for key,title in zip(self.options,("样本量","回传率","末见抓位","起手胜率","出场胜率")):
                if self.options[key].get():
                    val=r.wheel_chance if key=="wheel" else st.get(key)
                    if key == "alsa":
                        val = last_seen(card,self.color_filter)
                        extra.append(title+" "+(f"{val:.2f}" if val else "—"))
                        continue
                    value="—" if val is None else f"{val:,}" if key=="samples" else f"{val:.1f}" + ("" if key=="alsa" else "%")
                    extra.append(title+" "+value)
            if extra:
                paragraph("    ".join(extra),MUTED)
            paragraph("✦  推荐理由",gold)
            for reason in r.reasoning or score_lines(r,card)[-2:]:
                paragraph(reason)
            if y+20<=detail:
                paragraph(getattr(self,"detail_hint","单击牌名查看卡图与统计"),MUTED,12)
        c.configure(scrollregion=(0,0,w,max(detail,y+3)))
