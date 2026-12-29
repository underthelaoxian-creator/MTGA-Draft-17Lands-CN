"""
src/ui/windows/suggest_deck.py
Professional Deck Builder Panel.
Uses the Advisor Engine to suggest optimal archetypes from the pool.
Displays Main Deck and Sideboard in separate notebook tabs.
Includes a 10,000 game Monte Carlo Simulation for elite pro-level analysis.
"""

import queue
import tkinter
from tkinter import ttk
from typing import Dict, Any, List
import random
import requests
import urllib.parse
import hashlib
import os
import io
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageTk

from src import constants
from src.advisor.deck_builder import active_deck_colors
from src.card_logic import copy_deck
from src.deck import Deck
from src.ui.styles import Theme
from src.card_names import display_name
from src.ui.components import DynamicTreeviewManager, CardToolTip, AutoScrollbar
from src.utils import bind_scroll, normalize_color_string


def _sorted_sides(suggestion):
    """A suggestion's main deck and sideboard, by mana value and name."""
    deck = Deck.from_lists(
        suggestion.get("deck_cards", []), suggestion.get("sideboard_cards", [])
    )

    def card_sort_key(card):
        return (
            card.get(constants.DATA_FIELD_CMC, 0),
            card.get(constants.DATA_FIELD_NAME, ""),
        )

    return sorted(deck.main, key=card_sort_key), sorted(deck.sideboard, key=card_sort_key)


