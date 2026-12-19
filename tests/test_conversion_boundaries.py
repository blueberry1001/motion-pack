"""Boundary and error-path tests for the offline conversion modules.

All fixtures are original numbers written for this file; nothing is taken
from the reference site. These cover easing.py, cssframes.py and
webframes.py, which previously had no bundled tests.
"""
from unittest import TestCase

from cssframes import convert_css
from easing import compile_easing, parse_web_easing
from webframes import convert


def web_motion(frames, **overrides):
    motion = {"id": "demo", "name": "Demo", "durationMs": 1000, "keyframes": frames}
    motion.update(overrides)
    return {"format": "web-keyframes/1", "motions": [motion]}


class EasingBoundaryTests(TestCase):
    def test_steps_extremes(self):
        self.assertEqual(compile_easing("steps(1)", "e"), (1, 0, 1))
        self.assertEqual(compile_easing("steps(2147483647)", "e"),
                         (2147483647, 0, 2147483647))
        self.assertEqual(compile_easing("steps(0002, start)", "e"), (2, 1, 2))
        self.assertEqual(compile_easing("steps(2, jump-both)", "e"), (2, 1, 3))
        self.assertEqual(compile_easing("steps(2, jump-none)", "e"), (2, 0, 1))
        for bad in ("steps(0)", "steps(2147483648)", "steps(1, jump-none)",
                    "steps(-1)", "steps(2.5)"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compile_easing(bad, "e")

    def test_cubic_bezier_bounds(self):
        self.assertEqual(compile_easing([0, -10, 1, 10], "e"), (0, -10, 1, 10))
        self.assertEqual(compile_easing("cubic-bezier(0, -10, 1, 10)", "e"),
                         (0.0, -10.0, 1.0, 10.0))
        for bad in ([-0.1, 0, 1, 1], [0, 0, 1.1, 1], [0, -10.1, 1, 1],
                    [0, 0, 1], [True, 0, 1, 1], [float("nan"), 0, 1, 1],
                    [float("inf"), 0, 1, 1], "cubic-bezier(2, 0, 1, 1)"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compile_easing(bad, "e")

    def test_linear_stops(self):
        # Unpositioned middle stops are spread evenly between anchors.
        self.assertEqual(compile_easing("linear(0, 0.5, 1)", "e"),
                         ((0.0, 0.5, 1.0), (0.0, 0.5, 1.0)))
        # A stop with two positions expands into two points.
        self.assertEqual(compile_easing("linear(0 0% 20%, 1 100%)", "e"),
                         ((0.0, 0.2, 1.0), (0.0, 0.0, 1.0)))
        # Positions never move backwards; a smaller later position is
        # clamped up to the largest position seen so far.
        self.assertEqual(
            compile_easing("linear(0 0%, 0.5 80%, 0.6 20%, 1 100%)", "e"),
            ((0.0, 0.8, 0.8, 1.0), (0.0, 0.5, 0.6, 1.0)))
        for bad in ("linear(0)", "linear(0, 0.9)", "linear(0.5 10%, 1)",
                    "linear(" + ",".join(["0"] * 64 + ["1"]) + ")",
                    "linear(0 0% 10% 20%, 1 100%)", "linear(0, 11)"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compile_easing(bad, "e")

    def test_named_and_normalization(self):
        self.assertEqual(parse_web_easing(" STEPS(2, end) ", "e"),
                         "steps(2, jump-end)")
        self.assertEqual(parse_web_easing("Ease-In-Out", "e"), "ease-in-out")
        for bad in ("", None, 42, "bounce", "steps(2) extra"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_web_easing(bad, "e")


class CssBoundaryTests(TestCase):
    def test_opacity_percent_endpoints(self):
        result = convert_css(
            "@keyframes fade { from { opacity: 0% } to { opacity: 100% } }",
            1000)
        track = result["motions"][0]["tracks"]["opacity"]
        self.assertEqual([point[:2] for point in track], [[0, 0.0], [1, 1.0]])

    def test_opacity_out_of_range_reports_css_position(self):
        for bad in ("2", "-0.1", "101%", "1e999"):
            css = ("@keyframes fade { from { opacity: 0 } "
                   f"to {{ opacity: {bad} }} }}")
            with self.subTest(bad=bad), self.assertRaisesRegex(
                    ValueError, r"CSS 1行 \d+列"):
                convert_css(css, 1000)

    def test_duplicate_and_missing_endpoints(self):
        with self.assertRaisesRegex(ValueError, "同じ時刻"):
            convert_css("@keyframes a { 0% { opacity: 0 } 0% { opacity: 1 }"
                        " 100% { opacity: 1 } }", 1000)
        with self.assertRaisesRegex(ValueError, "from と to"):
            convert_css("@keyframes a { 50% { opacity: 0 }"
                        " 100% { opacity: 1 } }", 1000)
        with self.assertRaisesRegex(ValueError, "0%〜100%"):
            convert_css("@keyframes a { from { opacity: 0 }"
                        " 101% { opacity: 1 } }", 1000)

    def test_translate_units(self):
        result = convert_css(
            "@keyframes slide { from { translate: none }"
            " to { translate: 10px 5px } }", 1000)
        tracks = result["motions"][0]["tracks"]
        self.assertEqual(tracks["x"][-1][:2], [1, 10.0])
        self.assertEqual(tracks["y"][-1][:2], [1, 5.0])
        for bad, message in (("1em", "フォント相対"), ("10%", "要素の寸法"),
                             ("10", "単位なし"), ("1px 2px 3px", "3D")):
            css = ("@keyframes slide { from { translate: none }"
                   f" to {{ translate: {bad} }} }}")
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, message):
                convert_css(css, 1000)


class WebFrameBoundaryTests(TestCase):
    def test_omitted_offsets_are_spread_evenly(self):
        result = convert(web_motion(
            [{"opacity": 0}, {"opacity": 0.5}, {"opacity": 1}]))
        track = result["motions"][0]["tracks"]["opacity"]
        self.assertEqual(track, [[0, 0], [0.5, 0.5], [1, 1]])

    def test_offset_must_be_strictly_increasing(self):
        frames = [{"opacity": 0, "offset": 0}, {"opacity": 0.5, "offset": 0},
                  {"opacity": 1, "offset": 1}]
        with self.assertRaisesRegex(ValueError, "昇順"):
            convert(web_motion(frames))
        frames[1]["offset"] = 1.5
        with self.assertRaisesRegex(ValueError, "0〜1"):
            convert(web_motion(frames))

    def test_bool_and_nonfinite_numbers_rejected(self):
        with self.assertRaisesRegex(ValueError, "数値が必要"):
            convert(web_motion([{"opacity": 0}, {"opacity": 1}],
                               durationMs=True))
        with self.assertRaisesRegex(ValueError, "有限"):
            convert(web_motion([{"opacity": float("inf")}, {"opacity": 1}]))

    def test_transform_guards(self):
        cases = [
            ("scale(-1)", "負の拡大率"),
            ("translateX(1e-999px)", "小さすぎ"),
            ("translateX(1em)", "単位または書式"),
            ("rotate(90deg) translateX(1px)", "順で指定"),
        ]
        for transform, message in cases:
            frames = [{"transform": transform}, {"transform": "scale(1)"}]
            with self.subTest(transform=transform), self.assertRaisesRegex(
                    ValueError, message):
                convert(web_motion(frames))

    def test_frame_count_bounds(self):
        with self.assertRaisesRegex(ValueError, "2〜256"):
            convert(web_motion([{"opacity": 0}]))
        frames = [{"opacity": i / 256} for i in range(257)]
        with self.assertRaisesRegex(ValueError, "2〜256"):
            convert(web_motion(frames))
