"""Multiline card labels for the two overlay pack tables."""
import tkinter as tk
from tkinter.font import Font

from src.ui.live_picks import draw_card_label


class PackLabels:
    def __init__(self, manager):
        t = self.tree = manager.tree
        self.cards = {}
        self.cells = []
        self.pending = None
        self.fonts = {}
        t.tk.call("ttk::style", "configure", "PackCard.Treeview", "-rowheight", 57,
                  "-font", ("Microsoft YaHei UI", -13), "-background", "#101d30",
                  "-fieldbackground", "#101d30")
        t.tk.call(t, "configure", "-style", "PackCard.Treeview")
        t.tag_configure("bw_odd",background="#101d30",foreground="#eef3ff")
        t.tag_configure("bw_even",background="#19293e",foreground="#eef3ff")
        for field, title, width in (("name","牌名 · 颜色 / 费用",216),("value","推荐分",70),
                                   ("gihwr","上手胜率",90),("alsa","末见抓位",100)):
            if field in t["columns"]:
                t.base_labels[field] = title
                t.heading(field, text=title)
                t.column(field, width=width, minwidth=136 if field=="name" else width-8,
                         stretch=field=="name")
        if "add_btn" in t["columns"]:
            t.column("add_btn", width=26, minwidth=24, stretch=False)
        def scroll(first,last):
            manager._scrollbar.set(first,last)
            self.schedule()
        t.configure(yscrollcommand=scroll)
        for event in ("<Configure>", "<Map>", "<<TreeviewSelect>>", "<ButtonRelease-1>", "<B1-Motion>"):
            t.bind(event, self.schedule, add="+")
        t.bind("<Destroy>", self.cancel, add="+")

    def cancel(self, event=None):
        if self.pending:
            self.tree.after_cancel(self.pending)
            self.pending = None

    def reset(self):
        self.cards.clear()
        self.schedule()

    def schedule(self, event=None):
        if not self.pending:
            self.pending = self.tree.after_idle(self.paint)

    def cell(self, index):
        if index == len(self.cells):
            t = self.tree
            c = tk.Canvas(t, highlightthickness=0, bd=0, cursor="hand2",width=1,height=1)
            for ev in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                c.bind(ev, lambda e,seq=ev:t.event_generate(seq, x=e.x_root-t.winfo_rootx(),
                                                            y=e.y_root-t.winfo_rooty()))
            # The application wheel handler routes events to the parent tree.
            self.cells.append(c)
        return self.cells[index]

    def paint(self):
        self.pending = None
        t = self.tree
        if not t.winfo_ismapped():
            return
        selected = set(t.selection())
        count = 0
        for iid in t.get_children():
            if iid not in self.cards:
                continue
            bounds = t.bbox(iid, "name")
            if not bounds:
                continue
            x,y,w,h = bounds
            c = self.cell(count)
            count += 1
            c.place(x=x,y=y,width=w,height=h)
            card, elite = self.cards[iid]
            active = iid in selected
            tag = t.item(iid,"tags")[0]
            bg = "#314966" if active else {"picked":"#175740","elite_bomb":"#503619",
                "bw_even":"#19293e"}.get(tag,"#101d30")
            c.configure(bg=bg)
            c.delete("all")
            def line(x,y,value,color,px,anchor="w",tag=None,limit=None):
                if px not in self.fonts:
                    self.fonts[px] = Font(root=t,family="Microsoft YaHei UI",size=-px,
                                          weight="bold" if px==14 else "normal")
                font = self.fonts[px]
                if limit and font.measure(value)>limit:
                    while value and font.measure(value+"…")>limit:
                        value = value[:-1]
                    value += "…"
                c.create_text(x,y,text=value,anchor=anchor,font=font,fill=color)
            draw_card_label(c,line,card,card["name"],h/2,w,active,elite)
        for c in self.cells[count:]:
            c.place_forget()
