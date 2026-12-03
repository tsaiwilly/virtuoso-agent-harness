"""The setup window: connections, passwordless SSH, the bridge, the agent tools, noVNC and the run log.

Every flow runs on the Worker's thread; this module lays out the window, shows the messages and asks the
questions (the dialogs are in gui_dialogs, the window's own skills, rules and noVNC tasks in gui_tasks). The
one-time password is read from its masked field only when a flow asks for it; the field is cleared at once and
again when the flow ends, and no attribute holds it.

While a flow runs, nothing else that starts one can be used: its buttons, the connection picker and the
language list are disabled until the flow's on_done has been pumped. A language switch saves the choice and
builds the window again on the same root, keeping the picked connection and the typed host, account and port.

The window is never smaller than its content asks for (up to the usable part of the screen), at any tk
scaling and in either language; a rebuilt window only grows. On a short screen the message area gives way
first, down to a few lines, and then the controls above it scroll; the message area itself stays in view.
"""
from __future__ import annotations

import functools
import gc
import os
import queue
import re
import shutil
import sys
import threading
import tkinter as tk
import weakref
from tkinter import ttk
from typing import Callable, List, Optional, Sequence, Tuple, Union

from vbsetup import cli, flows, gui_dialogs, gui_tasks
from vbsetup.core import kit, logbook, paths, sshsetup, starters
from vbsetup.core.messages import LANGS, Msg, VbError, detect_lang, render, save_lang
from vbsetup.core.runner import Runner
from vbsetup.gui_worker import Worker

PUMP_MS = 50
CLOSE_WAIT = 5.0                  # seconds close() waits for a running flow; the window is already hidden
DEFAULT_PORT = "22"
RBSTOP = "RBStop()"
EVAL_EXPR = "1+2"
DEFAULT_NAME = "default"          # how profiles_overview names the connection without a suffix
START_SIZE = (900, 720)           # the first window's size, unless its content needs more room
WRAP = "8.75i"                    # screen units follow tk scaling (840 pixels at 96 dpi)
ENTRY_PAD = (4, 12)
PAGE_PAD = (10, 6, 10, 10)        # around the controls and the message area (left, top, right, bottom)
MESSAGE_GAP = 8                   # between the controls and the message area
MESSAGE_LINES = 8                 # the message area asks for this many lines ...
MESSAGE_MIN_LINES = 3             # ... and gives way down to this many on a short screen
WHEEL_LINES = 3                   # one wheel step scrolls the controls this many lines
# Tk cannot tell the work area, so this much of the screen height is kept for panels, a taskbar or a dock,
# and the title bar (pixels at 96 dpi; more at a higher resolution).
SCREEN_MARGIN = 80 if sys.platform == "win32" else 100
KEEPS_CLIPBOARD = ("win32", "darwin")     # there Tk's clipboard outlives the window
CLIP_TIMEOUT = 10
LEVEL_COLORS = {"ok": "#1a7f37", "warn": "#9a6700", "error": "#cf222e"}
LANG_CHOICES = (("en", "gui.lang_en"), ("zh-TW", "gui.lang_zh"))

# Sentences written for the command line (they name its flags, or a command the window has a button for),
# and the wording the window shows instead. The run log keeps the command-line sentence.
WINDOW_WORDING = {
    "bridge.default_unconfirmed": "gui.default_unconfirmed",
    "bridge.install_done": "gui.install_done",
    "bridge.not_installed": "gui.not_installed",
    "bridge.start_failed": "gui.start_failed",
    "cli.env_missing_named": "gui.env_missing_named",
    "cli.need_host_user": "gui.need_host_user",
    "env.missing": "gui.env_missing",
    "fs.shared_refused": "gui.shared_refused",
    "profile.added": "gui.profile_added",
    "profile.default_set": "gui.default_set",
    "ssh.config_not_utf8": "gui.config_not_utf8",
    "ssh.config_unreadable": "gui.config_unreadable",
    "ssh.proxy_refused": "gui.proxy_refused",
}
SSH_BUTTONS = (("check", "gui.check"), ("test_ssh", "gui.test_ssh"), ("connect", "gui.connect"))
BRIDGE_BUTTONS = (("install_bridge", "gui.install_bridge"), ("start", "gui.start"), ("stop", "gui.stop"),
                  ("status", "gui.status"), ("doctor", "gui.doctor"), ("eval", "gui.eval"))
TOOL_BUTTONS = (("install_skills", "gui.install_skills"), ("rules", "gui.rules"))


def window_wording(msg: Msg) -> Msg:
    code = WINDOW_WORDING.get(msg.code)
    return msg if code is None else Msg(code, msg.level, msg.params)


def _enable(widget, on: bool) -> None:
    widget.state(["!disabled"] if on else ["disabled"])


def _window_size(root) -> Tuple[int, int]:
    """The window's current size: what the person made it, or what was set last."""
    match = re.match(r"(\d+)x(\d+)", root.geometry())
    return (int(match.group(1)), int(match.group(2))) if match else (root.winfo_width(), root.winfo_height())


def usable_size(root) -> Tuple[int, int]:
    """The largest window the screen can show whole: its width, and its height less SCREEN_MARGIN."""
    scale = max(1.0, float(root.winfo_fpixels("1i")) / 96.0)
    return root.winfo_screenwidth(), root.winfo_screenheight() - int(round(SCREEN_MARGIN * scale))


