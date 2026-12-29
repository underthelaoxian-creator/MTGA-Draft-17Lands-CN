"""
src/ui/windows/settings.py
Professional Configuration UI for the MTGA Draft Tool.
Streamlined for Tactical Intelligence and Layered Styling.
"""

import os
import tkinter
from tkinter import ttk, messagebox, filedialog
from typing import Callable, Dict, List, Tuple

from src import constants
from src.configuration import Configuration, reset_configuration, write_configuration
from src.ui.styles import Theme
from src.ui.components import identify_safe_coordinates


class SettingsWindow(tkinter.Toplevel):
    def __init__(
        self, parent, configuration: Configuration, on_update_callback: Callable
    ):
        super().__init__(parent)
        self.configuration = configuration
        self.on_update_callback = on_update_callback

        self.title("偏好设置")
        self.resizable(False, False)
        self.transient(parent)  # Keeps window on top of main app

        self.vars: Dict[str, tkinter.Variable] = {}
        self.trace_ids: List[Tuple[tkinter.Variable, str]] = []

        self._build_ui()
        self._load_settings()

        # Center and Focus
        self.update_idletasks()
        x, y = identify_safe_coordinates(
            parent, self.winfo_width(), self.winfo_height(), 50, 50
        )
        self.geometry(f"+{x}+{y}")
        if self.configuration.settings.always_on_top:
            self.attributes("-topmost", True)
        self.grab_set()  # Modal interaction

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        container = ttk.Frame(self, padding=Theme.scaled_val(20))
        container.pack(fill="both", expand=True)

        # --- SECTION: DATA FORMAT ---
        ttk.Label(
            container, text="数据评估", font=Theme.scaled_font(9, "bold")
        ).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=Theme.scaled_val((0, 10))
        )

        ttk.Label(container, text="胜率格式：").grid(
            row=1, column=0, sticky="e", padx=Theme.scaled_val(5)
        )
        self.vars["result_format"] = tkinter.StringVar()
        fmt_om = ttk.OptionMenu(
            container,
            self.vars["result_format"],
            "",
            *constants.RESULT_FORMAT_LIST,
            style="TMenubutton",
        )
        fmt_om.grid(row=1, column=1, sticky="ew", pady=Theme.scaled_val(2))

        ttk.Label(container, text="套牌筛选格式：").grid(
            row=2, column=0, sticky="e", padx=Theme.scaled_val(5)
        )
        self.vars["filter_format"] = tkinter.StringVar()
        filter_om = ttk.OptionMenu(
            container,
            self.vars["filter_format"],
            "",
            *constants.DECK_FILTER_FORMAT_LIST,
            style="TMenubutton",
        )
        filter_om.grid(row=2, column=1, sticky="ew", pady=Theme.scaled_val(2))

        ttk.Label(container, text="界面缩放：").grid(
            row=3, column=0, sticky="e", padx=Theme.scaled_val(5)
        )
        self.vars["ui_size"] = tkinter.StringVar()

        # Sort options nicely (80%, 90%, 100%, etc.)
        size_options = sorted(
            constants.UI_SIZE_DICT.keys(), key=lambda x: int(x.replace("%", ""))
        )
        size_om = ttk.OptionMenu(
            container,
            self.vars["ui_size"],
            "",
            *size_options,
            style="TMenubutton",
        )
        size_om.grid(row=3, column=1, sticky="ew", pady=Theme.scaled_val(2))

        # --- SECTION: ADVISOR & HUD ---
        r = 4
        ttk.Label(
            container, text="智能辅助与悬浮窗", font=Theme.scaled_font(9, "bold")
        ).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=Theme.scaled_val((20, 10))
        )

        features = [
            ("窗口置顶", "always_on_top"),
            ("自动同步云端数据集", "auto_sync_datasets"),
            ("按法术力费用高亮整行", "card_colors_enabled"),
            ("检查数据集更新", "update_notifications_enabled"),
            ("缺少数据集时提醒", "missing_notifications_enabled"),
            ("生成轮抽日志", "draft_log_enabled"),
            ("启动时显示启动画面", "show_splash_screen"),
            ("显示选牌顾问", "advisor_enabled"),
            ("显示中文牌名（详情保留英文）", "chinese_card_names"),
        ]

        for i, (label, key) in enumerate(features):
            var = tkinter.IntVar()
            self.vars[key] = var
            ttk.Checkbutton(container, text=label, variable=var).grid(
                row=r + 1 + i,
                column=0,
                columnspan=2,
                sticky="w",
                padx=Theme.scaled_val(10),
                pady=Theme.scaled_val(2),
            )

        r += len(features) + 1

        # --- SECTION: SYSTEM PATHS ---
        ttk.Label(
            container, text="系统路径", font=Theme.scaled_font(9, "bold")
        ).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=Theme.scaled_val((20, 10))
        )
        r += 1

        ttk.Label(container, text="Player.log 路径：").grid(
            row=r, column=0, sticky="e", padx=Theme.scaled_val(5)
        )
        self.vars["arena_log_location"] = tkinter.StringVar()
        ttk.Entry(
            container, textvariable=self.vars["arena_log_location"], width=40
        ).grid(row=r, column=1, sticky="w", pady=Theme.scaled_val(2))
        r += 1

        ttk.Label(container, text="MTGA_Data 路径：").grid(
            row=r, column=0, sticky="e", padx=Theme.scaled_val(5)
        )
        self.vars["database_location"] = tkinter.StringVar()
        ttk.Entry(
            container, textvariable=self.vars["database_location"], width=40
        ).grid(row=r, column=1, sticky="w", pady=Theme.scaled_val(2))
        r += 1

        # --- FOOTER ---
        footer = ttk.Frame(container)
        footer.grid(
            row=50, column=0, columnspan=2, pady=Theme.scaled_val((25, 0)), sticky="ew"
        )

        ttk.Button(footer, text="恢复默认设置", command=self._reset_defaults).pack(
            side="left"
        )
        ttk.Button(footer, text="完成", command=self._on_close).pack(side="right")

    def _load_settings(self):
        """Populates UI from the configuration object."""
        s = self.configuration.settings
        self._toggle_traces(False)

        # Standard settings
        self.original_ui_size = s.ui_size
        self.vars["result_format"].set(s.result_format)
        self.vars["filter_format"].set(s.filter_format)
        self.vars["ui_size"].set(self.original_ui_size)

        # Paths
        self.vars["arena_log_location"].set(s.arena_log_location)
        self.vars["database_location"].set(s.database_location)

        # Checkbox logic
        checkbox_keys = [
            "always_on_top",
            "auto_sync_datasets",
            "card_colors_enabled",
            "update_notifications_enabled",
            "missing_notifications_enabled",
            "draft_log_enabled",
            "show_splash_screen",
            "advisor_enabled",
            "chinese_card_names",
        ]

        for key in checkbox_keys:
            val = getattr(s, key)
            self.vars[key].set(int(val))

        self._toggle_traces(True)

    def _toggle_traces(self, enable: bool):
        """Standard trace management to prevent save-loops during loading."""
        if enable:
            for k, v in self.vars.items():
                tid = v.trace_add(
                    "write", lambda *a, key=k: self._on_setting_changed(key)
                )
                self.trace_ids.append((v, tid))
        else:
            for var, tid in self.trace_ids:
                try:
                    var.trace_remove("write", tid)
                except:
                    pass
            self.trace_ids.clear()

    def _on_setting_changed(self, key: str):
        """Persists single change and notifies the main application."""
        val = self.vars[key].get()

        # Handle type conversion
        if isinstance(val, int) and key != "result_format":
            bool_val = bool(val)
            setattr(self.configuration.settings, key, bool_val)
            val = bool_val
        else:
            setattr(self.configuration.settings, key, val)

        # A manually entered log path is pinned: auto-discovery will neither
        # outrank nor overwrite it. Clearing the field unpins it.
        if key == "arena_log_location":
            self.configuration.settings.arena_log_pinned = bool(str(val).strip())

        write_configuration(self.configuration)

        # Keep the settings window on top of the main window if toggled
        if key == "always_on_top":
            self.attributes("-topmost", val)

        # Immediate visual update if something was toggled
        if self.on_update_callback:
            try:
                self.on_update_callback(key)
            except TypeError:
                self.on_update_callback()

    def _reset_defaults(self):
        """Restores pro-level baseline configuration."""
        if messagebox.askyesno("确认重置", "将所有设置恢复为默认值吗？"):
            reset_configuration()
            from src.configuration import read_configuration

            new_conf, _ = read_configuration()
            self.configuration.settings = new_conf.settings
            self._load_settings()
            if self.on_update_callback:
                try:
                    self.on_update_callback(None)
                except TypeError:
                    self.on_update_callback()

    def _on_close(self):
        self._toggle_traces(False)
        self.destroy()
