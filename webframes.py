"""Translate a bounded, data-only subset of Web Animations keyframes."""

import math
import re

from easing import parse_web_easing


NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
FUNCTION = re.compile(r"(translateX|translateY|translate|rotate|scaleX|scaleY|scale)\s*\(([^()]*)\)")
LENGTH = {"px": 1}
ANGLE = {"deg": 1, "turn": 360, "grad": 0.9, "rad": 180 / math.pi}
FACTOR = {"": 1}
AXES = {"scaleX", "scaleY"}
SCALE_CHANNELS = AXES | {"scale"}
ORDER = {"translate": 0, "translateX": 0, "translateY": 0, "rotate": 1,
         "scale": 2, "scaleX": 2, "scaleY": 2}


def _object(value, required, optional, where):
    if not isinstance(value, dict):
        raise ValueError(f"{where}: JSON オブジェクトが必要です")
    missing = required - value.keys()
    if missing:
        raise ValueError(f"{where}: 必須キー {', '.join(sorted(missing))}")
    unknown = value.keys() - (required | optional)
    if unknown:
        raise ValueError(f"{where}: 未対応のキー {', '.join(sorted(unknown))}")


def _number(value, where):
    if type(value) not in (int, float):
        raise ValueError(f"{where}: 数値が必要です")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{where}: 有限の数値が必要です")
    return value


def _css_number(arg, units, where):
    match = re.fullmatch(rf"({NUMBER})([A-Za-z]*)", arg.strip())
    if not match:
        raise ValueError(f"{where}: 数値の単位または書式が未対応です")
    literal, unit = match.groups()
    number = _number(float(literal), where)
    unit = unit.lower()
    if number == 0:
        # A tiny nonzero number can round to signed zero in binary64.
        if re.search(r"[1-9]", re.split(r"[eE]", literal)[0]):
            raise ValueError(f"{where}: 数値が小さすぎます")
        if not unit:
            return number
    if unit not in units:
        raise ValueError(f"{where}: 数値の単位または書式が未対応です")
    return _number(number * units[unit], where)


def _transform(value, where):
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise ValueError(f"{where}: 1〜512 文字の transform が必要です")
    value = value.strip()
    if value.lower() == "none":
        return None, {}
    signature = []
    channels = {}
    pos = 0
    while pos < len(value):
        match = FUNCTION.match(value, pos)
        if not match:
            raise ValueError(f"{where}: 未対応の transform または余分な文字です")
        func, raw_args = match.groups()
        args = raw_args.split(",")
        if signature and ORDER[func] < ORDER[signature[-1][0]]:
            raise ValueError(f"{where}: translate, rotate, scale の順で指定してください")
        if func == "translate" and len(args) in (1, 2):
            values = dict(zip(("x", "y"), (_css_number(a, LENGTH, where) for a in args)))
            values.setdefault("y", 0)
        elif func == "scale" and len(args) == 2:
            values = {axis: _css_number(a, FACTOR, where)
                      for axis, a in zip(("scaleX", "scaleY"), args)}
        elif func != "translate" and len(args) == 1:
            key, units = {"translateX": ("x", LENGTH), "translateY": ("y", LENGTH),
                          "rotate": ("rotation", ANGLE), "scale": ("scale", FACTOR),
                          "scaleX": ("scaleX", FACTOR), "scaleY": ("scaleY", FACTOR)}[func]
            values = {key: _css_number(args[0], units, where)}
        else:
            raise ValueError(f"{where}: {func} の引数の個数が未対応です")
        if values.keys() & channels.keys():
            raise ValueError(f"{where}: 同じ成分が複数回あります")
        if ("scale" in channels and AXES & values.keys()
                or "scale" in values and AXES & channels.keys()):
            raise ValueError(f"{where}: 均一の scale と軸別の scale は混在できません")
        if any(values[key] < 0 for key in SCALE_CHANNELS & values.keys()):
            raise ValueError(f"{where}: 負の拡大率は未対応です")
        channels.update(values)
        signature.append((func, tuple(values)))
        pos = match.end()
        while pos < len(value) and value[pos].isspace():
            pos += 1
    if not channels:
        raise ValueError(f"{where}: 空の transform です")
    return signature, channels