def clipboard_tools() -> List[List[str]]:
    """The command line's clipboard commands whose tool is on PATH (wl-copy, xclip, xsel), in its order."""
    commands = cli._clipboard_commands(False)
    return [argv for tool, argv in zip(cli._LINUX_CLIPBOARD, commands) if shutil.which(tool.split()[0])]


_clip_lock = threading.Lock()       # guards _clip_newest
_clip_newest = 0                    # the number of the latest copy handed to a clipboard tool
_clip_turn = threading.Lock()       # hand-offs reach the tools one at a time


def _next_handoff() -> int:
    """Number a new copy; every older hand-off that has not reached a tool yet gives up."""
    global _clip_newest
    with _clip_lock:
        _clip_newest += 1
        return _clip_newest


def _overtaken(number: int) -> bool:
    with _clip_lock:
        return number != _clip_newest


def _hand_to_tool(runner, commands: List[List[str]], text: str, number: int,
                  failed: Callable[[], None]) -> None:
    """On a daemon thread, holding no Tk object: the first tool that takes text keeps serving it after the
    window closes.

    The last copy wins: hand-offs take turns, and one that a newer copy has overtaken (its number is no longer
    the newest) stops before its next tool; the newer hand-off runs after it. When every tool fails, failed()
    posts the hint to paste before closing. Nothing else is logged or shown; Tk's clipboard has the text
    either way.
    """
    with _clip_turn:
        for argv in commands:
            if _overtaken(number):
                return
            try:
                if runner.run(argv, timeout=CLIP_TIMEOUT, input_text=text).code == 0:
                    return
            except Exception:
                continue
        if not _overtaken(number):
            failed()


def _note_later(window: "weakref.ref[App]", msg: Msg) -> None:
    """Posted from another thread, run by the pump: note msg in the window, if it is still there."""
    app = window()
    if app is not None and not app.closed:
        app.note(msg)


class WindowPrompter:
    """The Worker's prompter (gui_worker.Prompter). Runs on the main thread, inside the pump."""

    def __init__(self, app: "App"):
        self._app = app

    def confirm(self, plan: List[Msg]) -> bool:
        app = self._app
        for msg in plan:               # the worker logged the plan; it stays visible after the dialog
            app.show(msg)
        return gui_dialogs.ask_consent(app.root, app.lang, plan)

    def password(self) -> Optional[str]:
        return self._app.take_password()

    def fingerprints(self, lookup: str, fps: List[str]) -> bool:
        app = self._app
        app.note(Msg("connect.fp_list", "info", {"lookup": lookup}))
        for fp in fps:
            app.note(Msg("connect.fp_item", "info", {"fp": fp}))
        return gui_dialogs.ask_fingerprints(app.root, app.lang, lookup, fps)

    def download(self, commit: str) -> bool:
        return gui_dialogs.ask_download(self._app.root, self._app.lang, commit)

    def show(self, msg: Msg) -> None:
        self._app.show(msg)

    def show_raw(self, text: str) -> None:
        self._app.show_raw(text)

    def loaded(self, line: str) -> None:
        self._app.show_loaded(line)


