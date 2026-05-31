"""
休息提醒助手 - Windows 桌面提醒应用
轻量级，支持系统托盘、弹窗、声音提醒
"""

import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, font as tkfont
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict, field
from typing import Optional
import winsound

import pystray
from PIL import Image, ImageDraw
from win10toast_click import ToastNotifier


# ─── 数据目录 ────────────────────────────────────────────────────────────────────

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")


@dataclass
class Reminder:
    """单条提醒"""
    enabled: bool = True
    name: str = ""
    interval_minutes: int = 30
    use_sound: bool = True
    use_toast: bool = True
    use_popup: bool = True


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(data: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ─── 提醒引擎 ─────────────────────────────────────────────────────────────────────

class ReminderEngine:
    """后台计时引擎，线程安全"""

    def __init__(self, callback):
        self._callback = callback
        self._timers: dict[int, threading.Timer] = {}
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self, reminders: list[Reminder]):
        if self._running:
            return
        self._running = True
        for idx, r in enumerate(reminders):
            if r.enabled and r.interval_minutes > 0:
                self._schedule(idx, r)

    def stop(self):
        self._running = False
        for t in self._timers.values():
            t.cancel()
        self._timers.clear()

    def _schedule(self, idx: int, r: Reminder):
        if not self._running:
            return

        def _fire():
            if self._running:
                self._callback(idx, r)
                self._schedule(idx, r)

        t = threading.Timer(r.interval_minutes * 60, _fire)
        t.daemon = True
        t.start()
        self._timers[idx] = t


# ─── 编辑对话框 ────────────────────────────────────────────────────────────────────

class ReminderDialog(tk.Toplevel):
    """添加 / 编辑 提醒"""

    def __init__(self, parent, reminder: Optional[Reminder] = None):
        super().__init__(parent)
        self.result: Optional[Reminder] = None
        self.title("编辑提醒" if reminder else "新建提醒")
        self.resizable(False, False)
        self.grab_set()

        r = reminder or Reminder()

        # ── 表单 ──
        pad = {"padx": 12, "pady": 6}
        row = 0

        tk.Label(self, text="提醒名称：").grid(row=row, column=0, sticky="e", **pad)
        self.name_var = tk.StringVar(value=r.name)
        tk.Entry(self, textvariable=self.name_var, width=30).grid(row=row, column=1, **pad)
        row += 1

        tk.Label(self, text="间隔（分钟）：").grid(row=row, column=0, sticky="e", **pad)
        self.interval_var = tk.StringVar(value=str(r.interval_minutes))
        tk.Entry(self, textvariable=self.interval_var, width=10).grid(row=row, column=1, sticky="w", **pad)
        row += 1

        self.sound_var = tk.BooleanVar(value=r.use_sound)
        tk.Checkbutton(self, text="声音提醒", variable=self.sound_var).grid(
            row=row, column=0, columnspan=2, sticky="w", **pad
        )
        row += 1

        self.toast_var = tk.BooleanVar(value=r.use_toast)
        tk.Checkbutton(self, text="系统通知", variable=self.toast_var).grid(
            row=row, column=0, columnspan=2, sticky="w", **pad
        )
        row += 1

        self.popup_var = tk.BooleanVar(value=r.use_popup)
        tk.Checkbutton(self, text="弹窗提醒", variable=self.popup_var).grid(
            row=row, column=0, columnspan=2, sticky="w", **pad
        )
        row += 1

        # ── 按钮 ──
        btn_frame = tk.Frame(self)
        btn_frame.grid(row=row, column=0, columnspan=2, pady=12)
        tk.Button(btn_frame, text="保存", width=10, command=self._save).pack(side="left", padx=8)
        tk.Button(btn_frame, text="取消", width=10, command=self.destroy).pack(side="left", padx=8)

    def _save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showwarning("提示", "请输入提醒名称", parent=self)
            return
        try:
            interval = int(self.interval_var.get())
            if interval <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("提示", "间隔必须是正整数（分钟）", parent=self)
            return

        self.result = Reminder(
            name=name,
            interval_minutes=interval,
            use_sound=self.sound_var.get(),
            use_toast=self.toast_var.get(),
            use_popup=self.popup_var.get(),
        )
        self.destroy()


# ─── 提醒弹窗 ────────────────────────────────────────────────────────────────────

class ReminderPopup(tk.Toplevel):
    """提醒触发时的弹窗"""

    def __init__(self, parent, reminder: Reminder, on_snooze):
        super().__init__(parent)
        self._on_snooze = on_snooze
        self.title("  休息提醒")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._dismiss)

        # 居中
        w, h = 340, 180
        sx = self.winfo_screenwidth() // 2 - w // 2
        sy = self.winfo_screenheight() // 2 - h // 2
        self.geometry(f"{w}x{h}+{sx}+{sy}")

        tk.Label(self, text=reminder.name, font=("Microsoft YaHei", 16, "bold")).pack(pady=(20, 8))
        tk.Label(self, text=f"已到 {reminder.name} 的时间了！", font=("Microsoft YaHei", 10)).pack()

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=18)
        tk.Button(btn_frame, text="知道了", width=10, command=self._dismiss).pack(side="left", padx=8)
        tk.Button(btn_frame, text="稍后提醒 (5分钟)", width=16, command=self._snooze).pack(side="left", padx=8)

        # 30秒后自动关闭
        self.after(30_000, self._dismiss)

    def _dismiss(self):
        if self.winfo_exists():
            self.destroy()

    def _snooze(self):
        self._on_snooze()
        self._dismiss()


