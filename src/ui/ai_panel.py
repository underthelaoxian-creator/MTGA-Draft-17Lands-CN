"""AI companion to the standard live picks view."""
from concurrent.futures import ThreadPoolExecutor
import json
import logging
from tkinter import ttk, messagebox, StringVar, Toplevel
from src.ai_session import Session, snapshot, REVIEWS, write_json
from src.draft_ai import MODELS
from src.card_names import display_name

LOG = logging.getLogger(__name__)
RATINGS = ("完全认同", "可以接受，有多个合理选择", "不太认同", "明显错误", "无法判断")


class AiPanel(ttk.Frame):
    def __init__(self, parent, scanner):
        super().__init__(parent, padding=6)
        self.scanner = scanner
        self.session = Session()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.last = self.pending = self.result = None
        self.active = False
        self.model = StringVar(self, MODELS[0])
        row = ttk.Frame(self)
        row.pack(fill="x")
        self.status = ttk.Label(row, text="等待轮抽")
        self.status.pack(side="left", fill="x", expand=True)
        select = ttk.Combobox(row, textvariable=self.model, values=MODELS, width=10, state="readonly")
        select.pack(side="right")
        select.bind("<<ComboboxSelected>>", lambda _: self.draw())
        ttk.Label(self, text="历史选择倾向 · 非胜率  /  前三项标星").pack(anchor="w", pady=5)
        bar = ttk.Frame(self)
        bar.pack(side="bottom", fill="x", pady=4)
        ttk.Button(bar, text="复盘与评价", command=self.review).pack(side="right")
        ttk.Label(bar, text="仅本机记录 · 前 8 抓").pack(side="left")
        self.table = ttk.Treeview(self, columns=("rank", "name", "prob"), show="headings", height=8)
        for key, title, width in [("rank", "#", 44), ("name", "候选牌", 165), ("prob", "倾向", 75)]:
            self.table.heading(key, text=title)
            self.table.column(key, width=width, minwidth=36, stretch=key=="name",
                              anchor="w" if key=="name" else "center")
        scroll = ttk.Scrollbar(self, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.bind("<Destroy>", self.close)

    def close(self, event):
        if event.widget is self:
            self.worker.shutdown(wait=False, cancel_futures=True)

    def activate(self):
        if not self.active:
            self.active = True
            self.refresh()

    def refresh(self):
        if not self.active:
            return
        state = snapshot(self.scanner)
        if self.last == state:
            return
        self.last = state
        self.result = None
        self.draw()
        self.status.configure(text="读取本地模型…")
        if self.pending is not None:
            self.pending.cancel()
        self.pending = self.worker.submit(self.calculate, state, self.model.get())
        self.after(50, self.poll, self.pending, state)

    def calculate(self, state, shown):
        ids = set(state[-1])
        for cards in state[-2].values():
            ids.update(cards)
        fallback = {}
        for aid in ids:
            if self.session.code == state[0] and aid in self.session.engine.by_id:
                continue
            data = self.scanner.set_data.get_data_by_id([aid])
            if data:
                fallback[aid] = data[0].get("name", "")
        return self.session.update(state, fallback, shown)

    def poll(self, job, state):
        if self.pending is not job:
            return
        if not job.done():
            self.after(60, self.poll, job, state)
            return
        if snapshot(self.scanner) != state:
            self.refresh()
            return
        try:
            text, self.result, _ = job.result()
        except FileNotFoundError:
            text = f"{state[0]} 缺少 AI 资源包"
        except Exception:
            LOG.exception("Local AI evaluation failed")
            text = "AI 无法读取资源或写入复盘"
        self.status.configure(text=text)
        self.draw()

    def draw(self):
        self.table.delete(*self.table.get_children())
        if self.result:
            for i, (name, prob) in enumerate(self.result[self.model.get()], 1):
                self.table.insert("", "end", values=(f"★{i}" if i<=3 else i,
                                  display_name(name, self.last[0]), f"{prob:.1%}"))

    def review(self):
        files = sorted(self.session.folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            messagebox.showinfo("AI 复盘", "尚未记录抓位。请在轮抽时打开 AI 页。", parent=self)
            return
        win = Toplevel(self)
        win.title("AI 复盘 · 对首选的评价")
        win.attributes("-topmost", True)
        win.geometry("500x560")
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        draft = ttk.Combobox(box, values=[p.stem for p in files], state="readonly")
        draft.pack(fill="x")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=8)
        turn = ttk.Combobox(row, width=9, state="readonly")
        turn.pack(side="left")
        model = ttk.Combobox(row, width=12, values=MODELS, state="readonly")
        model.set(self.model.get())
        model.pack(side="right")
        choice = ttk.Label(box)
        choice.pack(anchor="w")
        cards = ttk.Treeview(box, show="tree", height=12)
        cards.pack(fill="both", expand=True, pady=6)
        rating = ttk.Combobox(box, values=RATINGS, state="readonly")
        rating.pack(fill="x")
        ttk.Label(box, text="原因或其他合理选择（可选）").pack(anchor="w", pady=(6,0))
        note = ttk.Entry(box)
        note.pack(fill="x")
        feedback = ttk.Label(box)
        feedback.pack(anchor="w")
        def load(*_):
            try:
                path = files[draft.current()]
                log = json.loads(path.read_text(encoding="utf-8"))
                keys = list(log["turns"])
                turn.configure(values=keys)
                turn.set(keys[-1] if keys else "")
                feedbacks = path.with_suffix(".feedback")
                votes = json.loads(feedbacks.read_text(encoding="utf-8")) if feedbacks.exists() else {}
                def show(*_):
                    cards.delete(*cards.get_children())
                    data = log["turns"].get(turn.get())
                    feedback.configure(text="")
                    note.delete(0, "end")
                    rating.set("")
                    if not data:
                        choice.configure(text="本场暂无可评抓位")
                        return
                    actual = display_name(data.get("choice", "未记录"), log["series"])
                    choice.configure(text=f"包号-抓次  {turn.get()}    实拿  {actual}")
                    for name, p in data["probabilities"][model.get()]:
                        cards.insert("", "end", text=f"{p:6.1%}    {display_name(name, log['series'])}  ·  {name}")
                    value = votes.get(turn.get(), {}).get(model.get(), {})
                    rating.set(value.get("rating", ""))
                    note.insert(0, value.get("note", ""))
                def save():
                    if not turn.get() or not rating.get():
                        feedback.configure(text="请先选择抓位和评价")
                        return
                    try:
                        current = json.loads(feedbacks.read_text(encoding="utf-8")) if feedbacks.exists() else {}
                        current.setdefault(turn.get(), {})[model.get()] = dict(rating=rating.get(), note=note.get())
                        write_json(feedbacks, current)
                        votes.update(current)
                        feedback.configure(text="已保存到本机")
                    except (OSError, ValueError):
                        feedback.configure(text="保存失败，请检查文件与写入权限")
                turn.bind("<<ComboboxSelected>>", show)
                model.bind("<<ComboboxSelected>>", show)
                submit.configure(command=save, state="normal")
                show()
            except (OSError, ValueError, KeyError):
                submit.configure(state="disabled")
                feedback.configure(text="无法读取本场记录")
        submit = ttk.Button(box, text="保存评价")
        submit.pack(fill="x")
        draft.bind("<<ComboboxSelected>>", load)
        draft.current(0)
        load()