def _transform_frames(frames, where):
    transforms = {}
    signature = None
    # With only explicit 'none' frames, multiplying by one is a no-op.
    components = ("scale",)
    for i, frame in enumerate(frames):
        if "transform" not in frame:
            continue
        path = f"{where}.keyframes[{i}].transform"
        current, values = _transform(frame["transform"], path)
        if current is not None:
            if signature is not None and current != signature:
                raise ValueError(f"{path}: 変形を指定する点の関数列を統一してください")
            signature = current
            components = tuple(values)
        transforms[i] = values

    identity = {key: 1 if key in SCALE_CHANNELS else 0 for key in components}
    for values in transforms.values():
        if not values:
            values.update(identity)
    return transforms


def _offsets(frames, where):
    offsets = []
    for i, frame in enumerate(frames):
        path = f"{where}.keyframes[{i}]"
        _object(frame, set(), {"offset", "transform", "opacity", "easing"}, path)
        offset = frame.get("offset")
        if offset is not None:
            offset = _number(offset, f"{path}.offset")
            if not 0 <= offset <= 1:
                raise ValueError(f"{path}.offset: 0〜1 で指定してください")
        offsets.append(offset)
    for i, boundary in ((0, 0), (len(frames) - 1, 1)):
        if offsets[i] not in (None, boundary):
            raise ValueError(f"{where}.keyframes[{i}].offset: {boundary} を指定するか省略してください")
        offsets[i] = boundary

    left = 0
    for right in range(1, len(frames)):
        if offsets[right] is None:
            continue
        span = offsets[right] - offsets[left]
        for j in range(left + 1, right):
            offsets[j] = offsets[left] + span * (j - left) / (right - left)
        left = right
    for i in range(1, len(offsets)):
        if offsets[i] <= offsets[i - 1]:
            raise ValueError(f"{where}.keyframes[{i}].offset: 重複のない昇順が必要です")
    return offsets


def _motion(motion, where):
    _object(motion, {"id", "name", "durationMs", "keyframes"}, set(), where)
    for key in ("id", "name"):
        if not isinstance(motion[key], str) or not motion[key].strip():
            raise ValueError(f"{where}.{key}: 空でない文字列が必要です")
    if _number(motion["durationMs"], f"{where}.durationMs") <= 0:
        raise ValueError(f"{where}.durationMs: 正数が必要です")
    frames = motion["keyframes"]
    if not isinstance(frames, list) or not 2 <= len(frames) <= 256:
        raise ValueError(f"{where}.keyframes: 2〜256 点で指定してください")

    tracks = {}
    offsets = _offsets(frames, where)
    transforms = _transform_frames(frames, where)
    for i, (offset, frame) in enumerate(zip(offsets, frames)):
        path = f"{where}.keyframes[{i}]"
        values = transforms.get(i, {})
        if "opacity" in frame:
            alpha = _number(frame["opacity"], f"{path}.opacity")
            if not 0 <= alpha <= 1:
                raise ValueError(f"{path}.opacity: 0〜1 で指定してください")
            values["opacity"] = alpha
        easing = parse_web_easing(frame.get("easing", "linear"), f"{path}.easing")
        for key, number in values.items():
            point = [offset, number]
            if i + 1 < len(frames) and easing != "linear":
                point.append(easing)
            tracks.setdefault(key, []).append(point)
    if not tracks:
        raise ValueError(f"{where}.keyframes: transform または opacity が必要です")
    for channel, points in tracks.items():
        for index, offset, endpoint in ((0, 0, 0), (-1, 1, len(frames) - 1)):
            if points[index][0] != offset:
                prop = "opacity" if channel == "opacity" else "transform"
                raise ValueError(f"{where}.keyframes[{endpoint}].{prop}: 先頭・最終点の値を指定してください")
    return {"id": motion["id"], "name": motion["name"], "durationMs": motion["durationMs"],
            "tracks": tracks}


def convert(data):
    """Convert a web-keyframes/1 object to native tracks for compiler validation."""
    _object(data, {"format", "motions"}, set(), "$")
    if data["format"] != "web-keyframes/1":
        raise ValueError("$.format: web-keyframes/1 が必要です")
    if not isinstance(data["motions"], list) or not 1 <= len(data["motions"]) <= 64:
        raise ValueError("$.motions: 1〜64 件の配列が必要です")
    return {"version": 1, "motions": [
        _motion(item, f"motions[{i}]") for i, item in enumerate(data["motions"])
    ]}