# ─── 主应用 ──────────────────────────────────────────────────────────────────────

class ReminderApp:
    """主窗口 + 系统托盘"""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("休息提醒助手")
        self.root.geometry("520x440")
        self.root.minsize(460, 380)
        self.root.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

        # 状态
        self._reminders: list[Reminder] = []
        self._tray_icon: Optional[pystray.Icon] = None
        self._toaster = ToastNotifier()
        self._snooze_timer: Optional[threading.Timer] = None
        self._engine = ReminderEngine(self._on_reminder)

        self._load()
        self._build_ui()
        self._refresh_list()
        self._update_status()

    # ── 持久化 ──

    def _load(self):
        cfg = load_config()
        self._reminders = [Reminder(**r) for r in cfg.get("reminders", [])]
        # 默认示例
        if not self._reminders:
            self._reminders = [
                Reminder(name="喝水", interval_minutes=30),
                Reminder(name="站起来活动", interval_minutes=60),
                Reminder(name="远眺护眼", interval_minutes=45),
            ]

    def _save(self):
        save_config({"reminders": [asdict(r) for r in self._reminders]})

    # ── UI ──

    def _build_ui(self):
        self._build_menu()

        # ── 工具栏 ──
        toolbar = tk.Frame(self.root)
        toolbar.pack(fill="x", padx=10, pady=(8, 2))

        btn_data = [
            ("新建", self._add),
            ("编辑", self._edit),
            ("删除", self._delete),
            ("上移", self._move_up),
            ("下移", self._move_down),
            ("启用/禁用", self._toggle_enabled),
        ]
        for text, cmd in btn_data:
            tk.Button(toolbar, text=text, width=8, command=cmd).pack(side="left", padx=3)

        # ── 列表 ──
        list_frame = tk.Frame(self.root)
        list_frame.pack(fill="both", expand=True, padx=10, pady=6)

        cols = ("status", "name", "interval", "methods")
        self.tree = ttk.Treeview(list_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("status", text="")
        self.tree.heading("name", text="名称")
        self.tree.heading("interval", text="间隔")
        self.tree.heading("methods", text="提醒方式")
        self.tree.column("status", width=30, minwidth=30, stretch=False, anchor="center")
        self.tree.column("name", width=120, minwidth=80)
        self.tree.column("interval", width=80, minwidth=60, stretch=False, anchor="center")
        self.tree.column("methods", width=200, minwidth=120)

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda _: self._edit())

        # ── 控制栏 ──
        ctrl = tk.LabelFrame(self.root, text="引擎控制", padx=10, pady=8)
        ctrl.pack(fill="x", padx=10, pady=6)

        self._start_btn = tk.Button(ctrl, text="  启动  ", bg="#4CAF50", fg="white",
                                    font=("Microsoft YaHei", 10, "bold"), command=self._toggle_engine)
        self._start_btn.pack(side="left", padx=(0, 12))

        self._status_var = tk.StringVar(value="引擎已停止")
        tk.Label(ctrl, textvariable=self._status_var, font=("Microsoft YaHei", 9)).pack(side="left")

        # ── 状态栏 ──
        self._statusbar_var = tk.StringVar()
        tk.Label(self.root, textvariable=self._statusbar_var, relief="sunken", anchor="w",
                 font=("Microsoft YaHei", 8)).pack(fill="x", side="bottom")

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="退出", command=self._quit)
        menubar.add_cascade(label="文件", menu=file_menu)
        self.root.config(menu=menubar)

    # ── 列表操作 ──

    def _refresh_list(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for i, r in enumerate(self._reminders):
            status = "\u2705" if r.enabled else "\u274c"
            methods = []
            if r.use_sound:
                methods.append("声音")
            if r.use_toast:
                methods.append("通知")
            if r.use_popup:
                methods.append("弹窗")
            self.tree.insert("", "end", iid=str(i), values=(
                status, r.name, f"{r.interval_minutes} 分钟", " + ".join(methods)
            ))

    def _selected_index(self) -> Optional[int]:
        sel = self.tree.selection()
        if sel:
            return int(sel[0])
        return None

    def _add(self):
        if self._engine.running:
            messagebox.showinfo("提示", "请先停止引擎再修改提醒列表")
            return
        dlg = ReminderDialog(self.root)
        self.root.wait_window(dlg)
        if dlg.result:
            self._reminders.append(dlg.result)
            self._save()
            self._refresh_list()

    def _edit(self):
        if self._engine.running:
            messagebox.showinfo("提示", "请先停止引擎再修改提醒列表")
            return
        idx = self._selected_index()
        if idx is None:
            return
        dlg = ReminderDialog(self.root, self._reminders[idx])
        self.root.wait_window(dlg)
        if dlg.result:
            self._reminders[idx] = dlg.result
            self._save()
            self._refresh_list()

    def _delete(self):
        if self._engine.running:
            messagebox.showinfo("提示", "请先停止引擎再修改提醒列表")
            return
        idx = self._selected_index()
        if idx is None:
            return
        if messagebox.askyesno("确认", f"删除提醒「{self._reminders[idx].name}」？"):
            del self._reminders[idx]
            self._save()
            self._refresh_list()

    def _move_up(self):
        if self._engine.running:
            return
        idx = self._selected_index()
        if idx is not None and idx > 0:
            self._reminders[idx - 1], self._reminders[idx] = self._reminders[idx], self._reminders[idx - 1]
            self._save()
            self._refresh_list()
            self.tree.selection_set(str(idx - 1))

    def _move_down(self):
        if self._engine.running:
            return
        idx = self._selected_index()
        if idx is not None and idx < len(self._reminders) - 1:
            self._reminders[idx + 1], self._reminders[idx] = self._reminders[idx], self._reminders[idx + 1]
            self._save()
            self._refresh_list()
            self.tree.selection_set(str(idx + 1))

    def _toggle_enabled(self):
        if self._engine.running:
            messagebox.showinfo("提示", "请先停止引擎再修改")
            return
        idx = self._selected_index()
        if idx is None:
            return
        self._reminders[idx].enabled = not self._reminders[idx].enabled
        self._save()
        self._refresh_list()

    # ── 引擎控制 ──

    def _toggle_engine(self):
        if self._engine.running:
            self._engine.stop()
            self._start_btn.config(text="  启动  ", bg="#4CAF50")
            self._status_var.set("引擎已停止")
        else:
            if not any(r.enabled for r in self._reminders):
                messagebox.showinfo("提示", "没有启用的提醒")
                return
            self._engine.start(self._reminders)
            self._start_btn.config(text="  停止  ", bg="#f44336")
            self._status_var.set("引擎运行中...")
        self._update_status()

    def _update_status(self):
        if self._engine.running:
            enabled = sum(1 for r in self._reminders if r.enabled)
            intervals = [r.interval_minutes for r in self._reminders if r.enabled]
            next_min = min(intervals) if intervals else 0
            self._statusbar_var.set(f"已启用 {enabled} 条提醒 | 最短间隔 {next_min} 分钟")
        else:
            self._statusbar_var.set("引擎未启动 - 点击「启动」开始提醒")
        self.root.after(5000, self._update_status)

    # ── 提醒触发 ──

    def _on_reminder(self, idx: int, r: Reminder):
        """由引擎线程调用，切到主线程处理"""
        self.root.after(0, self._handle_reminder, r)

    def _handle_reminder(self, r: Reminder):
        if r.use_sound:
            self._play_sound()
        if r.use_toast:
            self._show_toast(r)
        if r.use_popup:
            self._show_popup(r)

    def _play_sound(self):
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

    def _show_toast(self, r: Reminder):
        try:
            self._toaster.show_toast(
                "休息提醒",
                f"  {r.name}",
                duration=10,
                threaded=True,
                callback_on_click=self._on_toast_click,
            )
        except Exception:
            pass

    def _on_toast_click(self):
        self.root.after(0, self._show_from_tray)

    def _show_popup(self, r: Reminder):
        if not self.root.winfo_exists():
            return
        self._show_from_tray()
        ReminderPopup(self.root, r, on_snooze=lambda: self._snooze(r))

    def _snooze(self, r: Reminder):
        if self._snooze_timer:
            self._snooze_timer.cancel()

        def _re_fire():
            self.root.after(0, self._handle_reminder, r)

        self._snooze_timer = threading.Timer(5 * 60, _re_fire)
        self._snooze_timer.daemon = True
        self._snooze_timer.start()

    # ── 系统托盘 ──

    def _create_tray_image(self) -> Image.Image:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([8, 8, 56, 56], radius=12, fill="#4CAF50")
        draw.text((20, 16), "R", fill="white")
        return img

    def _hide_to_tray(self):
        self.root.withdraw()
        if self._tray_icon is None:
            menu = pystray.Menu(
                pystray.MenuItem("显示主窗口", lambda: self.root.after(0, self._show_from_tray)),
                pystray.MenuItem("退出", lambda: self.root.after(0, self._quit)),
            )
            self._tray_icon = pystray.Icon("ReminderApp", self._create_tray_image(), "休息提醒助手", menu)
            threading.Thread(target=self._tray_icon.run, daemon=True).start()

    def _show_from_tray(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _quit(self):
        self._engine.stop()
        if self._tray_icon:
            self._tray_icon.stop()
            self._tray_icon = None
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ─── 入口 ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = ReminderApp()
    app.run()
