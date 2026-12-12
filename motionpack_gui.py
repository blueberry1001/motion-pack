"""Local Tk front end for the MotionPack compiler."""

from pathlib import Path
import unicodedata
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from keyframe_editor import CHANNEL_NAMES
from motionpack import compile_pack, load_pack, validate_motions, write_native, write_output


def search_text(text):
    return unicodedata.normalize("NFKC", text).casefold()


def matches(motion, terms):
    fields = [motion.id, motion.name, *motion.tracks, *(CHANNEL_NAMES[t] for t in motion.tracks)]
    haystack = search_text(" ".join(fields))
    return all(term in haystack for term in terms)


class MotionPackWindow:
    def __init__(self, root):
        self.root = root
        self.editors = []
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.site_dialog = None
        self.site_motions = []
        self.sources = ()
        self.loaded = None
        self.visible = []
        self.excluded = set()
        self.last_rows = ()
        self.last_destination = None
        self.refresh_job = None
        root.title("MotionPack · モーションパック生成")
        root.minsize(480, 340)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        panel = ttk.Frame(root, padding=16)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        toolbar = ttk.Frame(panel)
        toolbar.grid(row=0, column=0, sticky="w")
        self.pick_button = ttk.Button(toolbar, text="素材を開く…", command=self.pick_inputs)
        self.pick_button.grid(row=0, column=0)
        self.add_button = ttk.Button(toolbar, text="ファイルを追加…",
                                     command=lambda: self.pick_inputs(append=True), state="disabled")
        self.add_button.grid(row=0, column=1, padx=(8, 0))
        self.site_button = ttk.Button(toolbar, text="URLから追加…", command=self.open_site)
        self.site_button.grid(row=0, column=2, padx=(8, 0))
        settings = ttk.Frame(panel)
        settings.grid(row=4, column=0, sticky="w", pady=(12, 0))
        ttk.Label(settings, text="CSS の長さ (ms)").grid(row=0, column=0, sticky="w")
        self.css_duration = tk.StringVar(value="1000")
        self.duration_entry = ttk.Entry(settings, width=10, textvariable=self.css_duration)
        self.duration_entry.grid(row=0, column=1, padx=(8, 0))
        self.css_duration.trace_add("write", self.duration_edited)

        self.summary = tk.StringVar(value="JSON・CSS・持ち運びZIPを選んでください。複数選択できます。")
        ttk.Label(panel, textvariable=self.summary, wraplength=520).grid(
            row=1, column=0, sticky="w", pady=(8, 12)
        )

        listing = ttk.Frame(panel)
        listing.grid(row=2, column=0, sticky="nsew")
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(2, weight=1)
        search_bar = ttk.Frame(listing)
        search_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        search_bar.columnconfigure(1, weight=1)
        ttk.Label(search_bar, text="検索（名前・ID・トラック）").grid(row=0, column=0, sticky="w")
        self.query = tk.StringVar(root)
        self.search_entry = ttk.Entry(search_bar, textvariable=self.query)
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.reset_query = ttk.Button(search_bar, text="検索を消去", command=lambda: self.query.set(""),
                                      state="disabled")
        self.reset_query.grid(row=0, column=2)
        selection_bar = ttk.Frame(listing)
        selection_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        selection_bar.columnconfigure(0, weight=1)
        self.selection_count = tk.StringVar(value="保存対象　0 / 0 件")
        ttk.Label(selection_bar, textvariable=self.selection_count).grid(row=0, column=0, sticky="w")
        self.all_button = ttk.Button(selection_bar, text="表示分を選択", state="disabled",
                                     command=lambda: self.motions.selection_set(self.motions.get_children()))
        self.all_button.grid(row=0, column=1)
        self.clear_button = ttk.Button(selection_bar, text="表示分を解除", state="disabled",
                                       command=lambda: self.motions.selection_remove(self.motions.selection()))
        self.clear_button.grid(row=0, column=2, padx=(6, 0))
        self.motions = ttk.Treeview(listing, columns=("name", "duration"), show="headings",
                                    selectmode="extended", height=10)
        self.motions.heading("name", text="モーション名", anchor="w")
        self.motions.column("name", width=310, minwidth=120, stretch=True)
        self.motions.heading("duration", text="長さ (ms)", anchor="e")
        self.motions.column("duration", width=100, anchor="e", stretch=False)
        self.motions.grid(row=2, column=0, sticky="nsew")
        self.motions.bind("<<TreeviewSelect>>", self.selection_changed)
        scroll = ttk.Scrollbar(listing, orient="vertical", command=self.motions.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        self.motions.configure(yscrollcommand=scroll.set)

        preview_bar = ttk.Frame(panel)
        preview_bar.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        preview_bar.columnconfigure(1, weight=1)
        ttk.Label(preview_bar, text="プレビュー対象").grid(row=0, column=0, sticky="w")
        self.preview_target = ttk.Combobox(preview_bar, state="disabled")
        self.preview_target.grid(row=0, column=1, sticky="ew", padx=8)
        self.preview_button = ttk.Button(preview_bar, text="プレビュー", state="disabled",
                                         command=self.preview)
        self.preview_button.grid(row=0, column=2)
        self.status = tk.StringVar()
        ttk.Label(panel, textvariable=self.status, wraplength=520).grid(
            row=5, column=0, sticky="w", pady=(10, 0)
        )
        actions = ttk.Frame(panel)
        actions.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        actions.columnconfigure(0, weight=1)
        self.edit_button = ttk.Button(actions, text="選択分のキーを編集…", state="disabled",
                                      command=self.edit)
        self.edit_button.grid(row=0, column=0, sticky="w")
        self.save_button = ttk.Button(actions, text=".anm2 を保存…", command=self.save,
                                      state="disabled")
        self.export_button = ttk.Menubutton(actions, text="JSON / ZIP を保存…", state="disabled")
        self.export_menu = tk.Menu(self.export_button, tearoff=False)
        self.export_menu.add_command(label="編集用JSONを保存…", command=lambda: self.save(".json"))
        self.export_menu.add_command(label="一覧の素材をZIP保存…", command=lambda: self.save(".zip"))
        self.export_button.configure(menu=self.export_menu)
        self.export_button.grid(row=0, column=1, sticky="e", padx=(4, 6))
        self.save_button.grid(row=0, column=2, sticky="e")
        self.query.trace_add("write", self.filter_changed)
        self.pick_button.focus_set()

    def pick_inputs(self, append=False):
        selection = filedialog.askopenfilenames(
            parent=self.root, title="モーションの素材を開く",
            filetypes=[("MotionPack 素材", ("*.json", "*.css", "*.zip")),
                       ("持ち運びZIP", "*.zip"), ("JSON", "*.json"), ("CSS", "*.css")],
        )
        if not selection:
            return

        selection = tuple(Path(source) for source in selection)
        paths = tuple(dict.fromkeys((*self.sources, *selection))) if append else selection
        try:
            self.load_selection(paths, preserve=append or set(paths) == set(self.sources),
                                keep_site=append)
        except (ValueError, OSError, RecursionError) as error:
            if self.loaded or self.sources:
                self.status.set("読み込みに失敗しました。操作前の素材と選択を保持しています。")
            else:
                self.status.set("入力を確認して、もう一度ファイルを選んでください。")
            messagebox.showerror("モーションを読み込めません", str(error), parent=self.root)
            return

    def remember_selection(self):
        rows = self.motions.selection()
        visible = self.motions.get_children()
        self.excluded.difference_update(visible)
        self.excluded.update(set(visible).difference(rows))
        return rows

    def filter_changed(self, *_):
        self.remember_selection()
        self.render_rows()

    def render_rows(self, preview_name=None):
        old_preview = self.preview_target.get() if preview_name is None else preview_name
        terms = search_text(self.query.get()).split()
        self.visible = [m for m in self.loaded or () if matches(m, terms)]
        self.motions.delete(*self.motions.get_children())
        for motion in self.visible:
            self.motions.insert("", "end", iid=motion.id, values=(motion.name, str(motion.duration_ms)))
        self.motions.selection_set([m.id for m in self.visible if m.id not in self.excluded])
        names = [m.name for m in self.visible]
        self.preview_target.configure(values=names)
        if names:
            self.preview_target.current(names.index(old_preview) if old_preview in names else 0)
        else:
            self.preview_target.set("")
        self.reset_query.state(["!disabled"] if self.query.get() else ["disabled"])
        self.selection_changed()

    def selection_changed(self, event=None):
        rows = self.remember_selection()
        total = len(self.loaded or ())
        selected = sum(m.id not in self.excluded for m in self.loaded or ())
        visible = len(self.visible)
        self.selection_count.set(f"保存対象　{selected} / {total} 件　表示 {visible} 件")
        for button in (self.save_button, self.edit_button, self.export_button):
            button.state(["!disabled"] if selected else ["disabled"])
        self.all_button.state(["!disabled"] if self.loaded and visible > len(rows) else ["disabled"])
        self.clear_button.state(["!disabled"] if self.loaded and rows else ["disabled"])
        can_preview = bool(self.loaded and self.visible)
        self.preview_target.configure(state="readonly" if can_preview else "disabled")
        self.preview_button.state(["!disabled"] if can_preview else ["disabled"])
        if event and can_preview and rows and rows != self.last_rows:
            active = self.motions.focus()
            if active in rows or len(rows) == 1:
                self.preview_target.current(self.motions.index(active if active in rows else rows[0]))
        self.last_rows = rows

    def selected_motions(self):
        self.remember_selection()
        return [m for m in self.loaded or () if m.id not in self.excluded]

    def edit(self):
        motions = self.selected_motions()
        if not motions:
            return
        from keyframe_editor import open_editor
        index = self.preview_target.current()
        active = self.visible[index].id if index >= 0 else None
        editor = open_editor(self.root, motions, active, source_paths=self.sources)
        self.editors.append(editor)

        def forget(event):
            if event.widget is editor.window:
                self.editors.remove(editor)
                if editor.pack.can_undo:
                    self.status.set("一覧は読み込み元の素材です。編集済みのZIPやJSONは「素材を開く…」から開けます。")
        editor.window.bind("<Destroy>", forget, add="+")

    def close(self):
        for editor in tuple(self.editors):
            if editor.window.winfo_exists():
                editor.close()
                if editor.window.winfo_exists():
                    return
        self.root.destroy()

    def preview(self):
        index = self.preview_target.current()
        if self.loaded and index >= 0:
            from gui_preview import open_preview
            open_preview(self.root, self.visible[index])

    def open_site(self):
        from site_import_gui import SiteImportDialog
        if self.site_dialog is not None and self.site_dialog.window.winfo_exists():
            self.site_dialog.window.lift()
            return
        self.site_dialog = SiteImportDialog(self.root, self.add_site_motions, self.css_duration.get())

    @staticmethod
    def merge_motions(existing, additions):
        return validate_motions((m.id, m.native) for m in [*existing, *additions])

    def add_site_motions(self, additions):
        if self.sources and self.loaded is None:
            raise ValueError("一覧の素材の読み込みを完了してから追加してください。")
        merged = self.merge_motions(self.loaded or (), additions)
        self.display_pack(self.sources, merged, [*self.site_motions, *additions], preserve=True)

    def load_selection(self, paths, preserve=True, keep_site=True):
        ms = 1000
        if any(path.suffix.lower() == ".css" for path in paths):
            try:
                ms = float(self.css_duration.get())
                if not 1 <= ms <= 3600000:
                    raise ValueError
            except ValueError:
                raise ValueError("CSS の長さには 1〜3600000 ms の数値を指定してください。") from None
        problems = []
        motions = load_pack(paths, css_duration_ms=ms, problems=problems)
        if problems:
            distinct = list(dict.fromkeys(problems))
            report = [f"素材に {len(distinct)} 件の問題があります。", *distinct[:5]]
            if len(distinct) > 5:
                report.append(f"ほか {len(distinct) - 5} 件。全件を確認するには CLI の --diagnose を使用してください。")
            raise ValueError("\n".join(report))
        site = self.site_motions if keep_site else []
        if site:
            motions = self.merge_motions(motions, site)
        self.display_pack(paths, motions, site, preserve)

    def display_pack(self, paths, motions, site, preserve):
        self.site_motions = site
        if preserve:
            self.remember_selection()
            self.excluded.intersection_update(m.id for m in motions)
        else:
            self.excluded.clear()
        self.loaded = motions
        if self.refresh_job is not None:
            self.root.after_cancel(self.refresh_job)
            self.refresh_job = None
        self.sources = paths
        names = ", ".join(path.name for path in paths[:2])
        if len(paths) > 2:
            names += f" ほか {len(paths) - 2} 件"
        summary = ([f"{len(paths)} ファイル　{names}"] if paths else [])
        if site:
            summary.append(f"URLから {len(site)} モーション")
        self.summary.set("　＋　".join(summary))
        self.add_button.state(["!disabled"])
        self.render_rows(None if preserve else "")
        self.status.set(f"{len(motions)} モーションを読み込みました。")

    def duration_edited(self, *_):
        if not any(path.suffix.lower() == ".css" for path in self.sources):
            return
        self.loaded = None
        self.selection_changed()
        if self.refresh_job is not None:
            self.root.after_cancel(self.refresh_job)
        self.refresh_job = self.root.after(200, self.refresh_duration)

    def refresh_duration(self):
        self.refresh_job = None
        if not self.sources:
            return
        try:
            self.load_selection(self.sources)
        except (ValueError, OSError, RecursionError) as error:
            self.status.set(str(error))

    def save(self, suffix=".anm2"):
        motions = self.selected_motions()
        if not motions:
            return
        options = {}
        if self.last_destination:
            options["initialdir"] = str(self.last_destination.parent)
        label = {".anm2": "AviUtl2 アニメーション効果", ".json": "編集用JSON", ".zip": "持ち運びZIP"}[suffix]
        filename = filedialog.asksaveasfilename(
            parent=self.root, title=f"{label}を保存", defaultextension=suffix,
            initialfile=(self.last_destination.stem if self.last_destination else "MotionPack") + suffix,
            filetypes=[(label, "*" + suffix)],
            confirmoverwrite=False, **options,
        )
        if not filename:
            return
        output = Path(filename)
        try:
            if any(path.resolve() == output.resolve() for path in self.sources):
                raise ValueError("入力と出力には別のパスを指定してください")
            force = output.exists()
            if force and not messagebox.askyesno(
                "既存のファイルを上書き", f"次のファイルを上書きしますか？\n\n{output}",
                default="no", parent=self.root,
            ):
                return
            if suffix == ".json":
                write_native(output, motions, force=force)
            elif suffix == ".zip":
                from portable import write_portable
                write_portable(output, motions, force=force)
            else:
                write_output(output, compile_pack(motions), force)
        except (ValueError, OSError) as error:
            self.status.set("保存先を確認して、もう一度保存してください。")
            messagebox.showerror("保存できません", str(error), parent=self.root)
            return
        self.last_destination = output
        self.status.set(f"保存しました　{output}")


def main():
    root = tk.Tk()
    MotionPackWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
