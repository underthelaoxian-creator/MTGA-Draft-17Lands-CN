"""
src/ui/menu_bar.py
Handles the generation of the native OS Menu bar (File, Tools, Theme)
and encapsulates the associated file dialogs and export logic.
"""

import tkinter
import threading
from concurrent.futures import Future
from src.card_names import update_catalog, SET
import os
import webbrowser
from tkinter import filedialog, messagebox
from src import constants, cn_update
from src.ui.styles import Theme
from src.configuration import write_configuration
from src.ui.windows.practice_dialog import PracticeDialog


class AppMenuBar:
    def __init__(self, root, app_context):
        self.root = root
        self.app_context = app_context
        self.config = app_context.configuration
        self._setup_menu()

    def notify_app_update(self, version):
        """Offer the official release page once per version, on the UI thread."""
        if getattr(self, "_notified_version", None) == version:
            return
        self._notified_version = version
        if messagebox.askyesno(
            "上游英文版更新",
            f"原作者已发布英文版 {version}。覆盖当前程序后，中文界面、中文卡名和增强悬浮窗将失效。保留中文增强版请选“否”，数据集仍可独立更新。仍要打开英文版发布页吗？",
            parent=self.root, default="no",
        ):
            webbrowser.open("https://github.com/unrealities/MTGA_Draft_17Lands/releases/latest")

    def _setup_menu(self):
        m = tkinter.Menu(self.root)
        self.root.config(menu=m)

        # --- FILE MENU ---
        file_m = tkinter.Menu(m, tearoff=0)
        m.add_cascade(label="文件", menu=file_m)
        file_m.add_command(
            label="偏好设置…", command=self.app_context._open_settings
        )
        file_m.add_separator()
        file_m.add_command(label="读取轮抽日志…", command=self._read_draft_log)
        file_m.add_command(label="读取 Player.log…", command=self._read_player_log)
        file_m.add_command(
            label="定位 MTGA 数据文件夹…", command=self._locate_mtga_data
        )
        file_m.add_separator()
        file_m.add_command(label="导出轮抽记录（CSV）", command=self._export_csv)
        file_m.add_command(label="导出轮抽记录（JSON）", command=self._export_json)
        file_m.add_separator()
        file_m.add_command(label="退出", command=self.app_context._on_close)

        # --- TOOLS MENU ---
        tools_m = tkinter.Menu(m, tearoff=0)
        tools_m.add_command(label=f"检查原版与汉化版更新（CN-{cn_update.BUILD}）", command=lambda:cn_update.check(self,manual=True))
        m.add_cascade(label="工具", menu=tools_m)
        tools_m.add_command(
            label="练习：生成随机现开牌池",
            command=lambda: PracticeDialog(
                self.root, self.app_context, is_import=False
            ),
        )
        tools_m.add_command(
            label="练习：从剪贴板导入现开牌池",
            command=lambda: PracticeDialog(self.root, self.app_context, is_import=True),
        )

        tools_m.add_separator()
        tools_m.add_command(label="更新当前系列中文牌名（MTGCH）",
                            command=self._update_names)
        tools_m.add_command(label="中文牌名来源", command=lambda: messagebox.showinfo(
            "中文牌名来源", "大学院废墟 · https://mtgch.com/\n优先使用本系列简体印刷名，"
            "没有印刷名时使用 MTGCH 规范中文名。\n牌名索引提取自 MTGCH API，已规范化标点。"
            "\n中文译名数据按 CC BY-SA 4.0 共享。\nhttps://creativecommons.org/licenses/by-sa/4.0/",
            parent=self.root))

        # --- THEME MENU ---
        theme_m = tkinter.Menu(m, tearoff=0)
        m.add_cascade(label="主题", menu=theme_m)
        theme_m.add_command(
            label="系统（原生）",
            command=lambda: self._update_theme(new_palette="System"),
        )
        theme_m.add_separator()

        for name in Theme.THEME_MAPPING.keys():
            if name == "System":
                continue
            theme_m.add_command(
                label=f"法术力配色： {name}",
                command=lambda n=name: self._update_theme(new_palette=n),
            )

        custom_m = tkinter.Menu(theme_m, tearoff=0)
        theme_m.add_cascade(label="自定义主题（.tcl）", menu=custom_m)
        custom_m.add_command(
            label="浏览 .tcl 文件…", command=self._browse_custom_tcl
        )

        for name, path in Theme.discover_custom_themes().items():
            custom_m.add_command(
                label=name, command=lambda p=path: self._update_theme(new_custom=p)
            )

    def _update_names(self):
        if getattr(self, "_names_busy", False):
            return
        from collections import Counter
        ratings = self.app_context.orchestrator.scanner.set_data.get_card_ratings() or {}
        codes = Counter(str(v.get("set") or "").upper() for v in ratings.values())
        code = codes.most_common(1)[0][0] if codes else ""
        if not SET.fullmatch(code):
            messagebox.showinfo("中文牌名", "请先加载有系列代码的数据集。", parent=self.root)
            return
        self._names_busy = True
        result = Future()
        status = self.app_context.vars["status_text"]
        status.set(f"正在从 MTGCH 更新 {code} 中文牌名…")

        def worker():
            try:
                result.set_result(update_catalog(code))
            except Exception as exc:
                result.set_exception(exc)

        def finish():
            if not result.done():
                self.root.after(150, finish)
                return
            self._names_busy = False
            if result.exception():
                status.set("更新失败，已保留原有牌名")
                messagebox.showwarning("中文牌名", "无法更新 MTGCH 牌名，请稍后重试。", parent=self.root)
                return
            count = result.result()
            if count:
                self.app_context._refresh_ui_data()
                self.app_context.panel_custom._update_tables()
                self.app_context.panel_suggest._update_tables()
                message = f"{code} 已同步 {count} 个牌面名称。"
            else:
                message = f"MTGCH 暂无 {code} 的中文牌名，已保留原有牌名。"
            if status.get().startswith("正在从 MTGCH"):
                status.set("就绪")
            messagebox.showinfo("中文牌名", message, parent=self.root)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(150, finish)

    def _update_theme(self, new_engine=None, new_palette=None, new_custom=None):
        s = self.config.settings
        if new_engine:
            s.theme_base = new_engine
        if new_palette:
            s.theme = new_palette
        if new_custom:
            s.theme_custom_path = new_custom
        else:
            s.theme_custom_path = ""

        write_configuration(self.config)
        current_scale = constants.UI_SIZE_DICT.get(s.ui_size, 1.0)
        Theme.apply(
            self.root,
            palette=s.theme,
            engine=getattr(s, "theme_base", "clam"),
            custom_path=s.theme_custom_path,
            scale=current_scale,
        )

    def _browse_custom_tcl(self):
        f = filedialog.askopenfilename(
            filetypes=(("Tcl 文件", "*.tcl"), ("所有文件", "*.*"))
        )
        if f:
            self._update_theme(new_custom=f)

    def _read_draft_log(self):
        f = filedialog.askopenfilename(filetypes=(("日志文件", "*.log"), ("所有文件", "*.*")))
        if f:
            if hasattr(self.app_context, "loading_overlay"):
                self.app_context.loading_overlay.show("正在加载轮抽日志")
                self.app_context.loading_overlay.update_status("文件正在排队…")
            self.app_context.orchestrator.set_file_and_scan(f)

    def _read_player_log(self):
        f = filedialog.askopenfilename(filetypes=(("日志文件", "*.log"), ("所有文件", "*.*")))
        if f:
            if hasattr(self.app_context, "loading_overlay"):
                self.app_context.loading_overlay.show("正在加载 Player.log")
                self.app_context.loading_overlay.update_status("文件正在排队…")
            self.app_context.orchestrator.set_file_and_scan(f)

    def _locate_mtga_data(self):
        folder = filedialog.askdirectory(title="选择 MTGA_Data 文件夹")
        if folder:
            if not folder.endswith("MTGA_Data"):
                if os.path.exists(os.path.join(folder, "MTGA_Data")):
                    folder = os.path.join(folder, "MTGA_Data")

            if os.path.exists(os.path.join(folder, "Downloads", "Raw")):
                self.config.settings.database_location = folder
                write_configuration(self.config)

                if (
                    hasattr(self.app_context, "orchestrator")
                    and self.app_context.orchestrator.scanner
                    and self.app_context.orchestrator.scanner.set_data
                ):
                    self.app_context.orchestrator.scanner.set_data.db_path = folder
                    self.app_context.orchestrator.scanner.set_data.unknown_id_cache.clear()
                    self.app_context.orchestrator.request_math_update()
                    self.app_context._refresh_ui_data()

                messagebox.showinfo(
                    "成功",
                    f"MTGA 数据文件夹已设为：\n{folder}\n\n现在可以下载数据集了！",
                )
            else:
                messagebox.showerror(
                    "错误",
                    "所选文件夹中未找到“Downloads/Raw”。\n\n请选择有效的 MTGA_Data 文件夹。",
                )

    def _export_csv(self):
        h = self.app_context.orchestrator.scanner.retrieve_draft_history()
        if not h:
            return
        from src.card_logic import export_draft_to_csv

        data = export_draft_to_csv(
            h,
            self.app_context.orchestrator.scanner.set_data,
            self.app_context.orchestrator.scanner.picked_cards,
        )
        f = filedialog.asksaveasfile(mode="w", defaultextension=".csv")
        if f:
            with f:
                f.write(data)
            messagebox.showinfo("成功", "导出完成。")

    def _export_json(self):
        h = self.app_context.orchestrator.scanner.retrieve_draft_history()
        if not h:
            return
        from src.card_logic import export_draft_to_json

        data = export_draft_to_json(
            h,
            self.app_context.orchestrator.scanner.set_data,
            self.app_context.orchestrator.scanner.picked_cards,
        )
        f = filedialog.asksaveasfile(mode="w", defaultextension=".json")
        if f:
            with f:
                f.write(data)
            messagebox.showinfo("成功", "导出完成。")
