"""Offline numeric keyframe editor for a copy of a validated MotionPack selection."""

import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from editpack import EditablePack, key_offset, shift_delta
from gui_preview import open_preview
from motionpack import compile_pack, write_native, write_output
from portable import write_portable


CHANNEL_NAMES = {
    "x": "X 移動 (px)", "y": "Y 移動 (px)", "rotation": "回転 (度)",
    "scale": "全体の倍率", "scaleX": "横の倍率", "scaleY": "縦の倍率", "opacity": "不透明度",
}
EASINGS = ("linear", "ease", "ease-in", "ease-out", "ease-in-out", "step-start", "step-end",
          "steps(4, jump-end)", "cubic-bezier(0.25, 0.1, 0.25, 1)", "linear(0, 1)")
HOLD_DRAFT = "編集中の欄があります。「尺を適用」「キーを適用」または「入力を戻す」を選んでください。"


def number(text, label):
    try:
        value = float(text)
        if not math.isfinite(value):
            raise ValueError
    except ValueError:
        raise ValueError(f"{label}には有限の数値を入力してください。") from None
    return int(value) if value.is_integer() else value


def elapsed_text(offset, duration_ms):
    return f"{offset * duration_ms:.10g}"


def curve_text(point):
    if len(point) == 2:
        return ""
    return point[2] if isinstance(point[2], str) else json.dumps(point[2], separators=(",", ":"))


class BatchShift:
    """Select only interior keys in one motion, then commit one signed offset."""

    def __init__(self, editor, native):
        self.editor = editor
        self.native = native
        self.window = tk.Toplevel(editor.window)
        self.window.title(f"{native['name']} · 中間キーをまとめて移動")
        self.window.transient(editor.window)
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        panel = ttk.Frame(self.window, padding=12)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ttk.Label(panel, text="移動する中間キーを選択（Ctrl / Shift で複数選択）").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.keys = ttk.Treeview(panel, columns=("track", "offset", "ms", "value"),
                                 show="headings", selectmode="extended", height=9)
        for col, title, width in (("track", "トラック", 130), ("offset", "時刻 (0〜1)", 85),
                                  ("ms", "経過 (ms)", 90), ("value", "値", 80)):
            self.keys.heading(col, text=title, anchor="w")
            self.keys.column(col, width=width, minwidth=65, anchor="w")
        self.keys.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.keys.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.keys.configure(yscrollcommand=scrollbar.set)
        rows = [(point[0], channel, index, point[1]) for channel, points in native["tracks"].items()
                for index, point in enumerate(points[1:-1], start=1)]
        self.targets = {}
        for offset, channel, index, value in sorted(rows):
            row = self.keys.insert("", "end", values=(
                CHANNEL_NAMES[channel], offset, elapsed_text(offset, native["durationMs"]), value))
            self.targets[row] = (channel, index)
        self.keys.bind("<<TreeviewSelect>>", self.selection_changed)
        self.keys.bind("<Control-a>", self.select_all)
        self.keys.bind("<Command-a>", self.select_all)

        field = ttk.Frame(panel)
        field.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Label(field, text="移動量").pack(side="left")
        self.delta = tk.StringVar(self.window, value="+1f@30")
        ttk.Entry(field, textvariable=self.delta, width=16).pack(side="left", padx=6)
        ttk.Label(field, text="例　+3f@30　-50ms　+5%").pack(side="left")
        self.status = tk.StringVar(self.window)
        ttk.Label(panel, textvariable=self.status, wraplength=420).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        buttons = ttk.Frame(panel)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(8, 0))
        self.cancel_button = ttk.Button(buttons, text="キャンセル", command=self.cancel)
        self.cancel_button.pack(side="left", padx=6)
        self.apply_button = ttk.Button(buttons, text="選んだキーを移動", command=self.apply)
        self.apply_button.pack(side="left")
        self.selection_changed()
        self.window.grab_set()
        self.keys.focus_set()

    def select_all(self, _event):
        self.keys.selection_set(self.keys.get_children())
        return "break"

    def selection_changed(self, _event=None):
        count = len(self.keys.selection())
        self.apply_button.state(["!disabled"] if count else ["disabled"])
        self.status.set(f"{count} 個の中間キーを選択")

    def cancel(self):
        self.editor.batch = None
        self.window.destroy()

    def apply(self):
        targets = [self.targets[row] for row in self.keys.selection()]
        try:
            delta = shift_delta(self.delta.get(), self.native["durationMs"], self.editor.duration.get())
            if delta == 0:
                raise ValueError("移動量に 0 以外の値を入力してください。")
            self.editor.pack.shift_keys(self.native["id"], targets, delta)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        self.editor.reload(self.editor.key_index or 0)
        self.editor.status.set(f"{len(targets)} 個の中間キーを {self.delta.get().strip()} 移動しました。")
        self.cancel()


