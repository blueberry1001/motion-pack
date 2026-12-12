"""Tk dialog for explicitly fetching permitted numeric motion data."""
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import ttk

from site_import import is_reference_page


def run_request(queue, cancelled, function, args, kwargs):
    # Keep Tk objects and callbacks on the main thread.
    import url_fetch

    def fetch(url):
        if cancelled.is_set():
            raise ValueError("取得をキャンセルしました。")
        return url_fetch.fetch(url)

    try:
        result = function(*args, fetcher=fetch, **kwargs)
    except Exception as exc:
        queue.put((False, str(exc)))
    else:
        queue.put((True, result))


class SiteImportDialog:
    def __init__(self, parent, apply, css_duration="1000"):
        self.apply = apply
        self.catalog = None
        self.busy = False
        self.poll_job = None
        self.cancelled = Event()
        win = self.window = tk.Toplevel(parent)
        win.title("URLからモーションを追加")
        win.transient(parent)
        win.columnconfigure(0, weight=1)
        win.rowconfigure(0, weight=1)
        panel = ttk.Frame(win, padding=14)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(6, weight=1)
        ttk.Label(panel, text="配布ページ・素材のURL").grid(row=0, sticky="w")
        self.url = tk.StringVar(win)
        self.address = ttk.Entry(panel, textvariable=self.url, width=60)
        self.address.grid(row=1, sticky="ew", pady=(3, 7))
        self.hint = tk.StringVar(win)
        ttk.Label(panel, wraplength=475, textvariable=self.hint).grid(row=2, sticky="w")
        self.authorized = tk.BooleanVar(win)
        self.permission = ttk.Checkbutton(panel, text="素材の取得と変換が許可されていることを確認しました",
                                          variable=self.authorized)
        self.permission.grid(row=3, sticky="w", pady=7)
        options = ttk.Frame(panel)
        options.grid(row=4, sticky="ew")
        ttk.Label(options, text="CSS の長さ (ms)").pack(side="left")
        self.duration = tk.StringVar(win, css_duration)
        self.duration_entry = ttk.Entry(options, textvariable=self.duration, width=10)
        self.duration_entry.pack(side="left", padx=6)
        self.discover_button = ttk.Button(options, text="候補を取得", command=self.discover)
        self.discover_button.pack(side="right")
        ttk.Label(panel, text="追加するモーション（Ctrl・Shiftで複数選択）").grid(row=5, sticky="w", pady=(12, 3))
        listing = ttk.Frame(panel)
        listing.grid(row=6, sticky="nsew")
        self.entries = ttk.Treeview(listing, columns=("name", "id"), show="headings", height=7)
        for col, label in (("name", "モーション名"), ("id", "ID")):
            self.entries.heading(col, text=label, anchor="w")
            self.entries.column(col, width=190)
        scroll = ttk.Scrollbar(listing, command=self.entries.yview)
        self.entries.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.entries.pack(fill="both", expand=True)
        self.entries.bind("<<TreeviewSelect>>", self.controls)
        self.status = tk.StringVar(win)
        ttk.Label(panel, textvariable=self.status, wraplength=475).grid(row=8, sticky="w", pady=6)
        actions = ttk.Frame(panel)
        actions.grid(row=9, sticky="e")
        self.cancel_button = ttk.Button(actions, text="閉じる", command=self.close)
        self.cancel_button.pack(side="left", padx=(0, 5))
        self.import_button = ttk.Button(actions, text="選択分を追加", command=self.fetch_selected)
        self.import_button.pack(side="left")
        self.url.trace_add("write", self.address_changed)
        self.duration.trace_add("write", self.invalidate)
        self.authorized.trace_add("write", self.invalidate)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())
        win.bind("<Destroy>", self.destroyed)
        win.grab_set()
        self.address.focus_set()
        self.address_changed()

    def address_changed(self, *_):
        reference = is_reference_page(self.url.get().strip())
        self.hint.set("このサイトから取り込める回転は2種類です。個別に選ぶには、サイトの「リンクをコピー」を使います。"
                      if reference else "モーションリファレンスのトップURLを貼ってください。他の配布元の対応ページや、JSON・CSSのURLも使えます。")
        self.authorized.set(False)

    def invalidate(self, *_):
        self.catalog = None
        self.entries.delete(*self.entries.get_children())
        self.status.set("")
        self.controls()

    def controls(self, *_):
        for widget in (self.address, self.permission, self.duration_entry):
            widget.state(["disabled"] if self.busy else ["!disabled"])
        can_fetch = not self.busy and self.authorized.get() and self.url.get().strip()
        self.discover_button.state(["!disabled"] if can_fetch else ["disabled"])
        self.import_button.state(["!disabled"] if can_fetch and self.catalog and self.entries.selection() else ["disabled"])

    def discover(self):
        from site_import import discover
        if self.busy or not self.authorized.get():
            return
        try:
            duration = float(self.duration.get())
            if not 1 <= duration <= 3600000:
                raise ValueError
        except ValueError:
            self.status.set("CSS の長さには 1〜3600000 ms の数値を指定してください。")
            return
        self.invalidate()
        self.start("候補を取得しています…", self.show_candidates, discover,
                   (self.url.get().strip(),), {"authorized": True, "css_duration_ms": duration})

    def show_candidates(self, catalog):
        for entry in catalog.entries:
            self.entries.insert("", "end", iid=entry.id, values=(entry.name, entry.id))
        self.catalog = catalog
        self.status.set(f"{len(catalog.entries)}件見つかりました。使うモーションを選んで「選択分を追加」を押してください。")

    def fetch_selected(self):
        from site_import import load_selected
        ids = self.entries.selection()
        if self.busy or not self.authorized.get() or self.catalog is None or not ids:
            return
        self.start("選択した素材を取得しています…", self.finish, load_selected, (self.catalog, list(ids)), {})

    def finish(self, motions):
        self.apply(motions)
        self.close()

    def start(self, message, receive, function, args, kwargs):
        queue = Queue()
        self.busy = True
        self.status.set(message)
        self.controls()
        Thread(target=run_request, args=(queue, self.cancelled, function, args, kwargs), daemon=True).start()

        def poll():
            self.poll_job = None
            try:
                ok, value = queue.get_nowait()
            except Empty:
                self.poll_job = self.window.after(40, poll)
                return
            self.busy = False
            if ok:
                try:
                    receive(value)
                except ValueError as exc:
                    self.status.set(str(exc))
            else:
                self.status.set(value)
            if self.window.winfo_exists():
                self.controls()
        self.poll_job = self.window.after(40, poll)

    def destroyed(self, event):
        if event.widget is not self.window:
            return
        self.cancelled.set()
        if self.poll_job is not None:
            self.window.after_cancel(self.poll_job)
            self.poll_job = None

    def close(self):
        self.window.destroy()
