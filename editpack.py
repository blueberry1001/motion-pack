"""Transactional editing for a validated MotionPack, using native keyframe data."""

from collections import deque
from copy import deepcopy
from decimal import Decimal, DecimalException, Underflow, localcontext
import re

from motionpack import CHANNELS, number, validate_motions


DECIMAL_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TIME_INPUT = re.compile(rf"({DECIMAL_NUMBER})(ms|%)?", re.IGNORECASE)
FRAME_INPUT = re.compile(rf"([0-9]+)f@({DECIMAL_NUMBER})(?:/({DECIMAL_NUMBER}))?", re.IGNORECASE)


def key_offset(text, applied_ms, duration_text):
    """Convert a single absolute key time from normalized, %, ms or frame notation."""
    raw = text.strip()
    frame = FRAME_INPUT.fullmatch(raw)
    value = TIME_INPUT.fullmatch(raw)
    if not frame and not value:
        raise ValueError("時刻は 0.25、25%、250ms、15f@30 などの形式で入力してください。")
    unit = value[2].lower() if value and value[2] else ""
    if frame or unit == "ms":
        try:
            duration_matches = float(duration_text) == applied_ms
        except (ValueError, OverflowError):
            duration_matches = False
        if not duration_matches:
            raise ValueError("ms・フレームの時刻には適用済みの尺を使います。「尺を適用」を先に押してください。")
    try:
        with localcontext() as context:
            context.prec = 45
            context.traps[Underflow] = True
            duration = Decimal(str(applied_ms))
            if frame:
                frames = Decimal(frame[1])
                fps_num = Decimal(frame[2])
                fps_den = Decimal(frame[3] or 1)
                if fps_num <= 0 or fps_den <= 0:
                    raise ValueError("fps の分子・分母には 0 より大きい数値が必要です。")
                fraction = frames * 1000 * fps_den / (fps_num * duration)
            else:
                fraction = Decimal(value[1])
                if unit == "%":
                    fraction /= 100
                elif unit == "ms":
                    fraction /= duration
            if not 0 <= fraction <= 1:
                raise ValueError("キーの時刻は適用済みの尺の範囲（0〜1）で指定してください。")
            result = float(fraction)
            if fraction and result == 0:
                raise ValueError("時刻が小さすぎます。")
            return result
    except DecimalException:
        raise ValueError("時刻または fps が扱える数値の範囲を超えています。") from None


def shift_delta(text, applied_ms, duration_text):
    """Parse a signed displacement with the same units as a key position."""
    if not isinstance(text, str):
        raise ValueError("移動量を文字列で入力してください")
    raw = text.strip()
    sign = -1 if raw.startswith("-") else 1
    if raw.startswith(("+", "-")):
        raw = raw[1:]
        if not raw or raw.startswith(("+", "-")) or raw != raw.strip():
            raise ValueError("移動量の符号は数値の直前に1個指定してください")
    return sign * key_offset(raw, applied_ms, duration_text)


def _index(items, index, what):
    if type(index) is not int or not 0 <= index < len(items):
        raise ValueError(f"{what}が選択されていません")
    return index


def _validate(raw):
    return validate_motions((f"motions[{i}]", motion) for i, motion in enumerate(raw))