class SuggestDeckPanel(ttk.Frame):
    def __init__(
        self,
        parent,
        draft_manager,
        configuration,
        on_export_custom=None,
        app_context=None,
    ):
        super().__init__(parent)
        self.draft = draft_manager
        self.configuration = configuration
        self.on_export_custom = on_export_custom
        self.app_context = app_context

        self.suggestions: Dict[str, Any] = {}
        self.current_deck_list: List[Dict] = []
        self.current_sb_list: List[Dict] = []
        self.current_build_context = None
        self.current_archetype_key: str = ""

        self.is_building = False

        self.image_executor = ThreadPoolExecutor(max_workers=4)
        self.sim_executor = ThreadPoolExecutor(max_workers=1)
        self.hand_images = []
        self.hand_frames = []

        self._build_ui()

    @property
    def table(self) -> ttk.Treeview:
        """Dynamically retrieves the current Main Deck tree widget from the manager."""
        return self.table_manager.tree if hasattr(self, "table_manager") else None

    @property
    def sb_table(self) -> ttk.Treeview:
        """Dynamically retrieves the current Sideboard tree widget from the manager."""
        return self.sb_manager.tree if hasattr(self, "sb_manager") else None

    def refresh(self):
        """Triggers the archetype building algorithm and refreshes the view."""
        self._calculate_suggestions()

    def _build_ui(self):
        self.header = ttk.Frame(self, style="Card.TFrame", padding=Theme.scaled_val(5))
        self.header.pack(fill="x", pady=Theme.scaled_val((0, 0)))

        # --- Row 1: Archetype Controls ---
        self.arch_frame = ttk.Frame(self.header, style="Card.TFrame")
        self.arch_frame.pack(fill="x")

        self.lbl_archetype = ttk.Label(
            self.arch_frame,
            text="AI 建议：",
            font=Theme.scaled_font(8, "bold"),
            bootstyle="primary",
        )
        self.lbl_archetype.pack(side="left", padx=Theme.scaled_val(5))
        Theme.bind_theme_change(self, self._on_theme_change)

        self.var_archetype = tkinter.StringVar()
        self.om_archetype = ttk.OptionMenu(
            self.arch_frame,
            self.var_archetype,
            "",
            style="TMenubutton",
            command=self._on_deck_selection_change,
        )
        self.om_archetype.pack(
            side="left", padx=Theme.scaled_val(10), fill="x", expand=True
        )

        self.btn_copy = ttk.Button(
            self.arch_frame, text="复制套牌", width=12, command=self._copy_to_clipboard
        )
        self.btn_copy.pack(side="right", padx=Theme.scaled_val(5))

        if self.on_export_custom:
            self.btn_export_builder = ttk.Button(
                self.arch_frame,
                text="自定义构筑",
                bootstyle="info-outline",
                command=lambda: self.on_export_custom(
                    self.current_deck_list,
                    self.current_sb_list,
                    self.current_build_context,
                ),
            )
            self.btn_export_builder.pack(side="right", padx=Theme.scaled_val(5))

        self.notes_frame = ttk.Frame(
            self, style="Card.TFrame", padding=Theme.scaled_val((10, 0, 5, 5))
        )
        self.notes_frame.pack(fill="x", pady=Theme.scaled_val((0, 5)))
        self.lbl_deck_notes = ttk.Label(
            self.notes_frame,
            text="",
            font=Theme.scaled_font(9),
            bootstyle="info",
        )
        self.lbl_deck_notes.pack(side="left", padx=Theme.scaled_val(5))

        # Replaced PanedWindow with a Notebook to give the tables maximum vertical space
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        # Main Deck Tab
        self.deck_frame = ttk.Frame(self.notebook, padding=Theme.scaled_val(2))
        self.notebook.add(self.deck_frame, text=" 主牌（0） ")

        cols = ["name", "count", "cmc", "types", "colors", "gihwr"]
        self.table_manager = DynamicTreeviewManager(
            self.deck_frame,
            view_id="deck_builder",
            configuration=self.configuration,
            on_update_callback=self.refresh,
            static_columns=cols,
        )
        self.table_manager.pack(fill="both", expand=True)

        # Sideboard Tab
        self.sb_frame = ttk.Frame(self.notebook, padding=Theme.scaled_val(2))
        self.notebook.add(self.sb_frame, text=" 备牌 ")

        self.sb_manager = DynamicTreeviewManager(
            self.sb_frame,
            view_id="deck_builder",
            configuration=self.configuration,
            on_update_callback=self.refresh,
            static_columns=cols,
        )
        self.sb_manager.pack(fill="both", expand=True)

        # Stats Tab
        self.stats_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.stats_tab, text=" 统计与分析 ")

        self.stats_tab.rowconfigure(0, weight=1)
        self.stats_tab.columnconfigure(0, weight=1)

        self.stats_canvas = tkinter.Canvas(
            self.stats_tab, highlightthickness=0, bg=Theme.BG_PRIMARY
        )
        self.stats_scrollbar = AutoScrollbar(
            self.stats_tab, orient="vertical", command=self.stats_canvas.yview
        )

        self.stats_canvas.grid(row=0, column=0, sticky="nsew")
        self.stats_scrollbar.grid(row=0, column=1, sticky="ns")
        self.stats_canvas.configure(yscrollcommand=self.stats_scrollbar.set)

        self.stats_frame = ttk.Frame(self.stats_canvas, padding=Theme.scaled_val(15))
        self.stats_canvas_window = self.stats_canvas.create_window(
            (0, 0), window=self.stats_frame, anchor="nw"
        )

        def _on_content_resize(event):
            self.stats_canvas.configure(scrollregion=self.stats_canvas.bbox("all"))

        def _on_canvas_resize(event):
            self.stats_canvas.itemconfig(self.stats_canvas_window, width=event.width)

        self.stats_frame.bind("<Configure>", _on_content_resize)
        self.stats_canvas.bind("<Configure>", _on_canvas_resize)

        bind_scroll(self.stats_canvas, self.stats_canvas.yview_scroll)
        bind_scroll(self.stats_frame, self.stats_canvas.yview_scroll)
        self.stats_frame.bind(
            "<Enter>",
            lambda e: bind_scroll(self.stats_frame, self.stats_canvas.yview_scroll),
        )

        # --- SIMULATION & SAMPLE HAND TAB ---
        self.hand_tab = ttk.Frame(self.notebook, padding=Theme.scaled_val(15))
        self.notebook.add(self.hand_tab, text=" 模拟与起手示例 ")

        # Two Columns: 0 = Hand Canvas, 1 = Monte Carlo
        self.hand_tab.columnconfigure(0, weight=3)
        self.hand_tab.columnconfigure(1, weight=5)
        self.hand_tab.rowconfigure(1, weight=1)

        hand_control_bar = ttk.Frame(self.hand_tab)
        hand_control_bar.grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=Theme.scaled_val((0, 15))
        )

        self.btn_draw = ttk.Button(
            hand_control_bar,
            text="重新抽起手",
            command=self._draw_sample_hand,
            bootstyle="success-outline",
            width=16,
        )
        self.btn_draw.pack(side="left", padx=Theme.scaled_val(5))

        # Left Column: Scrollable Canvas for Sample Hand
        self.hand_canvas_frame = ttk.Frame(self.hand_tab)
        self.hand_canvas_frame.grid(
            row=1, column=0, sticky="nsew", padx=Theme.scaled_val((0, 15))
        )
        self.hand_canvas_frame.rowconfigure(0, weight=1)
        self.hand_canvas_frame.columnconfigure(0, weight=1)

        self.hand_canvas = tkinter.Canvas(
            self.hand_canvas_frame, highlightthickness=0, bg=Theme.BG_PRIMARY
        )
        self.hand_scrollbar = AutoScrollbar(
            self.hand_canvas_frame, orient="vertical", command=self.hand_canvas.yview
        )
        self.hand_canvas.grid(row=0, column=0, sticky="nsew")
        self.hand_scrollbar.grid(row=0, column=1, sticky="ns")
        self.hand_canvas.configure(yscrollcommand=self.hand_scrollbar.set)

        self.hand_container = ttk.Frame(self.hand_canvas)
        self.hand_canvas_window = self.hand_canvas.create_window(
            (0, 0), window=self.hand_container, anchor="n"
        )

        def _on_hand_content_resize(event):
            self.hand_canvas.configure(scrollregion=self.hand_canvas.bbox("all"))

        def _on_hand_canvas_resize(event):
            self.hand_canvas.itemconfig(self.hand_canvas_window, width=event.width)

        self.hand_container.bind("<Configure>", _on_hand_content_resize)
        self.hand_canvas.bind("<Configure>", _on_hand_canvas_resize)

        bind_scroll(self.hand_canvas, self.hand_canvas.yview_scroll)
        bind_scroll(self.hand_container, self.hand_canvas.yview_scroll)
        self.hand_container.bind(
            "<Enter>",
            lambda e: bind_scroll(self.hand_container, self.hand_canvas.yview_scroll),
        )

        # Right Column: Scrollable Monte Carlo Simulation
        self.sim_outer_frame = ttk.Labelframe(
            self.hand_tab,
            text=" 蒙特卡洛模拟（10,000 局） ",
            padding=Theme.scaled_val(5),
        )
        self.sim_outer_frame.grid(row=1, column=1, sticky="nsew")

        self.sim_canvas = tkinter.Canvas(
            self.sim_outer_frame, highlightthickness=0, bg=Theme.BG_PRIMARY
        )
        self.sim_scrollbar = AutoScrollbar(
            self.sim_outer_frame, orient="vertical", command=self.sim_canvas.yview
        )
        self.sim_canvas.grid(row=0, column=0, sticky="nsew")
        self.sim_scrollbar.grid(row=0, column=1, sticky="ns")
        self.sim_outer_frame.rowconfigure(0, weight=1)
        self.sim_outer_frame.columnconfigure(0, weight=1)

        self.sim_canvas.configure(yscrollcommand=self.sim_scrollbar.set)

        self.sim_frame = ttk.Frame(self.sim_canvas, padding=Theme.scaled_val(15))
        self.sim_canvas_window = self.sim_canvas.create_window(
            (0, 0), window=self.sim_frame, anchor="nw"
        )

        def _on_sim_frame_resize(event):
            self.sim_canvas.configure(scrollregion=self.sim_canvas.bbox("all"))

        def _on_sim_canvas_resize(event):
            self.sim_canvas.itemconfig(self.sim_canvas_window, width=event.width)
            # Guarantee wrapped labels fit without clipping
            wrap_w = max(Theme.scaled_val(200), event.width - Theme.scaled_val(40))
            for child in self.sim_frame.winfo_children():
                if isinstance(child, ttk.Label) and getattr(
                    child, "is_dynamic_wrap", False
                ):
                    child.configure(wraplength=wrap_w)
            self.sim_canvas.configure(scrollregion=self.sim_canvas.bbox("all"))

        self.sim_frame.bind("<Configure>", _on_sim_frame_resize)
        self.sim_canvas.bind("<Configure>", _on_sim_canvas_resize)

        bind_scroll(self.sim_canvas, self.sim_canvas.yview_scroll)
        bind_scroll(self.sim_frame, self.sim_canvas.yview_scroll)
        self.sim_frame.bind(
            "<Enter>",
            lambda e: bind_scroll(self.sim_frame, self.sim_canvas.yview_scroll),
        )

        self.sim_label = ttk.Label(
            self.sim_frame,
            text="请生成套牌以进行分析。",
            font=Theme.scaled_font(11),
        )
        self.sim_label.is_dynamic_wrap = True
        self.sim_label.pack(pady=Theme.scaled_val(20))

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _clear_table(self):
        """Highly defensive UI clearing to prevent attribute errors during state transitions."""
        table = getattr(self, "table", None)
        if table:
            for item in table.get_children():
                table.delete(item)

        sb_table = getattr(self, "sb_table", None)
        if sb_table:
            for item in sb_table.get_children():
                sb_table.delete(item)

        stats_frame = getattr(self, "stats_frame", None)
        if stats_frame and stats_frame.winfo_exists():
            for widget in stats_frame.winfo_children():
                widget.destroy()

        sim_frame = getattr(self, "sim_frame", None)
        if sim_frame and sim_frame.winfo_exists():
            for widget in sim_frame.winfo_children():
                widget.destroy()

        if hasattr(self, "_clear_sample_hand"):
            self._clear_sample_hand()

        self.current_deck_list = []
        self.current_sb_list = []
        self.current_build_context = None

        notebook = getattr(self, "notebook", None)
        deck_frame = getattr(self, "deck_frame", None)
        if notebook and deck_frame:
            try:
                notebook.tab(deck_frame, text=" 主牌（0） ")
            except Exception:
                pass

    def _on_tab_changed(self, event):
        current_tab = self.notebook.tab(self.notebook.select(), "text")
        if "模拟与起手示例" in current_tab:
            # Automatically draw a fresh hand when viewing the tab to ensure it's always responsive
            self._draw_sample_hand()

    def _show_sim_error(self, error):
        sim_frame = getattr(self, "sim_frame", None)
        if not sim_frame or not sim_frame.winfo_exists():
            return

        for widget in sim_frame.winfo_children():
            widget.destroy()
        ttk.Label(
            sim_frame,
            text=f"模拟错误：\n{error}",
            bootstyle="danger",
            wraplength=Theme.scaled_val(300),
        ).pack(pady=Theme.scaled_val(20))

    def _show_sim_results(self, stats):
        sim_frame = getattr(self, "sim_frame", None)
        if not sim_frame or not sim_frame.winfo_exists():
            return

        for widget in sim_frame.winfo_children():
            widget.destroy()

        if not stats:
            ttk.Label(
                sim_frame,
                text="套牌必须正好有 40 张牌才能分析。",
                bootstyle="warning",
            ).pack(pady=Theme.scaled_val(20))
            return

        def _add_stat(label, value, thresholds, reverse=False, is_percent=True):
            frame = ttk.Frame(sim_frame)
            frame.pack(fill="x", pady=Theme.scaled_val(2))
            ttk.Label(frame, text=label, font=Theme.scaled_font(10, "bold")).pack(
                side="left"
            )

            good_val, fair_val = thresholds

            if not reverse:
                if value >= good_val:
                    icon, color = "🟢 优秀", "success"
                elif value >= fair_val:
                    icon, color = "🟡 一般", "warning"
                else:
                    icon, color = "🔴 较差", "danger"
            else:
                if value <= good_val:
                    icon, color = "🟢 优秀", "success"
                elif value <= fair_val:
                    icon, color = "🟡 一般", "warning"
                else:
                    icon, color = "🔴 较差", "danger"

            val_str = f"{value:.1f}%" if is_percent else f"{value:.2f}"

            right_frame = ttk.Frame(frame)
            right_frame.pack(side="right")

            ttk.Label(
                right_frame,
                text=val_str,
                font=Theme.scaled_font(10, "bold"),
                width=6,
                anchor="e",
            ).pack(side="left", padx=Theme.scaled_val((0, 6)))

            ttk.Label(
                right_frame,
                text=icon,
                font=Theme.scaled_font(10, "bold"),
                bootstyle=color,
                anchor="w",
            ).pack(side="left")

        ttk.Label(
            sim_frame,
            text="稳定性指标",
            bootstyle="primary",
            font=Theme.scaled_font(10, "bold"),
        ).pack(anchor="w", pady=Theme.scaled_val((0, 5)))

        _add_stat("第 2 回合施放二费牌：", stats["cast_t2"], (65, 50))
        _add_stat("第 3 回合施放三费牌：", stats["cast_t3"], (65, 50))
        _add_stat("第 4 回合施放四费牌：", stats["cast_t4"], (55, 40))
        _add_stat("完美曲线（第 2–4 回合）：", stats["curve_out"], (25, 15))
        _add_stat("截至第 4 回合有去除：", stats["removal_t4"], (60, 45))

        ttk.Separator(sim_frame).pack(fill="x", pady=Theme.scaled_val(8))

        ttk.Label(
            sim_frame,
            text="风险因素",
            bootstyle="primary",
            font=Theme.scaled_font(10, "bold"),
        ).pack(anchor="w", pady=Theme.scaled_val((0, 5)))

        _add_stat("再调度率：", stats["mulligans"], (15, 25), reverse=True)
        _add_stat(
            "平均手牌数：", stats["avg_hand_size"], (6.8, 6.5), is_percent=False
        )
        _add_stat("第 3 回合未下第三张地：", stats["screw_t3"], (15, 25), reverse=True)
        _add_stat("第 4 回合未下第四张地：", stats["screw_t4"], (25, 35), reverse=True)
        _add_stat("卡色（第 3 回合）：", stats["color_screw_t3"], (6, 12), reverse=True)
        _add_stat("爆地（第 5 回合）：", stats["flood_t5"], (20, 30), reverse=True)

        ttk.Separator(sim_frame).pack(fill="x", pady=Theme.scaled_val(8))

        # --- ADVISOR SUMMARY LOGIC ---
        ttk.Label(
            sim_frame,
            text="顾问总结",
            bootstyle="info",
            font=Theme.scaled_font(10, "bold"),
        ).pack(anchor="w", pady=Theme.scaled_val((0, 5)))

        advice = []
        if stats["cast_t2"] < 50:
            advice.append("• 增加二费牌，加强前期场面。")

        from src import constants

        non_basics = [
            c
            for c in self.current_deck_list
            if "Land" in c.get("types", [])
            and "Basic" not in c.get("types", [])
            and c.get("name") not in constants.BASIC_LANDS
        ]
        colorless_lands = [c for c in non_basics if not c.get("colors")]

        if stats["color_screw_t3"] > 10.0:
            if colorless_lands:
                advice.append(
                    f"• 卡色风险偏高。建议将一张无色功能地（如 {colorless_lands[0].get('name', '')}）换成基本地。"
                )
            else:
                advice.append(
                    "• 卡色风险高。建议减少混色牌或增加调色手段。"
                )

        if stats["screw_t3"] > 22.0:
            advice.append(
                "• 经常卡地。建议多带一张地。"
            )
        if stats["flood_t5"] > 28.0:
            advice.append(
                "• 爆地风险高。建议减少一张地，或增加能利用多余法术力的牌。"
            )
        if stats["removal_t4"] < 45:
            advice.append("• 前期互动不足。优先选择低费去除。")

        deck = Deck.from_lists(
            self.current_deck_list, self.current_sb_list, self.current_build_context
        )
        deck_colors = active_deck_colors(deck.color_pips)
        if len(deck_colors) >= 3:
            advice.append(
                "⚠️ 法术力基础：使用三色或更多颜色会增加卡色风险。请确保至少有 3–4 个可靠的调色来源。"
            )

        if stats["cast_t2"] < 50 or stats["flood_t5"] > 25:
            swap = deck.suggest_curve_swap(deck_colors)
            if swap:
                cut, add = swap
                advice.append(f"• 建议换下【{display_name(cut)}】，换入【{display_name(add)}】，降低法术力曲线。")

        for tip in advice:
            lbl_tip = ttk.Label(sim_frame, text=tip, font=Theme.scaled_font(9))
            lbl_tip.is_dynamic_wrap = True
            lbl_tip.pack(anchor="w", pady=Theme.scaled_val(2))

            # Re-trigger a configure event on the parent container to format newly added labels instantly
            sim_frame.event_generate("<Configure>")

        sim_canvas = getattr(self, "sim_canvas", None)
        if sim_canvas and sim_canvas.winfo_exists():
            self.after(
                50,
                lambda: sim_canvas.configure(scrollregion=sim_canvas.bbox("all")),
            )

    def _clear_sample_hand(self):
        hand_container = getattr(self, "hand_container", None)
        if hand_container and hand_container.winfo_exists():
            for widget in hand_container.winfo_children():
                widget.destroy()

        if hasattr(self, "hand_images"):
            self.hand_images.clear()
        if hasattr(self, "hand_frames"):
            self.hand_frames = []

    def _draw_sample_hand(self):
        self._clear_sample_hand()

        hand_container = getattr(self, "hand_container", None)
        if not hand_container or not hand_container.winfo_exists():
            return

        if not self.current_deck_list:
            ttk.Label(
                hand_container,
                text="请先生成套牌。",
                font=Theme.scaled_font(11),
            ).pack(pady=Theme.scaled_val(20))
            return

        flat_deck = []
        for c in self.current_deck_list:
            flat_deck.extend([c] * int(c.get("count", 1)))

        if len(flat_deck) < 7:
            ttk.Label(
                hand_container,
                text="套牌不足 7 张。",
                font=Theme.scaled_font(11),
            ).pack(pady=Theme.scaled_val(20))
            return

        # Draw 7 random cards
        hand = random.sample(flat_deck, 7)

        # Sort the hand: Basic Lands (WUBRG) -> Non-Basic Lands -> Spells (by CMC)
        def hand_sort_key(c):
            types = c.get("types", [])
            name = c.get("name", "")
            cmc = int(c.get("cmc", 0))
            is_land = "Land" in types
            is_basic = "Basic" in types or name in constants.BASIC_LANDS

            if is_land:
                if is_basic:
                    color_order = 5
                    if "Plains" in name:
                        color_order = 0
                    elif "Island" in name:
                        color_order = 1
                    elif "Swamp" in name:
                        color_order = 2
                    elif "Mountain" in name:
                        color_order = 3
                    elif "Forest" in name:
                        color_order = 4
                    return (0, color_order, name)
                return (1, 0, name)
            return (2, cmc, name)

        hand.sort(key=hand_sort_key)

        scale = Theme.current_scale
        # Reduced size for scrollability and sleeker look
        img_w = Theme.scaled_val(180)
        img_h = Theme.scaled_val(252)
        offset_y = Theme.scaled_val(32)

        # Calculate exact height to allow scrolling perfectly
        stack_h = img_h + (6 * offset_y) + 20

        stack_container = ttk.Frame(hand_container, width=img_w, height=stack_h)
        stack_container.pack(expand=True, pady=Theme.scaled_val(15))
        stack_container.pack_propagate(False)

        def restore_z_order(event=None):
            if hasattr(self, "hand_frames"):
                for f in self.hand_frames:
                    if f.winfo_exists():
                        f.lift()

        for i, card in enumerate(hand):
            frame = ttk.Frame(
                stack_container, width=img_w, height=img_h, bootstyle="secondary"
            )
            frame.pack_propagate(False)
            frame.place(x=0, y=i * offset_y)

            self.hand_frames.append(frame)

            # Temporary text label while image downloads
            name_lbl = ttk.Label(
                frame,
                text=display_name(card.get("name", "未知"), card.get("set")),
                font=Theme.scaled_font(9),
                wraplength=img_w - Theme.scaled_val(10),
                justify="center",
                bootstyle="inverse-secondary",
            )
            name_lbl.pack(expand=True)

            # Bindings for the temporary label
            name_lbl.bind("<Enter>", lambda e, f=frame: f.lift())
            name_lbl.bind("<Leave>", restore_z_order)

            # Dispatch to background thread
            self.image_executor.submit(
                self._fetch_and_show_image, card, frame, img_w, img_h
            )

    def _fetch_and_show_image(self, card, container_frame, width, height):
        img_url = ""
        urls = card.get("image", [])
        if urls:
            img_url = urls[0]
        elif card.get("name") in constants.BASIC_LANDS:
            # Fallback to Scryfall API for generated Basic Lands
            img_url = f"https://api.scryfall.com/cards/named?exact={urllib.parse.quote(card.get('name'))}&format=image"

        if not img_url:
            return

        if img_url.startswith("/static"):
            img_url = f"https://www.17lands.com{img_url}"
        elif "scryfall" in img_url and "format=image" not in img_url:
            img_url = img_url.replace("/small/", "/large/").replace(
                "/normal/", "/large/"
            )

        cache_dir = os.path.join(constants.TEMP_FOLDER, "Images")
        os.makedirs(cache_dir, exist_ok=True)

        safe_name = hashlib.md5(img_url.encode("utf-8")).hexdigest() + ".jpg"
        cache_path = os.path.join(cache_dir, safe_name)

        try:
            # Load from cache or download
            if os.path.exists(cache_path):
                with open(cache_path, "rb") as f:
                    img_data = f.read()
            else:
                r = requests.get(
                    img_url, headers={"User-Agent": "MTGADraftTool/5.0"}, timeout=8
                )
                r.raise_for_status()
                img_data = r.content
                with open(cache_path, "wb") as f:
                    f.write(img_data)

            img = Image.open(io.BytesIO(img_data))
            img.thumbnail((width, height), Image.Resampling.LANCZOS)

            def apply_img():
                if container_frame.winfo_exists():
                    for w in container_frame.winfo_children():
                        w.destroy()

                    tk_img = ImageTk.PhotoImage(img)
                    self.hand_images.append(tk_img)
                    lbl = ttk.Label(container_frame, image=tk_img)
                    lbl.pack(fill="both", expand=True)

                    scale = constants.UI_SIZE_DICT.get(
                        self.configuration.settings.ui_size, 1.0
                    )
                    lbl.bind(
                        "<Button-1>",
                        lambda e, c=card: CardToolTip.create(
                            container_frame,
                            c,
                            self.configuration.features.images_enabled,
                            scale,
                        ),
                    )

                    def restore_z(event=None):
                        if hasattr(self, "hand_frames"):
                            for f in self.hand_frames:
                                if f.winfo_exists():
                                    f.lift()

                    lbl.bind("<Enter>", lambda e: container_frame.lift())
                    lbl.bind("<Leave>", restore_z)

                    lbl.configure(cursor="hand2")

            # Safely sync to main UI thread
            self.after(0, apply_img)

        except Exception:
            # Tell user image loading failed
            if container_frame.winfo_exists():
                try:

                    def apply_err():
                        if container_frame.winfo_exists():
                            for w in container_frame.winfo_children():
                                w.destroy()
                            import ttkbootstrap as ttk
                            from src.ui.styles import Theme

                            ttk.Label(
                                container_frame,
                                text="图片\n不可用",
                                bootstyle="danger",
                                justify="center",
                                font=Theme.scaled_font(9),
                            ).pack(expand=True)

                    self.after(0, apply_err)
                except RuntimeError:
                    pass

    def _on_theme_change(self, event=None):
        stats_canvas = getattr(self, "stats_canvas", None)
        if stats_canvas and stats_canvas.winfo_exists():
            stats_canvas.configure(bg=Theme.BG_PRIMARY)

        hand_canvas = getattr(self, "hand_canvas", None)
        if hand_canvas and hand_canvas.winfo_exists():
            hand_canvas.configure(bg=Theme.BG_PRIMARY)

    def _calculate_suggestions(self):
        raw_pool = self.draft.retrieve_taken_cards()

        playable_spells = [
            c for c in (raw_pool or []) if "Land" not in c.get("types", [])
        ]

        if not playable_spells or len(playable_spells) < 22:
            msg = (
                f"已选咒语不足（已有 {len(playable_spells)}，需要 22 张）。"
            )
            self._update_dropdown_options([msg])
            self.var_archetype.set(msg)
            if getattr(self, "app_context", None) and hasattr(
                self.app_context, "loading_overlay"
            ):
                self.app_context.loading_overlay.hide()
            return

        if self.is_building:
            return

        self.is_building = True
        self.var_archetype.set("正在初始化 AI 构筑工具…")
        self._update_dropdown_options([])
        self._clear_table()
        self.suggestions = {}

        metrics = (
            self.orchestrator.scanner.retrieve_set_metrics()
            if hasattr(self, "orchestrator")
            else self.draft.retrieve_set_metrics()
        )
        _, event_type = (
            self.orchestrator.scanner.retrieve_current_limited_event()
            if hasattr(self, "orchestrator")
            else self.draft.retrieve_current_limited_event()
        )
        dataset_name = self.configuration.card_data.latest_dataset

        # suggest_deck() and its progress callback run on the sim-executor
        # pool thread. tkinter is not thread-safe: calling Tk from there
        # (winfo_exists/after) corrupts the Tcl interpreter and crashes the
        # app at draft completion ("Tcl_AppendFormatToObj called with shared
        # object", macOS SIGTRAP/SIGBUS). Everything the worker produces -
        # progress, completion and errors - goes through this queue; the
        # main-thread drain below performs every Tk call, in order.
        progress_q = queue.Queue()
        self._drain_token = getattr(self, "_drain_token", 0) + 1
        drain_token = self._drain_token

        evaluated = 0

        def _progress_cb(msg):
            # Only the final list has been ranked, filtered and capped.
            nonlocal evaluated
            if "variant_label" in msg:
                evaluated += 1
                msg = {"status": f"已评估 {evaluated} 套方案"}
            progress_q.put(msg)

        def _drain_progress():
            if not self.winfo_exists() or self._drain_token != drain_token:
                return
            try:
                while True:
                    msg = progress_q.get_nowait()
                    try:
                        if "status" in msg:
                            self.var_archetype.set(msg["status"])
                            if getattr(self, "app_context", None) and hasattr(
                                self.app_context, "loading_overlay"
                            ):
                                self.app_context.loading_overlay.update_status(
                                    msg["status"]
                                )
                        elif "done" in msg:
                            self._finalize_build(msg["done"])
                        elif "error" in msg:
                            self._handle_builder_error(msg["error"])
                    except Exception:
                        # One bad update must not kill the drain: log it and
                        # keep applying the remaining messages.
                        import logging

                        logging.getLogger(__name__).exception(
                            "Error applying deck-suggestion update"
                        )
            except queue.Empty:
                pass
            if self._drain_token == drain_token and (
                self.is_building or not progress_q.empty()
            ):
                self.after(100, _drain_progress)

        def _worker():
            try:
                from src.card_logic import suggest_deck

                raw_results = suggest_deck(
                    raw_pool,
                    metrics,
                    self.configuration,
                    event_type,
                    _progress_cb,
                    dataset_name,
                )
                progress_q.put({"done": raw_results})
            except Exception as e:
                progress_q.put({"error": str(e)})

        self.after(100, _drain_progress)
        self.sim_executor.submit(_worker)

    def _finalize_build(self, sorted_decks):
        self.is_building = False
        if getattr(self, "app_context", None) and hasattr(
            self.app_context, "loading_overlay"
        ):
            self.app_context.loading_overlay.hide()

        if not sorted_decks:
            msg = "符合颜色的可用牌不足，无法构筑 40 张牌的套牌（需要 22 张）。"
            self.suggestions = {}
            self._update_dropdown_options([msg])
            self.var_archetype.set(msg)
            self._clear_table()
            return

        def local_label(label):
            for en, zh in (("Good Stuff (Soup)", "多色强牌"), ("Safe Core", "稳健核心"),
                           ("Splash ", "混色 "), ("Consistent", "稳定构筑"),
                           ("16 Lands", "16 地"), (" wins", " 胜"), ("Est:", "预计战绩"), ("Power:", "强度")):
                label = label.replace(en, zh)
            return label
        self.suggestions = {local_label(k): v for k,v in sorted_decks.items()}
        dropdown_labels = list(self.suggestions)
        self._update_dropdown_options(dropdown_labels)

        # Always snap to the mathematically strongest deck once analysis completes
        self._on_deck_selection_change(dropdown_labels[0])

    def _handle_builder_error(self, error_msg):
        self.is_building = False
        if getattr(self, "app_context", None) and hasattr(
            self.app_context, "loading_overlay"
        ):
            self.app_context.loading_overlay.hide()

        msg = "构筑错误"
        self.suggestions = {}
        self._update_dropdown_options([msg])
        self.var_archetype.set(msg)
        self._clear_table()
        import logging

        logging.getLogger(__name__).error(f"Suggest Deck Error: {error_msg}")

    def _update_dropdown_options(self, options: List[str]):
        menu = self.om_archetype["menu"]
        menu.delete(0, "end")
        for opt in options:
            menu.add_command(
                label=opt, command=lambda v=opt: self._on_deck_selection_change(v)
            )

    def _on_deck_selection_change(self, label: str):
        if label in self.suggestions:
            self.var_archetype.set(label)
            self._render_deck(label)

    def _update_tables(self):
        """Redraws the main deck and sideboard tables."""
        total_main_cards = sum(
            c.get(constants.DATA_FIELD_COUNT, 1) for c in self.current_deck_list
        )

        notebook = getattr(self, "notebook", None)
        deck_frame = getattr(self, "deck_frame", None)
        if notebook and deck_frame:
            try:
                notebook.tab(deck_frame, text=f" 主牌 ({total_main_cards}) ")
            except Exception:
                pass

        table = getattr(self, "table", None)
        if table:
            for item in table.get_children():
                table.delete(item)

        sb_table = getattr(self, "sb_table", None)
        if sb_table:
            for item in sb_table.get_children():
                sb_table.delete(item)

        from src.card_logic import row_color_tag

        def populate_tree(manager, source_list, is_sb):
            if not manager or not manager.tree:
                return
            tree = manager.tree

            if not getattr(tree, "_selection_bound", False):
                tree.bind(
                    "<ButtonRelease-1>", lambda e: self._on_selection(e, is_sb), add="+"
                )
                tree._selection_bound = True

            for idx, card in enumerate(source_list):
                name = card.get(constants.DATA_FIELD_NAME, "未知")
                count = card.get(constants.DATA_FIELD_COUNT, 1)
                cmc = card.get(constants.DATA_FIELD_CMC, 0)
                card_colors = "".join(card.get(constants.DATA_FIELD_COLORS, []))

                row_values = []
                for field in manager.active_fields:
                    if field == "name":
                        row_values.append(display_name(name, card.get("set")))
                    elif field == "count":
                        row_values.append(str(count))
                    elif field == "cmc":
                        row_values.append(str(cmc))
                    elif field == "types":
                        from src.card_logic import format_types_for_ui

                        row_values.append(
                            format_types_for_ui(
                                card.get(constants.DATA_FIELD_TYPES, [])
                            )
                        )
                    elif field == "colors":
                        row_values.append(card_colors)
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
                    else:
                        stats = card.get("deck_colors", {})
                        arch_stats = stats.get(self.current_archetype_key, {})
                        if not arch_stats.get("gihwr"):
                            arch_stats = stats.get("All Decks", {})

                        val = arch_stats.get(field, 0.0)
                        if val > 0:
                            row_values.append(f"{val:.1f}%")
                        else:
                            row_values.append("-")

                tag = "bw_odd" if idx % 2 == 0 else "bw_even"
                if self.configuration.settings.card_colors_enabled:
                    tag = row_color_tag(card.get(constants.DATA_FIELD_MANA_COST, ""))

                tree.insert(
                    "",
                    "end",
                    iid=str(idx),
                    text=name,
                    values=row_values,
                    tags=(tag,),
                )
            if hasattr(tree, "reapply_sort"):
                tree.reapply_sort()

        if table:
            populate_tree(self.table_manager, self.current_deck_list, False)
        if sb_table:
            populate_tree(self.sb_manager, self.current_sb_list, True)

    def _render_deck_stats(self):
        stats_frame = getattr(self, "stats_frame", None)
        if not stats_frame or not stats_frame.winfo_exists():
            return

        for widget in stats_frame.winfo_children():
            widget.destroy()

        if not self.current_deck_list:
            return

        stats = Deck.from_lists(
            self.current_deck_list, build_context=self.current_build_context
        ).stats()
        metrics, pips, tags = stats.metrics, stats.color_pips, stats.tags
        creatures = metrics.creature_count
        spells = metrics.noncreature_count
        lands = metrics.total_cards - metrics.total_non_land_cards
        by_cmc = metrics.distribution_all
        curve = {
            1: by_cmc[0] + by_cmc[1],
            **{cmc: by_cmc[cmc] for cmc in range(2, 6)},
            6: by_cmc[6] + by_cmc[7],
        }

        comp_frame = ttk.Frame(stats_frame)
        comp_frame.pack(fill="x", pady=Theme.scaled_val(5))
        ttk.Label(
            comp_frame,
            text="套牌构成",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w")
        ttk.Label(
            comp_frame,
            text=f"共 {metrics.total_cards} 张  |  生物 {creatures}  |  非生物咒语 {spells}  |  地 {lands}",
        ).pack(anchor="w", pady=Theme.scaled_val(2))

        ttk.Separator(stats_frame, orient="horizontal").pack(
            fill="x", pady=Theme.scaled_val(8)
        )

        color_frame = ttk.Frame(stats_frame)
        color_frame.pack(fill="x", pady=Theme.scaled_val(5))
        ttk.Label(
            color_frame,
            text="颜色需求（法术力符号）",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w")

        pip_str = []
        for symbol, name, color in [
            ("W", "白色", Theme.TEXT_MUTED),
            ("U", "蓝色", Theme.ACCENT),
            ("B", "黑色", "#8b8b93"),
            ("R", "红色", Theme.ERROR),
            ("G", "绿色", Theme.SUCCESS),
        ]:
            if pips[symbol] > 0:
                pip_str.append(f"{name} ({symbol}): {pips[symbol]}")
        ttk.Label(
            color_frame, text="  |  ".join(pip_str) if pip_str else "无色"
        ).pack(anchor="w", pady=Theme.scaled_val(2))

        ttk.Separator(stats_frame, orient="horizontal").pack(
            fill="x", pady=Theme.scaled_val(8)
        )

        tags_frame = ttk.Frame(stats_frame)
        tags_frame.pack(fill="x", pady=Theme.scaled_val(5))
        ttk.Label(
            tags_frame,
            text="作用与协同",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w")

        if tags:
            tag_str = []
            for tag_key, count in sorted(
                tags.items(), key=lambda item: item[1], reverse=True
            ):
                ui_name = constants.TAG_VISUALS.get(tag_key, tag_key.capitalize())
                tag_str.append(f"{ui_name}: {count}")

            for i in range(0, len(tag_str), 4):
                ttk.Label(tags_frame, text="    ".join(tag_str[i : i + 4])).pack(
                    anchor="w", pady=Theme.scaled_val(2)
                )
        else:
            ttk.Label(tags_frame, text="此系列没有 Scryfall 标签。").pack(
                anchor="w", pady=Theme.scaled_val(2)
            )

        ttk.Separator(stats_frame, orient="horizontal").pack(
            fill="x", pady=Theme.scaled_val(8)
        )

        curve_frame = ttk.Frame(stats_frame)
        curve_frame.pack(fill="x", pady=Theme.scaled_val(5))
        ttk.Label(
            curve_frame,
            text=f"法术力曲线（平均法术力值 {metrics.cmc_average:.2f}）",
            font=Theme.scaled_font(10, "bold"),
            bootstyle="primary",
        ).pack(anchor="w")

        for i in range(1, 7):
            label = f"{i} 费： " if i < 6 else "6 费及以上："
            count = curve[i]
            bar = "█" * count
            ttk.Label(
                curve_frame,
                text=f"{label:<8} {bar} ({count})",
                font=Theme.scaled_font(10, family=constants.FONT_MONO_SPACE),
            ).pack(anchor="w", pady=Theme.scaled_val(1))

    def _render_deck(self, label: str):
        self._clear_table()
        data = self.suggestions.get(label)
        if not data:
            return

        deck_colors = data.get("colors", [])
        self.current_archetype_key = (
            normalize_color_string("".join(deck_colors)) if deck_colors else "All Decks"
        )
        if not self.current_archetype_key:
            self.current_archetype_key = "All Decks"

        self.current_build_context = data.get("build_context")
        self.current_deck_list, self.current_sb_list = _sorted_sides(data)

        breakdown = data.get("breakdown", "")
        for en, zh in (("Splash", "混色"), ("Three Colors", "三色"), ("Four+ Colors", "四色及以上"),
                       ("Greedy Mana Strain", "法术力压力过大"), ("Incomplete Deck", "套牌未完成")):
            breakdown = breakdown.replace(en, zh)
        if hasattr(self, "lbl_deck_notes") and self.lbl_deck_notes.winfo_exists():
            self.lbl_deck_notes.config(text=breakdown)

        self._render_deck_stats()
        self._update_tables()

        stats = data.get("stats")
        if stats:
            self._show_sim_results(stats)
        else:
            self._show_sim_error("缺少模拟数据。")

        notebook = getattr(self, "notebook", None)
        if notebook and notebook.winfo_exists():
            current_tab = notebook.tab(notebook.select(), "text")
            if "模拟与起手示例" in current_tab:
                self.after(100, self._draw_sample_hand)

    def _copy_to_clipboard(self):
        selection = self.var_archetype.get()
        if selection in self.suggestions:
            deck_data = self.suggestions[selection]
            export_text = copy_deck(*_sorted_sides(deck_data))
            self.clipboard_clear()
            self.clipboard_append(export_text)

            self.btn_copy.config(text="已复制！✔", bootstyle="success")
            self.after(
                2000,
                lambda: self.btn_copy.config(text="复制套牌", bootstyle="primary"),
            )

    def _on_selection(self, event, is_sb=False):
        tree = getattr(self, "sb_table" if is_sb else "table", None)
        if not tree:
            return

        if hasattr(event, "x") and hasattr(event, "y"):
            region = tree.identify_region(event.x, event.y)
            if region not in ("tree", "cell"):
                return

        selection = tree.selection()
        if not selection:
            return

        item = tree.item(selection[0])
        card_name = item.get("text")

        source_list = self.current_sb_list if is_sb else self.current_deck_list

        if not card_name:
            idx = int(selection[0])
            if idx < len(source_list):
                card = source_list[idx]
            else:
                card = None
        else:
            card = next((c for c in source_list if c.get("name") == card_name), None)

        if card:
            CardToolTip.create(
                tree,
                card,
                self.configuration.features.images_enabled,
                constants.UI_SIZE_DICT.get(self.configuration.settings.ui_size, 1.0),
            )