class KeyframeEditor:
    def __init__(self, parent, motions, active_id=None, source_paths=()):
        self.pack = EditablePack(motions)
        self.source_paths = {Path(path).resolve() for path in source_paths}
        self.index = next((i for i, m in enumerate(self.pack.motions) if m.id == active_id), 0)
        self.channel = next(iter(self.pack.native(self.index)["tracks"]))
        self.key_index = 0
        self.adding = False
        self.batch = None
        self.window = tk.Toplevel(parent)
        self.window.title("キーフレーム編集 · MotionPack")
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        panel = ttk.Frame(self.window, padding=12)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)

        head = ttk.Frame(panel)
        head.grid(sticky="ew", pady=(0, 6))
        head.columnconfigure(1, weight=1)
        ttk.Label(head, text="モーション").grid(row=0, column=0, sticky="w")
        self.motion_choice = ttk.Combobox(head, values=[m.name for m in self.pack.motions],
                                          state="readonly", width=18)
        self.motion_choice.grid(row=0, column=1, sticky="ew", padx=(6, 12))
        self.motion_choice.bind("<<ComboboxSelected>>", self.select_motion)
        ttk.Label(head, text="尺 (ms)").grid(row=0, column=2)
        self.duration = tk.StringVar(self.window)
        self.duration_entry = ttk.Entry(head, textvariable=self.duration, width=9)
        self.duration_entry.grid(row=0, column=3, padx=5)
        self.duration_button = ttk.Button(head, text="尺を適用", command=self.apply_duration)
        self.duration_button.grid(row=0, column=4)

        toolbar = ttk.Frame(panel)
        toolbar.grid(row=1, column=0, sticky="ew", pady=(2, 6))
        ttk.Label(toolbar, text="トラック").grid(row=0, column=0)
        self.channel_choice = ttk.Combobox(toolbar, state="readonly", width=15,
                                           values=list(CHANNEL_NAMES.values()))
        self.channel_choice.grid(row=0, column=1, padx=(6, 12))
        self.channel_choice.bind("<<ComboboxSelected>>", self.select_channel)
        self.add_track_button = ttk.Button(toolbar, text="トラックを追加", command=self.add_track)
        self.add_track_button.grid(row=0, column=2)
        self.remove_track_button = ttk.Button(toolbar, text="トラックを削除", command=self.remove_track)
        self.remove_track_button.grid(row=0, column=3, padx=(5, 0))

        self.batch_button = ttk.Button(toolbar, text="まとめて移動…", command=self.open_batch)
        self.batch_button.grid(row=0, column=4, padx=(8, 0))

        listing = ttk.Frame(panel)
        listing.grid(row=2, column=0, sticky="nsew")
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(0, weight=1)
        self.keys = ttk.Treeview(listing, columns=("time", "elapsed", "value", "curve"), show="headings",
                                 selectmode="browse", height=7)
        for col, title, width in [("time", "時刻 (0〜1)", 90), ("elapsed", "経過 (ms)", 90), ("value", "値", 85),
                                  ("curve", "次のキーまでの補間", 245)]:
            self.keys.heading(col, text=title, anchor="w")
            self.keys.column(col, width=width, minwidth=60, stretch=(col == "curve"))
        self.keys.grid(sticky="nsew")
        self.keys.bind("<<TreeviewSelect>>", self.select_key)
        scrollbar = ttk.Scrollbar(listing, command=self.keys.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.keys.configure(yscrollcommand=scrollbar.set)

        form = ttk.Frame(panel)
        form.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        form.columnconfigure(2, weight=1)
        self.offset = tk.StringVar(self.window)
        self.value = tk.StringVar(self.window)
        self.easing = tk.StringVar(self.window)
        self.offset_entry = ttk.Entry(form, textvariable=self.offset, width=12)
        self.value_entry = ttk.Entry(form, textvariable=self.value, width=14)
        self.easing_entry = ttk.Combobox(form, textvariable=self.easing, values=EASINGS, width=28)
        for col, (label, widget) in enumerate([
            ("時刻", self.offset_entry), ("値", self.value_entry),
            ("補間式（空欄は linear）", self.easing_entry),
        ]):
            ttk.Label(form, text=label).grid(row=0, column=col, sticky="w")
            widget.grid(row=1, column=col, sticky="ew", padx=(0, 5 if col < 2 else 0))

        ttk.Label(form, text="時刻の例　0.25　／　25%　／　250ms　／　15f@30　／　15f@30000/1001").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(3, 0)
        )

        operations = ttk.Frame(panel)
        operations.grid(row=4, column=0, sticky="w", pady=(6, 4))
        self.apply_button = ttk.Button(operations, text="キーを適用", command=self.apply_key)
        self.new_button = ttk.Button(operations, text="中間キーを追加…", command=self.new_key)
        self.delete_button = ttk.Button(operations, text="選択キーを削除", command=self.delete_key)
        self.reset_button = ttk.Button(operations, text="入力を戻す", command=self.reset_inputs)
        for i, widget in enumerate((self.apply_button, self.new_button, self.delete_button, self.reset_button)):
            widget.grid(row=0, column=i, padx=(0, 5))

        self.status = tk.StringVar(self.window, value="元データから作ったコピーを編集します。")
        ttk.Label(panel, textvariable=self.status, wraplength=530).grid(row=5, column=0, sticky="w", pady=5)
        actions = ttk.Frame(panel)
        actions.grid(row=6, column=0, sticky="ew")
        actions.columnconfigure(2, weight=1)
        self.undo_button = ttk.Button(actions, text="元に戻す", command=self.undo)
        self.preview_button = ttk.Button(actions, text="プレビュー", command=self.preview)
        self.json_button = ttk.Button(actions, text="JSON を保存…", command=lambda: self.save(".json"))
        self.zip_button = ttk.Button(actions, text="編集版をZIP保存…", command=lambda: self.save(".zip"))
        self.export_button = ttk.Button(actions, text=".anm2 を書き出す…", command=lambda: self.save(".anm2"))
        for col, widget in ((0, self.undo_button), (1, self.preview_button),
                            (2, self.zip_button), (3, self.json_button), (4, self.export_button)):
            widget.grid(row=0, column=col, padx=(0, 4))
        self.reload()
        self.window.minsize(530, 380)

    def open_batch(self):
        if self.batch is not None:
            self.batch.window.lift()
        elif self.ready():
            self.batch = BatchShift(self, self.pack.native(self.index))

    def points(self):
        return self.pack.native(self.index)["tracks"].get(self.channel, [])

    def key_fields(self):
        return self.offset.get(), self.value.get(), self.easing.get()

    def pending(self):
        return self.adding or self.key_fields() != self.original_key or self.duration.get() != self.original_duration

    def ready(self):
        if self.batch is not None:
            self.batch.window.lift()
            self.status.set("「まとめて移動」を適用するか、キャンセルしてください。")
            return False
        if self.pending():
            self.status.set(HOLD_DRAFT)
            return False
        return True

    def state(self):
        self.undo_button.state(["!disabled"] if self.pack.can_undo else ["disabled"])
        mark = " *" if self.pack.dirty else ""
        self.window.title(f"キーフレーム編集{mark} · MotionPack")

    def reload(self, key_index=0):
        native = self.pack.native(self.index)
        self.motion_choice.current(self.index)
        self.channel_choice.set(CHANNEL_NAMES[self.channel])
        has_middle = any(len(points) > 2 for points in native["tracks"].values())
        self.batch_button.state(["!disabled"] if has_middle else ["disabled"])
        self.original_duration = str(native["durationMs"])
        self.duration.set(self.original_duration)
        points = self.points()
        self.keys.delete(*self.keys.get_children())
        for i, point in enumerate(points):
            values = (point[0], elapsed_text(point[0], native["durationMs"]), point[1], curve_text(point) or "linear")
            self.keys.insert("", "end", iid=str(i), values=values)
        self.add_track_button.state(["disabled"] if points else ["!disabled"])
        self.remove_track_button.state(["!disabled"] if points and len(native["tracks"]) > 1 else ["disabled"])
        self.new_button.state(["!disabled"] if points else ["disabled"])
        self.show_point(min(key_index, len(points)-1) if points else None)
        self.state()

    def show_point(self, i, new_point=None):
        points = self.points()
        self.key_index = i
        self.adding = new_point is not None
        if i is None:
            self.keys.selection_remove(self.keys.selection())
        else:
            self.keys.selection_set(str(i))
            self.keys.see(str(i))
        point = new_point if self.adding else points[i] if i is not None else None
        fields = (str(point[0]), str(point[1]), curve_text(point)) if point else ("", "", "")
        self.offset.set(fields[0])
        self.value.set(fields[1])
        self.easing.set(fields[2])
        self.original_key = fields
        movable = self.adding or (i is not None and 0 < i < len(points)-1)
        self.offset_entry.state(["!disabled"] if movable else ["disabled"])
        self.value_entry.state(["!disabled"] if point else ["disabled"])
        self.easing_entry.state(["!disabled"] if point else ["disabled"])
        self.apply_button.state(["!disabled"] if point else ["disabled"])
        self.delete_button.state(["!disabled"] if i is not None and movable else ["disabled"])

    def select_motion(self, _event=None):
        chosen = self.motion_choice.current()
        if chosen == self.index:
            return
        if not self.ready():
            self.motion_choice.current(self.index)
            return
        self.index = chosen
        self.channel = next(iter(self.pack.native(chosen)["tracks"]))
        self.reload()

    def select_channel(self, _event=None):
        channel = list(CHANNEL_NAMES)[self.channel_choice.current()]
        if channel == self.channel:
            return
        if not self.ready():
            self.channel_choice.set(CHANNEL_NAMES[self.channel])
            return
        self.channel = channel
        self.reload()
        if not self.points():
            self.status.set("未追加のトラックです。「トラックを追加」で始点と終点を作成できます。")

    def select_key(self, _event=None):
        chosen = self.keys.selection()
        if not chosen or int(chosen[0]) == self.key_index:
            return
        if not self.ready():
            if self.key_index is None:
                self.keys.selection_remove(chosen)
            else:
                self.keys.selection_set(str(self.key_index))
            return
        self.show_point(int(chosen[0]))

    def reset_inputs(self):
        self.reload(self.key_index if self.key_index is not None else 0)
        self.status.set("入力欄を適用済みの値に戻しました。")

    def apply_duration(self):
        try:
            self.pack.set_duration(self.index, number(self.duration.get(), "尺"))
        except ValueError as error:
            self.status.set(str(error))
            return
        applied = self.pack.native(self.index)["durationMs"]
        self.original_duration = str(applied)
        self.duration.set(self.original_duration)
        for i, point in enumerate(self.points()):
            self.keys.set(str(i), "elapsed", elapsed_text(point[0], applied))
        self.state()
        self.status.set("尺を適用しました。")

    def new_key(self):
        if not self.ready():
            return
        points = self.points()
        i = min(self.key_index or 0, len(points)-2)
        a, b = points[i], points[i+1]
        self.show_point(None, [(a[0]+b[0])/2, (a[1]+b[1])/2])
        self.status.set("新しい中間キーの時刻・値・補間を入力し、「キーを適用」を押してください。")

    def apply_key(self):
        try:
            applied_ms = self.pack.native(self.index)["durationMs"]
            point = [key_offset(self.offset.get(), applied_ms, self.duration.get()),
                     number(self.value.get(), "値")]
            curve = self.easing.get().strip()
            if curve:
                point.append(json.loads(curve) if curve.startswith("[") else curve)
            self.pack.set_key(self.index, self.channel, self.key_index, point)
        except json.JSONDecodeError as error:
            self.status.set(f"補間のベジェ配列を確認してください（{error.colno} 列目）。")
            return
        except (ValueError, RecursionError) as error:
            self.status.set(str(error))
            return
        draft_duration = self.duration.get()
        self.reload(next(i for i, saved in enumerate(self.points()) if saved[0] == point[0]))
        self.duration.set(draft_duration)
        self.status.set("キーを適用しました。")

    def delete_key(self):
        if self.ready():
            self.pack.remove_key(self.index, self.channel, self.key_index)
            self.reload(max(0, self.key_index-1))
            self.status.set("中間キーを削除しました。")

    def add_track(self):
        if self.ready():
            try:
                self.pack.add_track(self.index, self.channel)
                self.reload()
                self.status.set("トラックを追加しました。")
            except ValueError as error:
                self.status.set(str(error))

    def remove_track(self):
        if self.ready() and messagebox.askyesno(
            "トラックを削除", f"{CHANNEL_NAMES[self.channel]} のキーをすべて削除しますか？",
            parent=self.window, default="no",
        ):
            self.pack.remove_track(self.index, self.channel)
            self.reload()
            self.status.set("トラックを削除しました。")

    def undo(self):
        if self.ready() and self.pack.undo():
            self.reload()
            self.status.set("直前の編集を元に戻しました。")

    def preview(self):
        if self.ready():
            open_preview(self.window, self.pack.motions[self.index])

    def save(self, suffix):
        if not self.ready():
            return
        output = filedialog.asksaveasfilename(
            parent=self.window, title="編集済みパックの保存先", initialfile="EditedMotionPack" + suffix,
            defaultextension=suffix, filetypes=[("MotionPack", "*" + suffix)], confirmoverwrite=False,
        )
        if not output:
            return
        path = Path(output)
        try:
            if path.resolve() in self.source_paths:
                raise ValueError("入力に使用したファイルです。別の保存先を選んでください。")
            force = path.exists()
            if force and not messagebox.askyesno("上書き確認", f"上書きしますか？\n{path}",
                                                  default="no", parent=self.window):
                return
            if suffix == ".json":
                write_native(path, self.pack.motions, force=force)
            elif suffix == ".zip":
                write_portable(path, self.pack.motions, force=force)
            else:
                write_output(path, compile_pack(self.pack.motions), force)
            if suffix in (".json", ".zip"):
                # Both outputs contain the complete editable pack.
                self.pack.mark_saved()
        except (OSError, ValueError) as error:
            self.status.set(str(error))
            return
        self.state()
        self.status.set(f"保存しました　{path}")

    def close(self):
        if self.batch is not None:
            self.ready()
            return
        if (self.pending() or self.pack.dirty) and not messagebox.askyesno(
            "編集を終了", "未保存の編集・未適用の入力を破棄して閉じますか？",
            default="no", parent=self.window,
        ):
            return
        self.window.destroy()


def open_editor(parent, motions, active_id=None, source_paths=()):
    return KeyframeEditor(parent, motions, active_id, source_paths)
