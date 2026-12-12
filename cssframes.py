"""Read local, data-only @keyframes blocks with explicit endpoint values."""

from decimal import Decimal, InvalidOperation, localcontext
import re

from webframes import NUMBER, convert

WS = re.compile(r"[ \t\r\n\f]*")
HEADER = re.compile(r"@keyframes\s+([A-Za-z][A-Za-z0-9_-]{0,39})\s*\{", re.ASCII)
SELECTORS = re.compile(r"([^{};]+)\{")
DECL = re.compile(r"([a-z-]+)\s*:\s*([^{};]+)", re.ASCII)
PERCENT = re.compile(r"(" + NUMBER + r")%")
TRANSLATE_LENGTH = re.compile(r"(" + NUMBER + r")([a-zA-Z]+|%)?")
FONT_UNITS = {"em", "rem", "ex", "rex", "cap", "rcap", "ch", "rch", "ic", "ric", "lh", "rlh"}
RESERVED_NAMES = {"none", "initial", "inherit", "unset", "revert", "revert-layer", "default"}
PROPERTIES = {"opacity": "opacity", "transform": "transform", "translate": "translate",
              "animation-timing-function": "easing"}


class Stylesheet:
    def __init__(self, text):
        # Keep source offsets through comment removal, including newlines in comments.
        self.source = text
        comment = re.compile(r"/\*[\s\S]*?(?:\*/|\Z)")

        def blank(match):
            if len(match[0]) < 4 or not match[0].endswith("*/"):
                self.fail(match.start(), "コメントが閉じていません")
            return re.sub(r"[^\n]", " ", match[0])

        self.text = comment.sub(blank, text)
        invalid = re.search(r"[^ -~\n\r\t\f]", self.text)
        if invalid:
            self.fail(invalid.start(), "コメント以外は半角の CSS 記法を使用してください")
        self.pos = 0
        self.space()

    def fail(self, pos, message):
        line = self.source.count("\n", 0, pos) + 1
        column = pos - self.source.rfind("\n", 0, pos)
        raise ValueError(f"CSS {line}行 {column}列: {message}")

    def space(self):
        self.pos = WS.match(self.text, self.pos).end()

    def take(self, pattern, message):
        match = pattern.match(self.text, self.pos)
        if not match:
            self.fail(self.pos, message)
        self.pos = match.end()
        self.space()
        return match

    def consume(self, char):
        if self.text.startswith(char, self.pos):
            self.pos += 1
            self.space()
            return True
        return False

    def selectors(self):
        match = self.take(SELECTORS, "from / to / パーセントの後に { が必要です")
        pos = match.start()
        offsets = []
        for item in match[1].split(","):
            value = item.strip()
            if value in ("from", "to"):
                offset = int(value == "to")
            else:
                number = PERCENT.fullmatch(value)
                if not number or not 0 <= float(number[1]) <= 100:
                    self.fail(pos, "セレクターは from、to、0%〜100% で指定してください")
                offset = float(number[1]) / 100
            offsets.append(offset)
            if len(offsets) > 256:
                self.fail(pos, "1 モーションに指定できる時刻は256個までです")
            pos += len(item) + 1
        return offsets

    def opacity(self, value, pos):
        percent = PERCENT.fullmatch(value)
        if percent:
            try:
                magnitude = Decimal(percent[1])
            except InvalidOperation:
                self.fail(pos, "opacity の百分率が扱える範囲を超えています")
            if not 0 <= magnitude <= 100:
                self.fail(pos, "opacity の百分率は 0%〜100% で指定してください")
            # Shift the decimal point before the single conversion to binary64.
            with localcontext() as ctx:
                ctx.prec = len(percent[1])
                return float(magnitude.scaleb(-2))
        if not re.fullmatch(NUMBER, value):
            self.fail(pos, "opacity は 0〜1 の数値か 0%〜100% で指定してください")
        return float(value)

    def translate(self, value, pos):
        if value.lower() == "none":
            return "translate(0,0)"
        components = value.split()
        if len(components) > 3:
            self.fail(pos, "translate の書式は none または空白で区切った1〜2個の長さです")
        lengths = [TRANSLATE_LENGTH.fullmatch(v) for v in components]
        if not lengths or not all(lengths):
            self.fail(pos, "translate の書式は none または空白で区切った1〜2個の長さです")
        if len(lengths) == 3:
            self.fail(pos, "translate の3値指定は Z 軸を含む3D移動です。X・Y の2値まで指定できます")
        for length in lengths:
            unit = (length[2] or "").lower()
            if unit == "%":
                self.fail(pos, "translate の % は要素の寸法に依存します。px に換算してください")
            if unit in FONT_UNITS:
                self.fail(pos, f"translate の {unit} はフォント相対単位です。px に換算してください")
            if unit and unit != "px":
                self.fail(pos, f"translate の単位 {unit} は未対応です。px に換算してください")
            if not unit and re.search(r"[1-9]", length[1].lower().split("e")[0]):
                self.fail(pos, "translate で単位なしにできる値は 0 だけです。移動量には px を付けてください")
        # The shared transform validator checks numeric bounds. Keep explicit
        # Y=0 so all keyframes use the same component tracks.
        if len(components) == 1:
            components.append("0")
        return f"translate({','.join(components)})"

    def declarations(self):
        properties = {}
        start = self.pos
        while not self.consume("}"):
            decl = self.take(DECL, "プロパティ: 値 または } が必要です")
            name, raw = decl.groups()
            key = PROPERTIES.get(name)
            if key is None or key in properties:
                self.fail(decl.start(), f"未対応または重複した宣言: {name}")
            value = raw.strip()
            if key == "opacity":
                value = self.opacity(value, decl.start(2))
            elif key == "translate":
                value = self.translate(value, decl.start(2))
            elif re.search(r"[A-Za-z0-9-]\s+\(", value, re.ASCII):
                self.fail(decl.start(2), "関数名と ( の間に空白を置けません")
            properties[key] = value
            if not self.consume(";") and not self.text.startswith("}", self.pos):
                self.fail(self.pos, "宣言の後に ; または } が必要です")
        if not properties.keys() & {"opacity", "transform", "translate"}:
            self.fail(start, "各ブロックに opacity、translate、transform のいずれかの値が必要です")
        properties.setdefault("easing", "ease")
        return properties

    def motion(self, name, duration_ms, start):
        points, positions = {}, {}
        transform_properties = set()
        while not self.consume("}"):
            pos = self.pos
            offsets = self.selectors()
            values = self.declarations()
            transform_properties.update(values.keys() & {"translate", "transform"})
            if len(transform_properties) > 1:
                self.fail(pos, "translate と transform の合成は未対応です。同じモーションでは片方を使用してください")
            if "translate" in values:
                values["transform"] = values.pop("translate")
            for offset in offsets:
                if offset in points:
                    self.fail(pos, "同じ時刻を複数回指定できません")
                if len(points) >= 256:
                    self.fail(pos, "1 モーションに指定できる時刻は256個までです")
                points[offset] = {"offset": offset, **values}
                positions[offset] = pos
        offsets = sorted(points)
        if not offsets or offsets[0] != 0 or offsets[-1] != 1:
            subject = "translate には " if "translate" in transform_properties else ""
            self.fail(next(iter(positions.values()), start), subject + "from と to（または 0% と 100%）が必要です")
        motion = {"name": name, "id": name, "durationMs": duration_ms,
                  "keyframes": [points[offset] for offset in offsets]}
        try:
            return convert({"format": "web-keyframes/1", "motions": [motion]})["motions"][0]
        except ValueError as exc:
            frame = re.search(r"keyframes\[([0-9]+)\]", str(exc))
            pos = positions[offsets[int(frame[1])]] if frame else start
            detail = str(exc)
            if transform_properties == {"translate"}:
                detail = detail.replace(".transform:", ".translate:")
            self.fail(pos, f"@keyframes {name}: {detail}")


def convert_css(text, duration_ms):
    """Translate a complete stylesheet. The caller supplies the playback duration."""
    if not isinstance(text, str) or len(text) > 1024 * 1024:
        raise ValueError("CSS 1行 1列: 1 MiB 以内の CSS テキストが必要です")
    css = Stylesheet(text)
    names, motions = set(), []
    while css.pos < len(css.text):
        rule = css.take(HEADER, "英字で始まる40字以内の @keyframes 名と { が必要です")
        name = rule[1]
        if name in names or name.lower() in RESERVED_NAMES:
            css.fail(rule.start(1), f"重複名または予約語: {name}")
        if len(names) >= 64:
            css.fail(rule.start(), "1ファイルに指定できるモーションは64個までです")
        names.add(name)
        motions.append(css.motion(name, duration_ms, rule.start()))
    if not motions:
        css.fail(0, "@keyframes ブロックが必要です")
    return {"version": 1, "motions": motions}
