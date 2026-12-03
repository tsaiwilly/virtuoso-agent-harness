"""The setup window's dialogs. Every question defaults to no, and closing a dialog answers no.

The choice dialogs (a new connection, where to install the skills) answer None when cancelled; the starter
prompts are a window of their own that stays open beside the main window.

Only this module and gui.py import tkinter. Every visible string comes from the message catalogs, except the
starter prompts themselves (templates/starters.<lang>.json).
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Iterable, List, NamedTuple, Optional, Tuple

from vbsetup.core import starters
from vbsetup.core.messages import Msg, render

WRAP = 560
NO_KEYS = ("<Return>", "<KP_Enter>", "<Escape>")
TEXT_FONT = "TkDefaultFont"
WARN_COLOR = "#9a6700"          # gui.LEVEL_COLORS["warn"]


def rendered(msgs: Iterable[Msg], lang: str, question: Optional[Msg] = None) -> str:
    """Messages one per line; a question goes last, after a blank line."""
    text = "\n".join(render(msg, lang) for msg in msgs)
    if question is not None:
        text += "\n\n" + render(question, lang)
    return text


def ask_consent(parent, lang: str, plan: List[Msg]) -> bool:
    """The plan, then 'Go ahead?'. No is the default button, so Enter does not agree."""
    return bool(messagebox.askyesno(render(Msg("gui.confirm_title"), lang),
                                    rendered(plan, lang, Msg("cli.proceed")),
                                    default=messagebox.NO, parent=parent))


def ask_download(parent, lang: str, commit: str) -> bool:
    """Whether to download the pinned bridge source; bridge.download_plan was shown just before."""
    return bool(messagebox.askyesno(render(Msg("gui.download_title"), lang),
                                    render(Msg("gui.download_confirm", "info", {"commit": commit}), lang),
                                    default=messagebox.NO, parent=parent))


class FingerprintDialog:
    """Lists the host keys recorded for lookup and asks whether they match the administrator's fingerprint.

    No has the focus and is the default button. Return, Escape and closing the window all answer no, even
    while Yes has the focus. Building the dialog does not wait, so tests can drive it; ask_fingerprints waits.
    """

    def __init__(self, parent, lang: str, lookup: str, fps: List[str]):
        self.answer = False
        top = self.top = tk.Toplevel(parent)
        top.title(render(Msg("gui.fp_title"), lang))
        top.transient(parent)
        body = ttk.Frame(top, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=render(Msg("connect.fp_list", "info", {"lookup": lookup}), lang),
                  wraplength=WRAP, justify="left").pack(anchor="w")
        box = tk.Text(body, height=max(1, min(len(fps), 8)), width=72, wrap="none", font="TkFixedFont")
        box.insert(tk.END, rendered([Msg("connect.fp_item", "info", {"fp": fp}) for fp in fps], lang))
        box.configure(state="disabled")          # selectable for comparing, not editable
        box.pack(fill="x", pady=8)
        ttk.Label(body, text=render(Msg("connect.fp_confirm", "warn"), lang),
                  wraplength=WRAP, justify="left").pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(anchor="e", pady=(12, 0))
        self.no = ttk.Button(row, text=render(Msg("gui.no"), lang), default="active",
                             command=lambda: self.close(False))
        self.yes = ttk.Button(row, text=render(Msg("gui.yes"), lang), default="normal",
                              command=lambda: self.close(True))
        self.no.pack(side="right")
        self.yes.pack(side="right", padx=(0, 8))
        for sequence in NO_KEYS:
            top.bind(sequence, lambda _event: self.close(False))
        top.protocol("WM_DELETE_WINDOW", lambda: self.close(False))
        self.no.focus_set()

    def close(self, answer: bool) -> None:
        self.answer = bool(answer)
        try:
            self.top.destroy()
        except tk.TclError:
            pass

    def grab(self) -> None:
        _grab(self.top)


def _grab(top) -> None:
    """Make a dialog modal as soon as it can be (a window manager may map it a moment later)."""
    try:
        if top.winfo_exists():
            top.grab_set()
    except tk.TclError:
        try:
            top.after(50, lambda: _grab(top))
        except tk.TclError:
            pass


def ask_fingerprints(parent, lang: str, lookup: str, fps: List[str]) -> bool:
    """Modal: waits until the dialog is answered or closed (also when its parent is destroyed)."""
    dialog = FingerprintDialog(parent, lang, lookup, fps)
    dialog.grab()
    dialog.top.wait_window()
    return dialog.answer


def ask_folder(parent, lang: str, initial: Optional[str] = None) -> Optional[str]:
    """The system folder picker; None when cancelled."""
    path = filedialog.askdirectory(parent=parent, title=render(Msg("gui.folder_title"), lang),
                                   initialdir=initial or None, mustexist=True)
    return os.path.normpath(path) if path else None


# --- choice dialogs: OK answers, Cancel / Escape / closing answer None ------------------------------------------

class _Choice:
    """A small modal form. Building it does not wait, so tests can drive it; wait() does."""

    def __init__(self, parent, lang: str, title: str):
        self.lang = lang
        self.answer = None
        top = self.top = tk.Toplevel(parent)
        top.title(self.t(title))
        top.transient(parent)
        top.resizable(False, False)
        self.body = ttk.Frame(top, padding=12)
        self.body.pack(fill="both", expand=True)
        top.bind("<Escape>", lambda _event: self.close(None))
        top.protocol("WM_DELETE_WINDOW", lambda: self.close(None))

    def t(self, code: str) -> str:
        return render(Msg(code), self.lang)

    def add_buttons(self, row: int) -> None:
        bar = ttk.Frame(self.body)
        bar.grid(row=row, column=0, columnspan=3, sticky="e", pady=(12, 0))
        self.cancel = ttk.Button(bar, text=self.t("gui.cancel"), command=lambda: self.close(None))
        self.ok = ttk.Button(bar, text=self.t("gui.ok"), default="active", command=self.submit)
        self.cancel.pack(side="right")
        self.ok.pack(side="right", padx=(0, 8))
        self.top.bind("<Return>", lambda _event: self.submit())

    def submit(self) -> None:
        raise NotImplementedError

    def close(self, answer) -> None:
        self.answer = answer
        try:
            self.top.destroy()
        except tk.TclError:
            pass

    def wait(self):
        _grab(self.top)
        self.top.wait_window()
        return self.answer


class ProfileDialog(_Choice):
    """Name, host and account of a new connection; answers (name, host, user), stripped."""

    def __init__(self, parent, lang: str, host: str, user: str):
        super().__init__(parent, lang, "gui.profile_add_title")
        body = self.body
        self.name_var = tk.StringVar(self.top)
        self.host_var = tk.StringVar(self.top, value=host or "")
        self.user_var = tk.StringVar(self.top, value=user or "")
        rows = (("gui.profile_name", self.name_var), ("gui.host", self.host_var), ("gui.user", self.user_var))
        entries = []
        for row, (code, var) in enumerate(rows):
            ttk.Label(body, text=self.t(code)).grid(row=row, column=0, sticky="w", pady=2)
            entry = ttk.Entry(body, textvariable=var, width=32)
            entry.grid(row=row, column=1, sticky="ew", padx=(8, 0), pady=2)
            entries.append(entry)
        ttk.Label(body, text=self.t("gui.profile_name_note")).grid(row=3, column=1, sticky="w", padx=(8, 0))
        self.add_buttons(4)
        entries[0].focus_set()

    def submit(self) -> None:
        self.close(tuple(var.get().strip() for var in (self.name_var, self.host_var, self.user_var)))


def ask_profile(parent, lang: str, host: str, user: str) -> Optional[Tuple[str, str, str]]:
    return ProfileDialog(parent, lang, host, user).wait()


class SkillsChoice(NamedTuple):
    agent: str
    scope: str                  # "user" or "project"
    project: Optional[str]      # the project folder when scope is "project"
    hook: bool                  # also install the design-flow hook


class SkillsDialog(_Choice):
    """Which agent, for all projects or one project folder, and whether to add the design-flow hook."""

    def __init__(self, parent, lang: str, agents: List[str]):
        super().__init__(parent, lang, "gui.skills_title")
        body = self.body
        row = ttk.Frame(body)
        row.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(row, text=self.t("gui.skills_agent")).pack(side="left")
        self.agent = ttk.Combobox(row, state="readonly", values=list(agents), width=14)
        self.agent.current(agents.index("claude") if "claude" in agents else 0)
        self.agent.pack(side="left", padx=(8, 0))
        self.scope_var = tk.StringVar(self.top, value="user")
        self.user_radio = ttk.Radiobutton(body, text=self.t("gui.skills_scope_user"), value="user",
                                          variable=self.scope_var, command=self._on_scope)
        self.project_radio = ttk.Radiobutton(body, text=self.t("gui.skills_scope_project"), value="project",
                                             variable=self.scope_var, command=self._on_scope)
        self.user_radio.grid(row=1, column=0, columnspan=3, sticky="w")
        self.project_radio.grid(row=2, column=0, columnspan=3, sticky="w")
        self.project_var = tk.StringVar(self.top)
        self.project_entry = ttk.Entry(body, textvariable=self.project_var, width=48)
        self.project_entry.grid(row=3, column=0, columnspan=2, sticky="ew", padx=(20, 6), pady=(2, 8))
        self.browse = ttk.Button(body, text=self.t("gui.browse"), command=self._on_browse)
        self.browse.grid(row=3, column=2, sticky="w", pady=(2, 8))
        self.hook_var = tk.BooleanVar(self.top, value=False)
        ttk.Checkbutton(body, text=self.t("gui.skills_hook"), variable=self.hook_var).grid(
            row=4, column=0, columnspan=3, sticky="w")
        self.add_buttons(5)
        self._on_scope()

    def _on_scope(self) -> None:
        state = ["!disabled"] if self.scope_var.get() == "project" else ["disabled"]
        self.project_entry.state(state)
        self.browse.state(state)

    def _on_browse(self) -> None:
        path = ask_folder(self.top, self.lang, self.project_var.get().strip() or None)
        if path:
            self.project_var.set(path)

    def submit(self) -> None:
        scope = self.scope_var.get()
        project = (self.project_var.get().strip() or None) if scope == "project" else None
        self.close(SkillsChoice(self.agent.get(), scope, project, bool(self.hook_var.get())))


def ask_skills(parent, lang: str, agents: List[str]) -> Optional[SkillsChoice]:
    return SkillsDialog(parent, lang, agents).wait()


# --- the starter prompts -----------------------------------------------------------------------------------------

class StarterDialog:
    """The starter prompts with the chosen connection filled in: pick one, edit it, copy it to the agent.

    Not modal. phrase() gives the words for the connection picked in the main window; sync() puts a new one
    in place of the old in every prompt and in the text box, keeping what the person typed. copy_text(text)
    puts text on the clipboard and answers (whether that worked, a hint to show with it or None);
    on_copied(title) is told after each copy. warning() says why the picked connection may not be the one the
    prompts' commands reach (or None); it is shown above the feedback, and Copy asks first while it holds.
    """

    def __init__(self, parent, lang: str, doc: dict, phrase: Callable[[], str],
                 copy_text: Callable[[str], Tuple[bool, Optional[Msg]]], on_copied: Callable[[str], None],
                 warning: Optional[Callable[[], Optional[Msg]]] = None):
        self.lang = lang
        self._phrase, self._copy_text, self._on_copied = phrase, copy_text, on_copied
        self._warning = warning or (lambda: None)
        self.titles = [s["title"] for s in doc["starters"]]
        self.templates = [s["prompt"] for s in doc["starters"]]
        self.phrase = phrase()
        self.prompts = [starters.fill(p, self.phrase) for p in self.templates]
        self.shown = -1
        top = self.top = tk.Toplevel(parent)
        top.title(self.t("starters.title"))
        top.minsize(560, 480)
        body = ttk.Frame(top, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(3, weight=3)
        body.rowconfigure(6, weight=2)
        self._box(body, 0, doc["intro"], height=6)

        head = ttk.Frame(body)
        head.grid(row=1, column=0, sticky="ew", pady=(8, 4))
        ttk.Label(head, text=self.t("starters.pick")).pack(side="left")
        self.copy_button = ttk.Button(head, text=self.t("starters.copy"), command=self.copy)
        self.copy_button.pack(side="right")
        self.reset_button = ttk.Button(head, text=self.t("starters.reset"), command=self.reset)
        self.reset_button.pack(side="right", padx=(0, 6))
        self.picker = ttk.Combobox(body, state="readonly", values=self.titles, height=len(self.titles))
        self.picker.grid(row=2, column=0, sticky="ew")
        self.picker.bind("<<ComboboxSelected>>", self._on_select)
        self.text_box = self._box(body, 3, "", height=14, editable=True)

        status = ttk.Frame(body)
        status.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        self.warning = tk.StringVar(top)
        self.warning_label = ttk.Label(status, textvariable=self.warning, foreground=WARN_COLOR, wraplength=WRAP,
                                       justify="left")
        self.feedback = tk.StringVar(top)
        ttk.Label(status, textvariable=self.feedback, wraplength=WRAP, justify="left").grid(row=1, column=0,
                                                                                          sticky="w")
        ttk.Label(body, text=self.t("starters.tips_title")).grid(row=5, column=0, sticky="w", pady=(8, 4))
        self._box(body, 6, "\n\n".join(doc["tips"]), height=9)
        ttk.Button(body, text=self.t("gui.close"), command=self.close).grid(row=7, column=0, sticky="e",
                                                                            pady=(10, 0))
        top.protocol("WM_DELETE_WINDOW", self.close)
        self.picker.current(0)
        self._on_select()

    def t(self, code: str) -> str:
        return render(Msg(code), self.lang)

    @staticmethod
    def _box(parent, row: int, text: str, height: int, editable: bool = False) -> tk.Text:
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        box = tk.Text(frame, wrap="word", height=height, width=96, font=TEXT_FONT, undo=editable)
        bar = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=bar.set)
        box.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        box.insert("1.0", text)
        if not editable:
            box.configure(state="disabled")          # selectable, not editable
        return box

    def text(self) -> str:
        return self.text_box.get("1.0", "end-1c")

    def _set_text(self, value: str) -> None:
        self.text_box.delete("1.0", "end")
        self.text_box.insert("1.0", value)
        self.text_box.edit_reset()

    def _keep(self) -> None:
        if self.shown >= 0:
            self.prompts[self.shown] = self.text()      # what the person typed stays with its starter

    def _show_warning(self) -> None:
        msg = self._warning()
        self.warning.set(render(msg, self.lang) if msg is not None else "")
        if msg is None:
            self.warning_label.grid_remove()
        else:
            self.warning_label.grid(row=0, column=0, sticky="w", pady=(0, 4))

    def sync(self) -> None:
        self._show_warning()
        now = self._phrase()
        if now == self.phrase:
            return
        self._keep()
        old, self.phrase = self.phrase, now
        self.prompts = [p.replace(old, now) for p in self.prompts]
        if self.shown >= 0:
            self._set_text(self.prompts[self.shown])

    def _on_select(self, _event=None) -> None:
        self.sync()
        self._keep()
        self.shown = self.picker.current()
        self._set_text(self.prompts[self.shown] if self.shown >= 0 else "")
        self.feedback.set("")

    def reset(self) -> None:
        if self.shown < 0:
            return
        self.sync()
        self.prompts[self.shown] = starters.fill(self.templates[self.shown], self.phrase)
        self._set_text(self.prompts[self.shown])
        self.feedback.set(self.t("starters.reset_done"))

    def copy(self) -> bool:
        """Copy the text box; with a connection warning or <...> still unfilled, only after the person says so
        (default no). A no clears the feedback, so an earlier copy's 'copied' does not stay under it."""
        self.sync()
        text = self.text()
        if self.shown < 0 or not text.strip():
            return False
        warning = self._warning()
        if warning is not None and not messagebox.askyesno(
                self.t("starters.default_title"), rendered([warning], self.lang, Msg("starters.copy_anyway")),
                default=messagebox.NO, parent=self.top):
            self.feedback.set("")
            return False
        fields = list(dict.fromkeys(starters.unfilled_placeholders(text)))
        if fields:
            question = Msg("starters.unfilled_confirm", "warn", {"fields": ", ".join(fields)})
            if not messagebox.askyesno(self.t("starters.unfilled_title"), render(question, self.lang),
                                       default=messagebox.NO, parent=self.top):
                self.feedback.set("")
                return False
        ok, hint = self._copy_text(text)
        if not ok:
            self.feedback.set(self.t("starters.clipboard_busy"))
            return False
        done = Msg("starters.copied_unfilled" if fields else "starters.copied")
        self.feedback.set(rendered([done] if hint is None else [done, hint], self.lang))
        self._on_copied(self.titles[self.shown])
        return True

    def alive(self) -> bool:
        try:
            return bool(self.top.winfo_exists())
        except tk.TclError:
            return False

    def show(self) -> None:
        self.top.deiconify()
        self.top.lift()
        self.top.focus_set()

    def close(self) -> None:
        try:
            self.top.destroy()
        except tk.TclError:
            pass
