"""Validate declarative timing functions and encode numeric Lua coefficients."""

import re


NAMED = {
    "linear": 0,
    "step-end": 1,
    "step-start": (1, 1, 1),
    "ease": (.25, .1, .25, 1),
    "ease-in": (.42, 0, 1, 1),
    "ease-out": (0, 0, .58, 1),
    "ease-in-out": (.42, 0, .58, 1),
}

NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
CUBIC = re.compile(r"cubic-bezier\(\s*" + r"\s*,\s*".join([f"({NUMBER})"] * 4) + r"\s*\)", re.ASCII)
STEPS = re.compile(r"steps\(\s*\+?([0-9]+)\s*(?:,\s*((?:jump-)?(?:start|end)|jump-both|jump-none)\s*)?\)", re.ASCII)
CSS_SPACE = " \t\r\n\f"
DECIMAL = re.compile(NUMBER, re.ASCII)


def _cubic(points, path):
    if len(points) != 4:
        raise ValueError(f"{path}: ベジェ曲線には4個の座標が必要です")
    for i, point in enumerate(points):
        low, high = (0, 1) if i in (0, 2) else (-10, 10)
        if type(point) not in (int, float) or not low <= point <= high:
            raise ValueError(f"{path}: ベジェ曲線の座標 {i + 1} は {low}〜{high} の有限数で指定してください")
    return points


def _steps(match, path):
    digits = match[1].lstrip("0")
    if not digits or len(digits) > 10 or int(digits) > 2147483647:
        raise ValueError(f"{path}: steps の段数は 1〜2147483647 の整数で指定してください")
    n = int(digits)
    position = match[2] or "jump-end"
    if position in ("start", "end"):
        position = "jump-" + position
    if position == "jump-none" and n == 1:
        raise ValueError(f"{path}: jump-none の段数は2以上で指定してください")
    return n, position


def _linear_number(text, low, high, path):
    if not DECIMAL.fullmatch(text):
        raise ValueError(f"{path}: linear() には数値とパーセント位置を指定してください")
    value = float(text)
    if not low <= value <= high:
        raise ValueError(f"{path}: linear() の数値は {low}〜{high} の範囲で指定してください")
    return value


def _linear_points(value, path):
    if len(value) > 4096:
        raise ValueError(f"{path}: linear() は4096文字以内で指定してください")
    stops = value[7:-1].split(",")
    if not 2 <= len(stops) <= 64:
        raise ValueError(f"{path}: linear() には2〜64個の停止点が必要です")
    xs, ys = [], []
    largest = 0.0
    for i, stop in enumerate(stops):
        parts = re.split(r"[ \t\r\n\f]+", stop.strip(CSS_SPACE))
        output = parts.pop(-1 if parts[0].endswith("%") else 0)
        y = _linear_number(output, -10, 10, path)
        if len(parts) > 2 or any(not p.endswith("%") for p in parts):
            raise ValueError(f"{path}: 停止点には出力値1つと最大2個の位置を指定してください")
        if parts:
            for p in parts:
                largest = max(largest, _linear_number(p[:-1], 0, 100, path) / 100)
                xs.append(largest)
                ys.append(y)
        else:
            x = 0.0 if i == 0 else 1.0 if i == len(stops) - 1 else None
            xs.append(x)
            ys.append(y)
    if len(xs) > 64:
        raise ValueError(f"{path}: linear() の展開後の停止点は64個までです")
    if xs[0] != 0 or xs[-1] != 1 or ys[-1] != 1:
        raise ValueError(f"{path}: linear() は位置0%で開始し、位置100%・出力1で終了してください")
    anchor = 0
    for i in range(1, len(xs)):
        if xs[i] is not None:
            for j in range(anchor + 1, i):
                xs[j] = xs[anchor] + (xs[i] - xs[anchor]) * ((j - anchor) / (i - anchor))
            anchor = i
    return tuple(xs), tuple(ys)


def _parse_text(value, path):
    if isinstance(value, str):
        value = value.strip().lower()
        if value in NAMED:
            return value, NAMED[value]
        if value.startswith("linear(") and value.endswith(")"):
            return value, _linear_points(value, path)
        match = STEPS.fullmatch(value)
        if match:
            n, position = _steps(match, path)
            offset = int(position in ("jump-start", "jump-both"))
            jumps = n + int(position == "jump-both") - int(position == "jump-none")
            return f"steps({n}, {position})", (n, offset, jumps)
        match = CUBIC.fullmatch(value)
        if match:
            points = _cubic([float(item) for item in match.groups()], path)
            return points, tuple(points)
    raise ValueError(f"{path}: 未対応のイージングです")


def parse_web_easing(value, path):
    """Return the native JSON form for a supported CSS easing string."""
    return _parse_text(value, path)[0]


def compile_easing(value, path):
    """Return numeric constants for the generated effect."""
    if isinstance(value, list):
        return tuple(_cubic(value, path))
    return _parse_text(value, path)[1]
