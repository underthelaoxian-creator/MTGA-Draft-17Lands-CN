"""A non-modal, per-window browser for one pack's recommendation traces."""
import tkinter as tk
from tkinter import ttk

from src.card_names import display_name
from src.ui.score_details import score_steps
from src.utils import bind_scroll

BG, HEAD, RULE = "#101d30", "#192d46", "#304761"
GOLD, WHITE, MUTED = "#f4d6a1", "#f1f6ff", "#b7cbe4"
GREEN, RED = "#80e2ba", "#ffa594"
FONT = "Microsoft YaHei UI"


class ScoreBrowser:
    def __init__(self, parent):
        self.parent = parent
        self.window = None
        self.recs = {}
        self.pick = None
        self.name = None
        parent.bind("<Destroy>", self._destroy, add="+")

    def _destroy(self, event):
        if event.widget is self.parent:
            self.close()

    def update(self, recs, pack, pick):
        by_name = {}
        for rec in recs or ():
            by_name.setdefault(rec.card_name, rec)
        if self.pick != (pack, pick) or self.name not in by_name:
            self.close()
        self.recs = by_name
        self.pick = (pack, pick)
        if self.window:
            self.window.render(reset=False)

    def close(self):
        if self.window:
            if self.window.winfo_exists():
                self.window.destroy()
            self.window = None
        self.name = None

    def open_selected(self, tree):
        selected = tree.selection()
        name = tree.item(selected[0], "text") if selected else None
        self.open(name or next(iter(self.recs), None))

    def score_click(self, event):
        """Column ids remain stable when display columns are rearranged."""
        tree = event.widget
        if tree.identify_region(event.x, event.y) != "cell":
            return False
        column = tree.identify_column(event.x)
        if not column or tree.column(column, "id") != "value":
            return False
        row = tree.identify_row(event.y)
        return bool(row and self.open(tree.item(row, "text")))

    def open(self, name):
        if name not in self.recs:
            return False
        from src.ui.components import CardToolTip
        tip = CardToolTip._active_tooltip
        if tip and tip.winfo_exists():
            tip._close()
        self.name = name
        if self.window is None:
            self.window = ScoreWindow(self)
        self.window.render(reset=True)
        self.window.lift()
        return True

    def move(self, direction):
        names = list(self.recs)
        self.name = names[(names.index(self.name) + direction) % len(names)]
        self.window.render(reset=True)