class EditablePack:
    """Keep validated preview state in sync with lossless, undoable native records."""

    def __init__(self, motions):
        self._raw = [deepcopy(motion.native) for motion in motions]
        self._motions = _validate(self._raw)
        self._saved = self._raw
        self._undo = deque(maxlen=32)

    @property
    def motions(self):
        return deepcopy(self._motions)

    def native(self, i):
        return deepcopy(self._raw[_index(self._raw, i, "モーション")])

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def dirty(self):
        return self._raw != self._saved

    def mark_saved(self):
        self._saved = self._raw

    def undo(self):
        if not self._undo:
            return False
        self._raw = self._undo.pop()
        self._motions = _validate(self._raw)
        return True

    def _commit(self, i, record):
        # Only the edited record is new; untouched records can be shared by history.
        candidate = self._raw.copy()
        candidate[i] = record
        motions = _validate(candidate)
        if candidate != self._raw:
            self._undo.append(self._raw)
            self._raw, self._motions = candidate, motions

    def set_duration(self, i, ms):
        record = self.native(i)
        record["durationMs"] = ms
        self._commit(i, record)

    def add_track(self, i, channel):
        record = self.native(i)
        if not isinstance(channel, str) or channel not in CHANNELS:
            raise ValueError("未対応のトラック名です")
        if channel in record["tracks"]:
            raise ValueError(f"{channel} は既にあります")
        neutral = 1 if channel in ("scale", "scaleX", "scaleY", "opacity") else 0
        record["tracks"][channel] = [[0, neutral], [1, neutral]]
        self._commit(i, record)

    def _with_track(self, i, channel):
        record = self.native(i)
        if not isinstance(channel, str) or channel not in record["tracks"]:
            raise ValueError("編集するトラックを選択してください")
        return record, record["tracks"][channel]

    def remove_track(self, i, channel):
        record, _ = self._with_track(i, channel)
        if len(record["tracks"]) == 1:
            raise ValueError("少なくとも1個のトラックが必要です")
        del record["tracks"][channel]
        self._commit(i, record)

    def set_key(self, i, channel, index, point):
        record, points = self._with_track(i, channel)
        if not isinstance(point, list) or len(point) not in (2, 3):
            raise ValueError("キーは [時刻, 値] または [時刻, 値, イージング] で指定してください")
        offset = number(point[0], (0, 1), "キーの時刻")
        point = deepcopy(point)
        if index is None:
            points.append(point)
        else:
            _index(points, index, "キー")
            if index in (0, len(points) - 1) and points[index][0] != offset:
                raise ValueError("始点と終点の時刻は固定です")
            points[index] = point
        points.sort(key=lambda entry: entry[0])
        self._commit(i, record)

    def remove_key(self, i, channel, index):
        record, points = self._with_track(i, channel)
        _index(points, index, "キー")
        if index in (0, len(points) - 1):
            raise ValueError("始点と終点は削除できません")
        del points[index]
        self._commit(i, record)

    def shift_keys(self, motion_id, targets, delta):
        """Move interior keys together. Targets use their pre-edit track indices."""
        i = next((i for i, motion in enumerate(self._motions) if motion.id == motion_id), None)
        if i is None:
            raise ValueError("対象モーションの ID が見つかりません")
        number(delta, (-1, 1), "移動量")
        try:
            iterator = iter(targets)
        except TypeError:
            raise ValueError("移動するキーを選択してください") from None
        record = self.native(i)
        seen = set()
        touched = set()
        # Add the decimal forms so entering +10% to a 0.2 key lands on 0.3,
        # including when that exact instant is already occupied by another key.
        adjustment = Decimal(str(delta))
        with localcontext() as context:
            context.prec = 45
            for target in iterator:
                if not isinstance(target, (list, tuple)) or len(target) != 2:
                    raise ValueError("各対象にはトラック名とキー番号が必要です")
                channel, index = target
                if not isinstance(channel, str) or channel not in record["tracks"]:
                    raise ValueError("対象トラックが見つかりません")
                points = record["tracks"][channel]
                _index(points, index, "キー")
                if index in (0, len(points) - 1):
                    raise ValueError(f"{channel}: 始点と終点の時刻は固定です")
                if (channel, index) in seen:
                    raise ValueError(f"{channel}: 同じキーが複数回選択されています")
                seen.add((channel, index))
                touched.add(channel)
                old = points[index][0]
                new = float(Decimal(str(old)) + adjustment)
                if delta and new == old:
                    raise ValueError(f"{channel}: 移動量が小さすぎてキーの時刻を区別できません")
                points[index][0] = new
        if not seen:
            raise ValueError("移動する中間キーを1個以上選択してください")
        for channel in touched:
            points = record["tracks"][channel]
            if any(a[0] >= b[0] for a, b in zip(points, points[1:])):
                raise ValueError(f"{channel}: 隣のキーや端点と重なる、または追い越す移動はできません")
        self._commit(i, record)
