"""Show a local 2D preview of a validated motion at its native duration."""
from bisect import bisect_left, bisect_right
from math import cos, hypot, radians, sin
from time import monotonic
from typing import NamedTuple


class Pose(NamedTuple):
    x: float
    y: float
    rotation: float
    sx: float
    sy: float
    opacity: float


def bezier(t, a, b):
    rest = 1 - t
    return 3 * rest * rest * t * a + 3 * rest * t * t * b + t * t * t


def ease(u, curve):
    if curve == 0:
        return u
    if curve == 1:
        return float(u >= 1)
    if len(curve) == 2:  # linear() with normalized stop positions and values
        xs, ys = curve
        i = bisect_right(xs, u) - 1
        if i == len(xs) - 1:
            return ys[-1]
        fraction = (u - xs[i]) / (xs[i + 1] - xs[i])
        return ys[i] + fraction * (ys[i + 1] - ys[i])
    if len(curve) == 3:
        n, offset, jumps = curve
        return min(int(u * n) + offset, jumps) / jumps
    if u <= 0 or u >= 1:
        return u
    low, high = 0, 1
    for _ in range(28):
        mid = (low + high) / 2
        if bezier(mid, curve[0], curve[2]) < u:
            low = mid
        else:
            high = mid
    return bezier((low + high) / 2, curve[1], curve[3])


def track_value(points, t):
    if t >= 1:
        return points[-1][1]
    low, high = 0, len(points) - 1
    while high - low > 1:
        mid = (low + high) // 2
        if points[mid][0] <= t:
            low = mid
        else:
            high = mid
    start, value, curve = points[low]
    end, target, _ = points[high]
    return value + (target - value) * ease((t - start) / (end - start), curve)


def sample_motion(motion, fraction):
    """Return the contribution to an initially neutral object in manual mode."""
    t = min(1, max(0, fraction))
    values = {name: track_value(points, t) for name, points in motion.tracks.items()}
    scale = max(0, values.get("scale", 1))
    return Pose(values.get("x", 0), values.get("y", 0), values.get("rotation", 0),
                scale * max(0, values.get("scaleX", 1)),
                scale * max(0, values.get("scaleY", 1)),
                min(1, max(0, values.get("opacity", 1))))


def track_extent(points, default):
    """Bound Bézier overshoot with its convex hull; keeps zoom stable while seeking."""
    if points is None:
        return default
    extent = max(abs(value) for _, value, _ in points)
    for (_, a, curve), (_, b, _) in zip(points, points[1:]):
        if isinstance(curve, tuple) and len(curve) in (2, 4):
            controls = curve[1] if len(curve) == 2 else (curve[1], curve[3])
            extent = max(extent, *(abs(a + (b - a) * c) for c in controls))
    return extent


BACKGROUND = (24, 34, 49)
SILHOUETTE = ((-26, -16), (11, -16), (26, -2), (26, 16), (-26, 16))
FOLD = ((11, -16), (26, -2), (11, -2))


def blended(color, alpha):
    return "#" + "".join(f"{round(a + (b - a) * alpha):02x}" for a, b in zip(BACKGROUND, color))