class ScoreWindow(tk.Toplevel):
    def __init__(self, browser):
        owner = browser.parent.winfo_toplevel()
        super().__init__(owner)
        self.browser = browser
        self.withdraw()
        self.title("推荐分明细")
        self.transient(owner)
        if owner.attributes("-topmost"):
            self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", browser.close)
        self.bind("<Escape>", lambda e: browser.close())
        for key, direction in (("Left", -1), ("Right", 1)):
            self.bind(f"<{key}>", lambda e, d=direction: browser.move(d))

        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(448, sw - 32), min(790, sh - 110)
        left = owner.winfo_rootx()
        right = left + owner.winfo_width()
        x = right + 12 if right + 24 + w <= sw else left - w - 12
        if x < 0:
            x = sw - w - 14
        y = max(10, min(owner.winfo_rooty(), sh - h - 96))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(322, 315)

        self.head = tk.Canvas(self, height=90, width=1, bd=0, highlightthickness=0)
        self.head.pack(fill="x")
        self.head.bind("<Configure>", self._heading)
        nav = tk.Frame(self)
        nav.pack(side="bottom", fill="x")
        self.controls = []
        for title, side, direction in (("‹  上一张", "left", -1), ("下一张  ›", "right", 1)):
            btn = tk.Button(nav, text=title, cursor="hand2", command=lambda d=direction: browser.move(d))
            btn.pack(side=side, padx=9, pady=7)
            btn.tk.call(btn, "configure", "-bg", "#294462", "-fg", WHITE, "-relief", "flat",
                        "-activebackground", "#3d5978", "-activeforeground", WHITE,
                        "-font", (FONT, -13, "bold"), "-padx", 10, "-pady", 4, "-bd", 0)
            self.controls.append(btn)
        self.position = tk.Label(nav)
        self.position.pack(expand=True, fill="both")
        nav.tk.call(nav, "configure", "-bg", HEAD)
        self.position.tk.call(self.position, "configure", "-font", (FONT, -12), "-fg", MUTED, "-bg", HEAD)
        self.body = tk.Canvas(self, width=1, height=1, bd=0, highlightthickness=0)
        self.head.configure(bg=HEAD)
        self.body.configure(bg=BG)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.body.yview)
        scroll.pack(side="right", fill="y")
        self.body.configure(yscrollcommand=scroll.set, yscrollincrement=12)
        self.body.pack(expand=True, fill="both")
        self.body.bind("<Configure>", self._draw)
        bind_scroll(self.body, self.body.yview_scroll)
        for key, direction in (("Prior", -1), ("Next", 1)):
            self.bind(f"<{key}>", lambda e, d=direction: self.body.yview_scroll(d, "pages"))
        self.deiconify()

    def render(self, reset):
        b = self.browser
        self.rec = b.recs[b.name]
        self.steps = score_steps(self.rec)
        self.position.configure(text=f"按推荐分   {list(b.recs).index(b.name)+1} / {len(b.recs)}")
        for btn in self.controls:
            btn.configure(state="normal" if len(b.recs) > 1 else "disabled")
        self._heading()
        self._draw()
        if reset:
            self.body.yview_moveto(0)

    def _heading(self, event=None):
        c = self.head
        w = c.winfo_width()
        if w < 100 or not hasattr(self, "rec"):
            return
        c.delete("all")
        r = self.rec
        pack, pick = self.browser.pick
        code = r.archetype if r.archetype != "All Decks" else r.score_trace.colors
        colors = f"{code.translate(str.maketrans('WUBRG', '白蓝黑红绿'))} {code}" if code else "未确定"
        c.create_text(16, 17, text=f"第 {pack} 包 · 第 {pick} 抓     主色 {colors}",
                      fill=MUTED, font=(FONT, -12), anchor="w")
        name = display_name(r.card_name, r.set_code)
        line = c.create_text(15, 31, text=name, font=(FONT, -18, "bold"),
                             fill=WHITE, width=w-130, anchor="nw")
        y = c.bbox(line)[3]
        if name != r.card_name:
            sub = c.create_text(16, y+2, text=r.card_name, font=("Segoe UI", -13),
                                fill=MUTED, width=w-132, anchor="nw")
            y = c.bbox(sub)[3]
        height = max(84, y+11)
        c.create_text(w-16, 21, text="最终推荐分", fill=GOLD, font=(FONT, -12), anchor="e")
        c.create_text(w-15, 51, text=f"{r.contextual_score:.1f}", anchor="e",
                      fill=GOLD, font=("Segoe UI", -29, "bold"))
        c.create_line(0, height-1, w, height-1, fill="#a68c60")
        if int(c["height"]) != height:
            c.configure(height=height)

    def _draw(self, event=None):
        c = self.body
        w = c.winfo_width()
        if w < 100 or not hasattr(self, "steps"):
            return
        c.delete("all")
        y = 0
        for i, step in enumerate(self.steps, 1):
            is_total = i == len(self.steps)
            if is_total:
                c.create_rectangle(0, y, w, y+150, fill="#20344a", outline="")
            tone = (GREEN if step.amount.startswith("+") else
                    RED if step.amount.startswith(("-", "−")) else MUTED)
            c.create_text(16, y+21, text=f"{i:02}", fill="#86a6ca",
                          font=("Segoe UI", -12, "bold"), anchor="w")
            c.create_text(44, y+21, text=step.title, anchor="w", fill=GOLD if is_total else WHITE,
                          font=(FONT, -14, "bold"))
            c.create_text(w-16, y+21, text=step.amount, anchor="e",
                          fill=GOLD if is_total else tone, font=(FONT, -16, "bold"), tags="amount")
            reason = c.create_text(44, y+36, text=step.reason, fill=MUTED, anchor="nw",
                                   width=w-60, font=(FONT, -13), tags="reason")
            y = c.bbox(reason)[3]+12
            c.create_line(16, y-1, w-16, y-1, fill=RULE)
        c.create_rectangle(0, y, w, y+150, fill=BG, outline="")
        note = c.create_text(16, y+12, anchor="nw", fill="#9eb4d0", font=(FONT, -12), width=w-32,
                             text="中间值为近似显示，补充包表格显示整数。评分采用牌池识别的主色。表格的色组筛选和回传率均不参与计分。")
        c.configure(scrollregion=(0, 0, w, c.bbox(note)[3]+24))