class App:
    """The window. Tests pass their own root (and runner); run() makes the root and waits for the close.

    keep is what a language switch carries over (see switch_lang); the App it makes is in replaced_by.
    """

    def __init__(self, root: Optional[tk.Tk] = None, *, runner=None, lang: Optional[str] = None,
                 keep: Optional[dict] = None):
        self.root = root if root is not None else tk.Tk()
        self.runner = runner if runner is not None else Runner()
        self.lang = lang or detect_lang()
        self.closed = False
        self.replaced_by: Optional[App] = None
        self.starter_dialog: Optional[gui_dialogs.StarterDialog] = None
        self._running = False           # set when a flow starts, cleared when its on_done is pumped
        self._then: Optional[Callable[[], None]] = None
        self._queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._pump_id: Optional[str] = None
        self._rows: List[dict] = []
        self._page_scrolls = False      # whether the controls are taller than their room (the bar is shown)
        self.prompter = WindowPrompter(self)
        self.worker = Worker(self.post, self.prompter)
        style = ttk.Style(self.root)
        if sys.platform.startswith("linux") and "clam" in style.theme_names():
            style.theme_use("clam")
        self.root.title(self.t("gui.title"))
        if keep is None:                # a rebuilt window keeps the size the person gave it (_fit may grow it)
            self.root.geometry("%dx%d" % START_SIZE)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._load_profiles(keep.get("profile") if keep else None)
        if keep:
            self._restore(keep)
        self._refresh()
        self._fit(first=keep is None)
        self._pump_id = self.root.after(PUMP_MS, self._pump)
        if keep is None:
            self._on_check()            # the prerequisite check runs once on open

    def t(self, code: str) -> str:
        return render(Msg(code), self.lang)

    # --- layout ---------------------------------------------------------------------------------------------
    def _build(self) -> None:
        """The controls sit on a canvas, so that they can scroll on a short screen; the message area below
        them is outside it and always in view. The page's scrollbar shows only when the controls need it."""
        t = self.t
        self.buttons = {}
        frame = self.frame = ttk.Frame(self.root, padding=PAGE_PAD)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        canvas = self.canvas = tk.Canvas(frame, borderwidth=0, highlightthickness=0, width=1, height=1,
                                         yscrollincrement=self._line_height())
        background = ttk.Style(self.root).lookup("TFrame", "background")
        if background:
            canvas.configure(background=background)
        canvas.grid(row=0, column=0, sticky="nsew")
        self.page_bar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=self.page_bar.set)
        self.page_bar.grid(row=0, column=1, sticky="ns")
        self.page_bar.grid_remove()
        controls = self.controls = ttk.Frame(canvas)
        controls.columnconfigure(0, weight=1)
        self._controls_item = canvas.create_window(0, 0, window=controls, anchor="nw")

        header = ttk.Frame(controls)
        header.grid(row=0, column=0, sticky="ew")
        self.lang_box = ttk.Combobox(header, state="readonly", width=10,
                                     values=[t(code) for _, code in LANG_CHOICES])
        self.lang_box.pack(side="right")
        ttk.Label(header, text=t("gui.lang_label")).pack(side="right", padx=(0, 6))
        self._show_lang()
        self.lang_box.bind("<<ComboboxSelected>>", self._on_lang_pick)

        self._build_connection(controls).grid(row=1, column=0, sticky="ew", pady=(4, 0))
        actions = ttk.Frame(controls)
        actions.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        for title, specs in (("gui.ssh_section", SSH_BUTTONS), ("gui.bridge_section", BRIDGE_BUTTONS)):
            group = ttk.LabelFrame(actions, text=t(title), padding=8)
            group.pack(fill="x", pady=(0, 6))
            for key, code in specs:
                if key in flows.BRIDGE_COMMANDS:
                    command = (lambda cmd=key: self._bridge(cmd))
                else:
                    command = getattr(self, "_on_" + key)
                button = ttk.Button(group, text=t(code), command=command)
                button.pack(side="left", padx=(0, 6))
                self.buttons[key] = button
        self._build_tools(actions).pack(fill="x")
        self._build_load(controls).grid(row=3, column=0, sticky="ew", pady=(6, 0))

        box = self.message_box = ttk.LabelFrame(frame, text=t("gui.messages"), padding=(8, 4))
        box.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(MESSAGE_GAP, 0))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.messages = tk.Text(box, wrap="word", height=MESSAGE_LINES, state="disabled", borderwidth=0,
                                font="TkDefaultFont")
        bar = ttk.Scrollbar(box, orient="vertical", command=self.messages.yview)
        self.messages.configure(yscrollcommand=bar.set)
        self.messages.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        for level, color in LEVEL_COLORS.items():
            self.messages.tag_configure(level, foreground=color)
        self.messages.tag_configure("raw", font="TkFixedFont")

        canvas.bind("<Configure>", self._on_canvas_size)
        controls.bind("<Configure>", self._on_controls_size)
        frame.bind("<Configure>", self._layout_page)
        self._bind_wheel(canvas)          # and every control on it: the controls frame is the canvas's child

    # --- the window's size and the scrolling controls ---------------------------------------------------------
    def _line_height(self, font: str = "TkDefaultFont") -> int:
        return int(self.root.tk.call("font", "metrics", font, "-linespace"))

    def _message_slack(self) -> int:
        """How much the message area may give way: the lines between MESSAGE_LINES and MESSAGE_MIN_LINES."""
        return (MESSAGE_LINES - MESSAGE_MIN_LINES) * self._line_height(str(self.messages.cget("font")))

    def content_size(self) -> Tuple[int, int]:
        """The room the content asks for: every control and the full message area, without a page scrollbar."""
        width = max(self.controls.winfo_reqwidth(), self.message_box.winfo_reqwidth())
        height = self.controls.winfo_reqheight() + MESSAGE_GAP + self.message_box.winfo_reqheight()
        return width + PAGE_PAD[0] + PAGE_PAD[2], height + PAGE_PAD[1] + PAGE_PAD[3]

    def _fit(self, first: bool) -> None:
        """Never smaller than the content asks for, up to the usable screen; a rebuilt window only grows.

        The first window opens at START_SIZE, or larger when its content needs it. After a language switch
        the size the person chose stays, unless the new language needs more room. When even a message area
        of MESSAGE_MIN_LINES leaves the controls too little room, the width also keeps room for the page's
        scrollbar.
        """
        root = self.root
        root.update_idletasks()
        usable_w, usable_h = usable_size(root)
        need_w, need_h = self.content_size()
        if need_h - self._message_slack() > usable_h:
            need_w += self.page_bar.winfo_reqwidth()
        need_w, need_h = min(need_w, usable_w), min(need_h, usable_h)
        root.minsize(need_w, need_h)
        if first:
            width, height = min(max(START_SIZE[0], need_w), usable_w), min(max(START_SIZE[1], need_h), usable_h)
        else:
            have_w, have_h = _window_size(root)
            if have_w >= need_w and have_h >= need_h:
                self._layout_page()
                return
            width, height = max(have_w, need_w), max(have_h, need_h)
        root.geometry("%dx%d" % (width, height))
        self._layout_page()

    def _layout_page(self, _event=None) -> None:
        """Share the window's height: the controls get what they ask for while the message area keeps at least
        MESSAGE_MIN_LINES; with less room the controls scroll and the page's scrollbar shows."""
        room = self.frame.winfo_height() - PAGE_PAD[1] - PAGE_PAD[3] - MESSAGE_GAP
        controls_h = self.controls.winfo_reqheight()
        messages_min = self.message_box.winfo_reqheight() - self._message_slack()
        scrolls = room < controls_h + messages_min
        height = max(room - messages_min, 1) if scrolls else controls_h
        if int(self.canvas.cget("height")) != height:
            self.canvas.configure(height=height)
        if scrolls != self._page_scrolls:
            self._page_scrolls = scrolls
            if scrolls:
                self.page_bar.grid()
            else:
                self.page_bar.grid_remove()
                self.canvas.yview_moveto(0.0)
        self.messages.see(tk.END)

    def _on_canvas_size(self, _event=None) -> None:
        """The controls are as wide as the canvas, like the message area below them."""
        self.canvas.itemconfigure(self._controls_item, width=self.canvas.winfo_width())
        self._on_controls_size()

    def _on_controls_size(self, _event=None) -> None:
        """The canvas asks for the controls' width, and its scroll region follows their height."""
        controls = self.controls
        if int(self.canvas.cget("width")) != controls.winfo_reqwidth():
            self.canvas.configure(width=controls.winfo_reqwidth())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), controls.winfo_reqheight()))
        self._layout_page()

    def _bind_wheel(self, widget) -> None:
        """One wheel handler on widget and on each widget below it: the wheel over the controls scrolls them.
        The message area is outside the canvas and scrolls its own text."""
        handler = self._on_picker_wheel if isinstance(widget, ttk.Combobox) else self._on_wheel
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(sequence, handler, add="+")
        for child in widget.winfo_children():
            self._bind_wheel(child)

    def _on_picker_wheel(self, event) -> str:
        """Over a picker the wheel scrolls the page too and never changes the choice: Tk's own wheel binding
        would pick the next entry, and the connection picker would then fill in another host unnoticed."""
        self._on_wheel(event)
        return "break"

    def _on_wheel(self, event) -> None:
        if not self._page_scrolls:
            return
        if event.num == 4 or (event.num not in (4, 5) and event.delta > 0):
            step = -WHEEL_LINES
        elif event.num == 5 or event.delta < 0:
            step = WHEEL_LINES
        else:
            return
        self.canvas.yview_scroll(step, "units")

    def _build_connection(self, parent) -> ttk.LabelFrame:
        t = self.t
        conn = ttk.LabelFrame(parent, text=t("gui.connection"), padding=8)
        conn.columnconfigure(1, weight=1)
        conn.columnconfigure(5, weight=1)
        ttk.Label(conn, text=t("gui.profile")).grid(row=0, column=0, sticky="w")
        top = ttk.Frame(conn)                    # the picker and its buttons; the picker gives way first
        top.grid(row=0, column=1, columnspan=5, sticky="ew", padx=(4, 0), pady=(0, 6))
        self.picker = ttk.Combobox(top, state="readonly")
        self.picker.bind("<<ComboboxSelected>>", self._on_pick)
        self.buttons["profile_add"] = ttk.Button(top, text=t("gui.profile_add"), command=self._on_profile_add)
        self.profile_buttons = {
            "delete": ttk.Button(top, text=t("gui.profile_delete"), command=self._on_profile_delete),
            "default": ttk.Button(top, text=t("gui.profile_set_default"), command=self._on_profile_default),
        }
        for button in reversed((self.buttons["profile_add"], *self.profile_buttons.values())):
            button.pack(side="right", padx=(4, 0))
        self.picker.pack(side="left", fill="x", expand=True)
        self.host_var = tk.StringVar(self.root)
        self.port_var = tk.StringVar(self.root, value=DEFAULT_PORT)
        self.user_var = tk.StringVar(self.root)
        ttk.Label(conn, text=t("gui.host")).grid(row=1, column=0, sticky="w")
        self.host_entry = ttk.Entry(conn, textvariable=self.host_var)
        self.host_entry.grid(row=1, column=1, sticky="ew", padx=ENTRY_PAD)
        ttk.Label(conn, text=t("gui.port")).grid(row=1, column=2, sticky="w")
        ttk.Entry(conn, textvariable=self.port_var, width=7).grid(row=1, column=3, sticky="w", padx=(4, 12))
        ttk.Label(conn, text=t("gui.user")).grid(row=1, column=4, sticky="w")
        user_entry = ttk.Entry(conn, textvariable=self.user_var)
        user_entry.grid(row=1, column=5, sticky="ew", padx=(ENTRY_PAD[0], 0))
        ttk.Label(conn, text=t("gui.password")).grid(row=2, column=0, sticky="w", pady=(6, 0))
        # No textvariable: the typed password lives only in this widget until a flow asks for it.
        self.password_entry = ttk.Entry(conn, show="*", exportselection=False, width=24)
        self.password_entry.grid(row=2, column=1, sticky="w", padx=ENTRY_PAD, pady=(6, 0))
        ttk.Label(conn, text=t("gui.password_note"), wraplength=WRAP, justify="left").grid(
            row=3, column=1, columnspan=5, sticky="w", padx=(ENTRY_PAD[0], 0))
        # The entry columns never get narrower than their entries ask for (ttk sets the request at once).
        wide = max(self.host_entry.winfo_reqwidth(), self.password_entry.winfo_reqwidth())
        conn.columnconfigure(1, minsize=wide + sum(ENTRY_PAD))
        conn.columnconfigure(5, minsize=user_entry.winfo_reqwidth() + ENTRY_PAD[0])
        return conn

    def _build_tools(self, parent) -> ttk.LabelFrame:
        t = self.t
        tools = ttk.LabelFrame(parent, text=t("gui.tools_section"), padding=8)
        row = ttk.Frame(tools)
        row.pack(fill="x")
        for key, code in TOOL_BUTTONS:
            self.buttons[key] = ttk.Button(row, text=t(code), command=getattr(self, "_on_" + key))
            self.buttons[key].pack(side="left", padx=(0, 6))
        self.starters_button = ttk.Button(row, text=t("gui.starters"), command=self.open_starters)
        self.starters_button.pack(side="left")
        row = ttk.Frame(tools)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text=t("gui.vnc_label")).pack(side="left")
        self.vnc_var = tk.StringVar(self.root)
        ttk.Entry(row, textvariable=self.vnc_var, width=26).pack(side="left", padx=6)
        self.buttons["vnc"] = ttk.Button(row, text=t("gui.vnc_start"), command=self._on_vnc)
        self.buttons["vnc"].pack(side="left")
        return tools

    def _build_load(self, parent) -> ttk.LabelFrame:
        t = self.t
        load = ttk.LabelFrame(parent, text=t("gui.load_section"), padding=8)
        load.columnconfigure(0, weight=1)
        self._load_var = tk.StringVar(self.root)
        self.load_entry = ttk.Entry(load, textvariable=self._load_var, state="readonly")
        self.load_entry.grid(row=0, column=0, sticky="ew")
        self.copy_load_button = ttk.Button(load, text=t("gui.copy"), command=self._on_copy_load)
        self.copy_load_button.grid(row=0, column=1, padx=(6, 0))
        self.copy_load_button.state(["disabled"])
        self.copy_rbstop_button = ttk.Button(load, text=t("gui.copy_rbstop"), command=self._on_copy_rbstop)
        self.copy_rbstop_button.grid(row=0, column=2, padx=(6, 0))
        ttk.Label(load, text=t("gui.ciw_only"), wraplength=WRAP, justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(load, text=t("bridge.switch_hint"), wraplength=WRAP, justify="left").grid(
            row=2, column=0, columnspan=3, sticky="w")
        return load

    # --- the queue from the worker thread -------------------------------------------------------------------
    def post(self, fn: Callable[[], None]) -> None:
        """Called by the worker from its thread: never blocks; the pump runs fn on the main thread."""
        self._queue.put(fn)

    def _pump(self) -> None:
        self._pump_id = None
        while not self.closed:
            try:
                fn = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()              # a question may open a dialog here; closing the window ends the loop
            except Exception:
                self.root.report_callback_exception(*sys.exc_info())
        if not self.closed:
            try:
                self._pump_id = self.root.after(PUMP_MS, self._pump)
            except tk.TclError:
                pass

    # --- flows ----------------------------------------------------------------------------------------------
    def start_flow(self, fn: Callable, then: Optional[Callable[[], None]] = None) -> bool:
        """Run fn(ui) on the worker; flow controls stay disabled until its on_done has been pumped.

        fn runs on the worker thread: it must not hold the App or any Tk object (take plain values instead).
        """
        if self._running or self.closed:
            return False
        self._running, self._then = True, then
        self._refresh()
        if not self.worker.start(fn, self._on_done):
            self._running, self._then = False, None
            self._refresh()
            return False
        return True

    def _on_done(self, _code: int) -> None:
        self._running = False
        self._clear_password()
        then, self._then = self._then, None
        try:
            if then is not None:
                then()
        finally:
            self._refresh()

    def _refresh(self) -> None:
        """While a flow runs, nothing that starts another one (or changes the connection) can be used."""
        idle = not self._running and not self.closed
        for button in self.buttons.values():
            _enable(button, idle)
        _enable(self.picker, idle)
        _enable(self.lang_box, idle)
        row = self._picked()
        _enable(self.profile_buttons["delete"], idle and row is not None and row["name"] != DEFAULT_NAME)
        _enable(self.profile_buttons["default"], idle and row is not None and not row["is_default"])

    # --- the password -----------------------------------------------------------------------------------------
    def _clear_password(self) -> None:
        try:
            self.password_entry.delete(0, tk.END)
        except tk.TclError:
            pass

    def take_password(self) -> Optional[str]:
        """A flow asks for the password: read the masked field once and clear it; nothing keeps a copy."""
        value = self.password_entry.get()
        self._clear_password()
        return value or None

    # --- the message area ---------------------------------------------------------------------------------
    def show(self, msg: Msg) -> None:
        msg = window_wording(msg)
        self._append(render(msg, self.lang), msg.level)

    def note(self, msg: Msg) -> None:
        """A message from the window itself: logged in English like a flow's message, then shown."""
        logbook.append(render(msg, "en"), msg.level)
        self.show(msg)

    def show_raw(self, text: str) -> None:
        if text:
            self._append(text, "raw")

    def _append(self, text: str, tag: str) -> None:
        box = self.messages
        box.configure(state="normal")
        box.insert(tk.END, text + "\n", (tag,))
        box.configure(state="disabled")
        box.see(tk.END)

    def show_loaded(self, line: str) -> None:
        self._set_loaded(line)
        self.show(Msg("bridge.load_line", "ok", {"line": line}))     # the worker logged this one
        self.note(Msg("bridge.switch_hint"))

    def _set_loaded(self, line: str) -> None:
        self._load_var.set(line)
        self.copy_load_button.state(["!disabled"])

    def _to_clipboard(self, text: str) -> Tuple[bool, Optional[Msg]]:
        """Put text on the clipboard: (whether that worked, a hint to show with the confirmation, or None).

        On Linux Tk's clipboard empties when this window closes (unless a clipboard manager takes it over), so
        the text also goes to the first clipboard tool found, which keeps it. That runs on a daemon thread, so
        a slow tool never holds up the window; the last copy wins. Without a tool, the hint says to paste
        before closing; when every tool fails, the thread posts the same hint.
        """
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError:
            return False, None
        if sys.platform in KEEPS_CLIPBOARD:
            return True, None
        commands = clipboard_tools()
        hint = Msg("gui.copy_keep_open", "warn")
        if not commands:
            return True, hint
        # post(), without holding the window: the queue's put and a weak reference, nothing Tk.
        failed = functools.partial(self._queue.put, functools.partial(_note_later, weakref.ref(self), hint))
        threading.Thread(target=_hand_to_tool, args=(self.runner, commands, text, _next_handoff(), failed),
                         name="vbsetup-clipboard", daemon=True).start()
        return True, None

    def _copy(self, text: str, done: Msg) -> None:
        ok, hint = self._to_clipboard(text)
        self.note(done if ok else Msg("gui.copy_failed", "warn"))
        if ok and hint is not None:
            self.note(hint)

    def _on_copy_load(self) -> None:
        line = self._load_var.get()
        if line:
            self._copy(line, Msg("bridge.copied", "ok"))

    def _on_copy_rbstop(self) -> None:
        self._copy(RBSTOP, Msg("gui.rbstop_copied", "ok"))

    # --- the connection picker and the fields ---------------------------------------------------------------
    def _load_profiles(self, keep: Union[None, str, Sequence[Optional[str]]] = None) -> None:
        """Fill the picker from .env (a small file read on the main thread); a bad .env is reported.

        keep: the connection(s) to pick again, first match wins; otherwise the .env default is picked. The
        picked connection's host and account are filled in; the port stays (.env has none, and only a pick by
        the person resets it, or a Delete that moves the picker to another host: see _after_delete).
        """
        try:
            rows = flows.profiles_overview()
        except VbError as exc:
            rows = []
            self.note(exc.msg)
        except OSError as exc:          # e.g. no permission to read it
            rows = []
            self.note(Msg("cli.failed", "error", {"detail": str(exc) or type(exc).__name__}))
        self._rows = rows
        self.picker.configure(values=[self._entry(row) for row in rows])
        names = [row["name"] for row in rows]
        wanted = [keep] if isinstance(keep, str) else list(keep or ())
        found = next((names.index(name) for name in wanted if name in names), None)
        if not rows:
            self.picker.set("")
        else:
            if found is None:
                found = next((i for i, row in enumerate(rows) if row["is_default"]), 0)
            self.picker.current(found)
            self._fill(rows[found], keep_port=True)
        self._refresh()
        self._sync_starters()

    def _entry(self, row: dict) -> str:
        code = "gui.profile_entry_default" if row["is_default"] else "gui.profile_entry"
        params = {"name": row["name"], "user": row["user"] or "?", "host": row["host"] or "?"}
        return render(Msg(code, "info", params), self.lang)

    def _fill(self, row: dict, keep_port: bool = False) -> None:
        # .env keeps no SSH port (its ports are the tunnel's), so picking a connection resets it to 22.
        self.host_var.set(row["host"])
        self.user_var.set(row["user"])
        if not keep_port:
            self.port_var.set(DEFAULT_PORT)

    def _on_pick(self, _event=None) -> None:
        row = self._picked()
        if row is not None:
            self._fill(row)
        self._refresh()
        self._sync_starters()

    def _picked(self) -> Optional[dict]:
        index = self.picker.current()
        return self._rows[index] if 0 <= index < len(self._rows) else None

    def _picked_name(self) -> Optional[str]:
        row = self._picked()
        return row["name"] if row is not None else None

    def selected_profile(self) -> Optional[str]:
        """The picked connection's name; None for the default connection or when nothing is picked."""
        name = self._picked_name()
        return None if name == DEFAULT_NAME else name

    @staticmethod
    def _value(var: tk.StringVar) -> Optional[str]:
        return var.get().strip() or None

    def _target(self) -> Optional[Tuple[str, str, str]]:
        host, user = self._value(self.host_var), self._value(self.user_var)
        if host is None or user is None:
            self.note(Msg("gui.need_target", "warn"))
            return None
        return host, self.port_var.get().strip() or DEFAULT_PORT, user

    # --- connection and bridge buttons ------------------------------------------------------------------------
    def _on_check(self) -> None:
        runner = self.runner
        self.start_flow(lambda ui: flows.check(runner, ui, need_gui=False))

    def _on_test_ssh(self) -> None:
        target = self._target()
        if target is None:
            return
        host, port, user = target
        runner = self.runner

        def flow(ui) -> int:
            flows.check_target(host, user, port)       # host and user go onto the ssh command line
            return 0 if sshsetup.test_only(runner, host, int(port), user, ui.emit) else 1
        self.start_flow(flow)

    def _on_connect(self) -> None:
        target = self._target()
        if target is None:
            return
        host, port, user = target
        runner = self.runner
        self.start_flow(lambda ui: flows.connect(runner, ui, host, port, user))

    def _on_install_bridge(self) -> None:
        host, user = self._value(self.host_var), self._value(self.user_var)
        if not paths.env_file().exists() and (host is None or user is None):
            self.note(Msg("gui.need_host_user", "warn"))
            return
        runner, profile, keep = self.runner, self.selected_profile(), self._picked_name()

        def flow(ui) -> int:
            return flows.install_bridge(runner, ui, host=host, user=user, profile=profile, toolkit=None,
                                        zip_path=None, sha256=None)
        self.start_flow(flow, then=lambda: self._load_profiles(keep))

    def _bridge(self, cmd: str) -> None:
        runner, profile = self.runner, self.selected_profile()
        expr = EVAL_EXPR if cmd == "eval" else None
        self.start_flow(lambda ui: flows.bridge_cmd(runner, ui, cmd, profile, expr=expr))

    # --- connections in .env ----------------------------------------------------------------------------------
    def _on_profile_add(self) -> None:
        answer = gui_dialogs.ask_profile(self.root, self.lang, self.host_var.get().strip(),
                                         self.user_var.get().strip())
        if answer is None:
            return
        name, host, user = answer
        if not (name and host and user):
            self.note(Msg("gui.need_profile_fields", "warn"))
            return
        keep = (name, self._picked_name())             # the new connection, or the one picked before
        self.start_flow(lambda ui: flows.profile_add(ui, name, host, user), then=lambda: self._load_profiles(keep))

    def _on_profile_delete(self) -> None:
        name, runner = self._picked_name(), self.runner
        if name is None or name == DEFAULT_NAME:
            return
        self.start_flow(lambda ui: flows.profile_delete(runner, ui, name), then=lambda: self._after_delete(name))

    def _after_delete(self, name: str) -> None:
        """Fill the picker again; once name is gone it moves to the .env default. The typed port belongs to the
        host it was typed for: it stays when the host is still the same and goes back to 22 for another one."""
        host = self.host_var.get().strip()
        self._load_profiles(name)
        if self.host_var.get().strip() != host:
            self.port_var.set(DEFAULT_PORT)

    def _on_profile_default(self) -> None:
        name = self._picked_name()
        if name is None:
            return
        self.start_flow(lambda ui: flows.profile_default(ui, name), then=lambda: self._load_profiles(name))

    # --- agent tools and noVNC ----------------------------------------------------------------------------------
    def _tool(self):
        """The kit's install_skills module (a small file, loaded here); None after reporting a missing kit."""
        try:
            return kit.install_skills_module()
        except VbError as exc:
            self.note(exc.msg)
            return None

    def _on_install_skills(self) -> None:
        tool = self._tool()
        if tool is None:
            return
        choice = gui_dialogs.ask_skills(self.root, self.lang, sorted(tool.AGENT_DIRS))
        if choice is None:
            return
        agent, scope, project, hook = choice
        self.start_flow(lambda ui: gui_tasks.install_skills(ui, tool, agent, scope, project, hook))

    def _on_rules(self) -> None:
        tool = self._tool()
        if tool is None:
            return
        project = gui_dialogs.ask_folder(self.root, self.lang)
        if project is None:
            return
        self.start_flow(lambda ui: gui_tasks.write_rules(ui, tool, project))

    def _on_vnc(self) -> None:
        target = self.vnc_var.get().strip()
        try:
            address = gui_tasks.vnc_address(target)
        except flows.BadInput as exc:
            self.note(exc.msg)
            return
        self.note(Msg("gui.vnc_viewer_hint", "info", {"address": address}))
        runner = self.runner
        self.start_flow(lambda ui: gui_tasks.start_vnc(runner, ui, target))

    # --- starter prompts ----------------------------------------------------------------------------------------
    def open_starters(self) -> None:
        dialog = self.starter_dialog
        if dialog is not None and dialog.alive():
            dialog.sync()
            dialog.show()
            return
        try:
            doc = starters.load_doc(self.lang)
        except VbError as exc:
            self.note(exc.msg)
            return
        self.starter_dialog = gui_dialogs.StarterDialog(self.root, self.lang, doc, self._phrase,
                                                        self._to_clipboard, self._starter_copied,
                                                        warning=self._starter_warning)

    def _phrase(self) -> str:
        return starters.connection_phrase(self.selected_profile(), self.lang)

    def _starter_warning(self) -> Optional[Msg]:
        """The unnamed connection is picked but VB_PROFILE makes another one the default: the starters' commands
        without -p would reach that one. None otherwise. The message names the picked row as the picker shows
        it (default: user@host)."""
        row = self._picked()
        if row is None or row["name"] != DEFAULT_NAME or row["is_default"]:
            return None
        picked = self._entry(row)
        other = next((r["name"] for r in self._rows if r["is_default"]), None)
        if other is None:                       # VB_PROFILE names a connection that is not in .env
            return Msg("starters.default_unknown", "warn", {"picked": picked})
        return Msg("starters.default_elsewhere", "warn", {"name": other, "picked": picked})

    def _starter_copied(self, title: str) -> None:
        self.note(Msg("starters.log_copied", "info", {"title": title}))

    def _sync_starters(self) -> None:
        dialog = self.starter_dialog
        if dialog is not None and dialog.alive():
            dialog.sync()

    # --- language -------------------------------------------------------------------------------------------
    def _show_lang(self) -> None:
        codes = [lang for lang, _ in LANG_CHOICES]
        self.lang_box.current(codes.index(self.lang) if self.lang in codes else 0)

    def _on_lang_pick(self, _event=None) -> None:
        index = self.lang_box.current()
        if 0 <= index < len(LANG_CHOICES) and LANG_CHOICES[index][0] != self.lang:
            lang = LANG_CHOICES[index][0]
            self.root.after_idle(lambda: self.switch_lang(lang))    # not from inside the list's own event

    def switch_lang(self, lang: str) -> Optional["App"]:
        """Save lang and build the window again in it; None (and no change) while a flow runs.

        The picked connection and the typed host, account and port stay; the password never does. If the new
        window cannot be built, None too: the blank window says so and can still be closed.
        """
        if self._running or self.closed or lang not in LANGS or lang == self.lang:
            if not self.closed:
                self._show_lang()
            return None
        try:
            save_lang(lang)
        except OSError as exc:
            self.note(Msg("cli.failed", "error", {"detail": str(exc) or type(exc).__name__}))
            self._show_lang()
            return None
        keep = {"profile": self._picked_name(), "host": self.host_var.get(), "user": self.user_var.get(),
                "port": self.port_var.get(), "load": self._load_var.get(), "vnc": self.vnc_var.get()}
        self._teardown()
        for child in self.root.winfo_children():
            child.destroy()
        try:
            new = App(self.root, runner=self.runner, lang=lang, keep=keep)
        except Exception as exc:
            self._rebuild_failed(exc)
            return None
        self.replaced_by = new
        new.note(Msg("lang.saved", "ok", {"lang": lang}))
        effective = detect_lang()
        if effective != lang:
            new.note(Msg("lang.overridden", "warn", {"lang": effective}))
        return new

    def _rebuild_failed(self, exc: Exception) -> None:
        """The window could not be built again: it still closes, and it says what happened (logged too)."""
        root = self.root
        msg = Msg("gui.rebuild_failed", "error", {"detail": str(exc) or type(exc).__name__})
        logbook.append(render(msg, "en"), msg.level)
        try:
            root.protocol("WM_DELETE_WINDOW", root.destroy)
            for child in root.winfo_children():         # whatever the failed build left behind
                child.destroy()
            ttk.Label(root, text=render(msg, self.lang), wraplength=WRAP, justify="left", padding=16).pack(
                fill="both", expand=True)
        except tk.TclError:
            pass

    def _restore(self, keep: dict) -> None:
        for var, key in ((self.host_var, "host"), (self.user_var, "user"), (self.port_var, "port"),
                         (self.vnc_var, "vnc")):
            var.set(keep.get(key) or "")
        if keep.get("load"):
            self._set_loaded(keep["load"])

    # --- closing --------------------------------------------------------------------------------------------
    def _teardown(self) -> None:
        """Answer every open question no and stop the worker and the pump; the widgets stay.

        What is still queued is dropped here, on the main thread: a clipboard thread may hold the queue a
        while longer, so nothing left in it may keep the window alive.
        """
        self.closed = True
        self._clear_password()
        self.worker.shutdown(CLOSE_WAIT)
        if self._pump_id is not None:
            try:
                self.root.after_cancel(self._pump_id)
            except tk.TclError:
                pass
            self._pump_id = None
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def close(self) -> None:
        """Hide the window at once, stop the worker (a flow may still run), then destroy the window."""
        if self.closed:
            return
        try:
            self.root.withdraw()
        except tk.TclError:
            pass
        self._teardown()
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def _current(app: App) -> App:
    while app.replaced_by is not None:
        app = app.replaced_by
    return app


def run(*, runner=None, lang: Optional[str] = None) -> int:
    """Open the window and return when it is closed. Without a display: VbError gui.no_display."""
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise VbError("gui.no_display", {"detail": str(exc)})
    app = App(root, runner=runner, lang=lang)
    autoclose = os.environ.get("VBSETUP_GUI_AUTOCLOSE_MS", "")
    if autoclose.isdigit():             # not documented: lets a smoke test open and close the real window
        root.after(int(autoclose), lambda: _current(app).close())
    try:
        root.mainloop()
    finally:
        last = _current(app)
        last.close()
        # Every App of this run (a language switch makes a new one) is still referenced here, so none was
        # finalized on another thread; collect them now, on the thread that made their Tcl objects.
        del app, last, root
        gc.collect()
    return 0