class Preview:
    def __init__(self, parent, motion):
        import tkinter as tk
        from tkinter import ttk

        self.motion = motion
        self.started = None
        self.timer = None
        tracks = motion.tracks
        self.fraction = 0.0
        self.key_channels = {}
        for name, points in tracks.items():
            for offset, _, _ in points:
                self.key_channels.setdefault(offset, []).append(name)
        self.offsets = sorted(self.key_channels)
        sx = track_extent(tracks.get("scaleX"), 1)
        sy = track_extent(tracks.get("scaleY"), 1)
        radius = track_extent(tracks.get("scale"), 1) * hypot(sx * 26, sy * 16)
        self.half_width = max(1, track_extent(tracks.get("x"), 0) + radius)
        self.half_height = max(1, track_extent(tracks.get("y"), 0) + radius)

        self.window = tk.Toplevel(parent)
        self.window.title(f"{motion.name} · プレビュー")
        self.window.minsize(320, 240)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        panel = ttk.Frame(self.window, padding=12)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(panel, width=420, height=250, background=blended(BACKGROUND, 0),
                                highlightthickness=0)
        self.canvas.grid(sticky="nsew")
        self.canvas.bind("<Configure>", self.draw)
        self.position = tk.DoubleVar(self.window, value=0)
        self.slider = ttk.Scale(panel, from_=0, to=100, variable=self.position, command=self.seek)
        self.slider.grid(row=1, column=0, pady=(10, 6), sticky="ew")
        bar = ttk.Frame(panel)
        bar.grid(row=2, column=0, sticky="ew")
        bar.columnconfigure(3, weight=1)
        self.play_button = ttk.Button(bar, text="再生", command=self.toggle)
        self.play_button.grid(row=0, column=0)
        self.previous_key = ttk.Button(bar, text="前のキー", command=lambda: self.move_key(-1))
        self.next_key = ttk.Button(bar, text="次のキー", command=lambda: self.move_key(1))
        self.previous_key.grid(row=0, column=1, padx=(4, 0))
        self.next_key.grid(row=0, column=2)
        self.readout = tk.StringVar(self.window)
        ttk.Label(bar, textvariable=self.readout).grid(row=0, column=3, sticky="e")
        self.key_info = tk.StringVar(self.window)
        self.values = tk.StringVar(self.window)
        ttk.Label(panel, textvariable=self.key_info).grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Label(panel, textvariable=self.values).grid(row=4, column=0, sticky="w")
        self.window.bind("<Destroy>", self.destroyed)
        self.draw()

    def destroyed(self, event):
        if event.widget == self.window and self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None

    def pause(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.started = None
        self.play_button.configure(text="再生")

    def seek(self, _value):
        self.pause()
        self.fraction = self.position.get() / 100
        self.draw()

    def place(self, fraction):
        # An authored key can lie on a jump. Converting through slider percent
        # and back can round to the wrong side of that boundary.
        self.fraction = fraction
        self.position.set(fraction * 100)
        self.draw()

    def move_key(self, direction):
        self.pause()
        index = (bisect_left(self.offsets, self.fraction) - 1 if direction < 0
                 else bisect_right(self.offsets, self.fraction))
        if 0 <= index < len(self.offsets):
            self.place(self.offsets[index])

    def toggle(self):
        if self.started is not None:
            self.pause()
            return
        fraction = self.fraction
        if fraction >= 1:
            fraction = 0
        self.started = monotonic() - fraction * self.motion.duration_ms / 1000
        self.play_button.configure(text="一時停止")
        self.tick()

    def tick(self):
        self.timer = None
        elapsed = (monotonic() - self.started) * 1000
        fraction = min(1, elapsed / self.motion.duration_ms)
        self.place(fraction)
        if fraction >= 1:
            self.pause()
        else:
            self.timer = self.window.after(16, self.tick)

    def draw(self, _event=None):
        fraction = self.fraction
        pose = sample_motion(self.motion, fraction)
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        zoom = max(0, min(1, (width / 2 - 12) / self.half_width,
                          (height / 2 - 12) / self.half_height))
        self.canvas.delete("all")
        cx, cy = width / 2, height / 2
        self.canvas.create_line(cx - 9, cy, cx + 9, cy, fill="#7d91a3")
        self.canvas.create_line(cx, cy - 9, cx, cy + 9, fill="#7d91a3")
        angle = radians(pose.rotation)
        cs, sn = cos(angle), sin(angle)
        for vertices, tint in ((SILHOUETTE, (105, 225, 204)), (FOLD, (235, 249, 242))):
            coords = []
            for x, y in vertices:
                x, y = x * pose.sx, y * pose.sy
                coords.extend([cx + zoom * (pose.x + x * cs - y * sn),
                               cy + zoom * (pose.y + x * sn + y * cs)])
            if pose.opacity > 0 and pose.sx > 0 and pose.sy > 0:
                self.canvas.create_polygon(coords, fill=blended(tint, pose.opacity), outline="")
        self.readout.set(f"{fraction * 100:.1f}%　{fraction * self.motion.duration_ms:.7g} / "
                         f"{self.motion.duration_ms:g} ms")
        self.previous_key.state(["disabled" if fraction <= 0 else "!disabled"])
        self.next_key.state(["disabled" if fraction >= 1 else "!disabled"])
        channels = self.key_channels.get(fraction)
        if channels:
            index = bisect_left(self.offsets, fraction) + 1
            self.key_info.set(f"キー {index}/{len(self.offsets)}　{', '.join(channels)}")
        else:
            self.key_info.set("キー間")
        self.values.set(f"X {pose.x:.7g} px　Y {pose.y:.7g} px　回転 {pose.rotation:.7g}°\n"
                        f"倍率 X {pose.sx:.7g}　Y {pose.sy:.7g}　不透明度 {pose.opacity * 100:.7g}%")


def open_preview(parent, motion):
    """Open one independent preview window, paused at the object's start."""
    return Preview(parent, motion)
