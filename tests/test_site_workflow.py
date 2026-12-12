"""Use the actual URL picker, preview and export controls with the self-authored site."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    tk = None


SITE = Path(__file__).resolve().parents[1] / "examples/site"
BASE = "https://studio.example.org/"
LUA = next((binary for name in ("lua5.1", "luajit", "lua", "texlua")
            if (binary := shutil.which(name))), None)


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipUnless(tk, "Tk required")
class SiteWorkflowTests(unittest.TestCase):
    def test_homepage_to_preview_lua_and_offline_reopen(self):
        from motionpack_gui import MotionPackWindow
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        app = MotionPackWindow(root)
        resources = {BASE: SITE / "index.html", BASE + "catalog.json": SITE / "catalog.json",
                     BASE + "paper-slide.css": SITE / "paper-slide.css"}
        requests = []

        def fetch(url):
            requests.append(url)
            return resources[url].read_bytes()

        def settle(dialog):
            deadline = time.monotonic() + 5
            while dialog.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(.005)
            self.assertFalse(dialog.busy, dialog.status.get())
            root.update()

        with tempfile.TemporaryDirectory() as temporary, patch("url_fetch.fetch", side_effect=fetch):
            work = Path(temporary)
            app.site_button.invoke()
            dialog = app.site_dialog
            dialog.address.insert(0, BASE)
            dialog.permission.invoke()
            self.assertEqual(requests, [])
            dialog.discover_button.invoke()
            settle(dialog)
            self.assertEqual(dialog.entries.get_children(), ("paper-slide", "stamp-turn"), dialog.status.get())
            self.assertEqual(requests, [BASE, BASE + "catalog.json"])
            dialog.entries.selection_set("paper-slide")
            root.update()
            dialog.import_button.invoke()
            settle(dialog)
            self.assertEqual(app.motions.get_children(), ("paper-slide",))

            app.preview_button.invoke()
            root.update()
            preview, = (w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            controls = list(descendants(preview))
            slider, = (w for w in controls if isinstance(w, ttk.Scale))
            slider.set(50)
            root.update()
            labels = "\n".join(w.cget("text") for w in controls if isinstance(w, ttk.Label))
            self.assertIn("X -16 px", labels)
            self.assertIn("Y 8 px", labels)
            self.assertIn("不透明度 62.5%", labels)
            preview.destroy()

            effect, saved, rebuilt = work / "Paper.anm2", work / "Paper.zip", work / "Rebuilt.anm2"
            with patch("motionpack_gui.filedialog.asksaveasfilename",
                       side_effect=[str(effect), str(saved), str(rebuilt)]):
                app.save_button.invoke()
                app.export_menu.invoke(1)
                with patch("motionpack_gui.filedialog.askopenfilenames", return_value=(str(saved),)):
                    app.pick_button.invoke()
                root.update()
                self.assertEqual(app.motions.get_children(), ("paper-slide",))
                app.save_button.invoke()
            self.assertEqual(effect.read_bytes(), rebuilt.read_bytes())
            self.assertEqual(requests, [BASE, BASE + "catalog.json", BASE + "paper-slide.css"])

            with self.subTest("Actual generated effect in Lua"):
                if not LUA:
                    self.skipTest("Lua interpreter required")
                header = next(line for line in effect.read_text(encoding="utf-8").splitlines()
                              if line.startswith("--select@preset:"))
                preset = header.rsplit("=", 1)[1]
                probe = work / "render.lua"
                probe.write_text("""
local render = assert(loadfile(arg[1]))
preset, speed, delay, stagger, playback = tonumber(arg[2]), 100, 0, 0, 0
for _, frame in ipairs({60, 0, 30, 15}) do
    obj = {frame=frame, time=frame/60, framerate=60, index=0, ox=0, oy=0, rz=0, sx=1, sy=1, alpha=1}
    render()
    print(obj.ox, obj.oy, obj.alpha)
end
""", encoding="ascii")
                result = subprocess.run([LUA, probe, effect, preset], capture_output=True,
                                        text=True, check=True, timeout=10)
                poses = [list(map(float, row.split())) for row in result.stdout.splitlines()]
                self.assertEqual(poses, [[0, 0, 1], [-32, 16, .25], [-16, 8, .625], [-24, 12, .4375]])
