"""Names of places as people write them, brought to one form. Used by pick_places.py and add_places.py."""
import re
import unicodedata

# Written in full, as most names of OSM are. The offline search knows both forms.
LONG = {
    "thpt": "Trung học phổ thông", "thcs": "Trung học cơ sở", "th": "Tiểu học", "mn": "Mầm non", "ubnd": "Ủy ban nhân dân",
    "bv": "Bệnh viện", "bvdk": "Bệnh viện Đa khoa", "ttyt": "Trung tâm Y tế", "tttm": "Trung tâm thương mại",
    "chxd": "Cửa hàng xăng dầu", "kdl": "Khu du lịch", "tt": "Thị trấn", "tp": "Thành phố",
    "gdtx": "Giáo dục thường xuyên", "gdnn": "Giáo dục nghề nghiệp", "ptdtbt": "Phổ thông dân tộc bán trú",
    "ptdtnt": "Phổ thông dân tộc nội trú", "dtnt": "Dân tộc nội trú", "dtbt": "Dân tộc bán trú",
}
# Common words of these names, with the capitals that OSM uses.
PHRASES = [
    "Trường", "Trung học phổ thông", "Trung học cơ sở", "Trung học", "Tiểu học", "Mầm non", "Mẫu giáo", "Phổ thông dân tộc bán trú",
    "Phổ thông dân tộc nội trú", "Dân tộc nội trú", "Dân tộc bán trú", "Phổ thông", "Đại học", "Cao đẳng", "Trung cấp",
    "Ủy ban nhân dân", "Hội đồng nhân dân", "Công an", "Bưu điện", "Bệnh viện", "Đa khoa", "Trạm y tế", "Trung tâm Y tế",
    "Phòng khám", "Nhà văn hóa", "Sân vận động", "Nhà thi đấu", "Nhà thờ", "Giáo xứ", "Bến xe", "Khách sạn", "Siêu thị",
    "Cửa hàng xăng dầu", "Khu du lịch", "Trung tâm", "Giáo dục thường xuyên", "Giáo dục nghề nghiệp", "Công viên", "Thư viện",
    "Bảo tàng", "xã", "phường", "thị trấn", "huyện", "quận", "tỉnh", "thành phố", "thị xã", "và", "Chợ", "Chùa", "Đình", "Đền",
    "Miếu", "Thác", "Thiền viện", "Tịnh xá", "Cây xăng", "Trạm xăng", "Bến phà", "Bến tàu", "Trung tâm thương mại", "Tư thục",
    "số", "cơ sở", "Y dược cổ truyền", "Y học cổ truyền", "tư nhân", "Chuyên", "Liên cấp", "Phân hiệu", "Trung ương", "Trung tâm Giáo dục thường xuyên", "khu vực", "Quốc tế", "Dân lập", "Công lập",
]


def fold(s):
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


SHORT = [(fold(v), k) for k, v in sorted(LONG.items(), key=lambda x: -len(x[1]))]


def same_name(name):
    """A key that is the same for "Trường THPT Than Uyên" and "Trung học phổ thông Than Uyên"."""
    s = f" {fold(name)} "
    for long, short in SHORT:
        s = s.replace(f" {long} ", f" {short} ")
    s = re.sub(r" (truong|xa|phuong|tt|thi tran|huyen|quan|tp|tinh|va|cu|thi xa)(?= )", "", s)
    return " ".join(s.split())


def new_tones(s):
    """The place of the tone mark that OSM uses: "Ủy", "Hóa", "Thủy" for "Uỷ", "Hoá", "Thuỷ"."""
    for a, b in (("uỷ", "ủy"), ("Uỷ", "Ủy"), ("oá", "óa"), ("oà", "òa"), ("oạ", "ọa"), ("uý", "úy")):
        s = re.sub(rf"(?<![qQ]){a}(?!\w)", b, s)
    return s


def plain(s):
    """Lower case with diacritics, single spaces between words."""
    s = new_tones(unicodedata.normalize("NFC", s).lower())
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


PHRASE = re.compile(r"(?<!\w)(" + "|".join(re.escape(p) for p in sorted(PHRASES, key=len, reverse=True)) + r")(?!\w)", re.I)
WRITTEN = {p.lower(): p for p in PHRASES}
# These always have diacritics in Vietnamese: a name with one of them was typed without.
BROKEN = re.compile(r" (nguyen|truong|phuong|duong|dinh|huong|luong|mam|hoc|tieu|quoc|thuc|giao|thien|duc|dao|khach|san van) ")
ROMAN = re.compile(r"[IVX]+$")


def proper_words(name):
    """What is left of a name without its common words: nothing for "Trường Mầm non thị trấn"."""
    return PHRASE.sub(" ", name).strip(" -.,0123456789")


def accented(name, area):
    """The name with its diacritics, None unless every word is a common one or the name of the area."""
    known = {fold(p): p for p in PHRASES} | {fold(k): v for k, v in LONG.items()}
    for a in area:
        a = re.sub(r"^(Tỉnh|Thành phố|Xã|Phường|Thị trấn|Huyện|Quận|Thị xã) ", "", a)
        known[fold(a)] = a
    words, result = fold(name).split(), []
    while words:
        for n in range(min(len(words), 6), 0, -1):
            if " ".join(words[:n]) in known:
                result.append(known[" ".join(words[:n])])
                words = words[n:]
                break
        else:
            if not words[0].isdigit():
                return None
            result.append(words.pop(0))
    return " ".join(result)


def mend_capitals(word):
    """Many pages have capitals inside a word: "HƯƠNg" and "KháNh" for "Hương" and "Khánh", or a space is
    missing: "phốVị" for "phố Vị". Words without diacritics are left alone: "WinMart"."""
    if word.isascii() or word.isupper():
        return word
    if re.search(r"^.+[^\W\d_a-zA-Z]", word) and any(c.isupper() and not c.isascii() for c in word[1:]):
        return word.capitalize()
    if word[:2].isupper():
        return word.capitalize()
    parts = [""]
    for before, c in zip(" " + word, word):
        if c.isupper() and before.islower():
            parts.append("")
        parts[-1] += c
    # A syllable has a vowel
    if all(set(fold(p)) & set("aeiouy") for p in parts):
        return " ".join(parts)
    return word.capitalize()


def tidy(name, area=(), province=None):
    """The name in the style of OSM, None if it is no proper Vietnamese name.

    area: names of the units it lies in. province: removed from the end of the name.
    """
    s = unicodedata.normalize("NFC", name)
    s = re.sub(r"[^\W\d_]+", lambda m: mend_capitals(m[0]), s)
    s = new_tones(s)
    # Many pages repeat the name in Chinese, Korean or Thai.
    s = "".join(c for c in s if not c.isalpha() or unicodedata.name(c, "").startswith("LATIN"))
    if re.search(r"[^\w\s.,()&/'’\"“”+–\-:]|https?|www|\.com|\d{6}|_", s):
        return None
    s = re.sub(r"[\"“”]", "", s)
    s = re.sub(r"(?i)\btp\.? ?hcm\b", "Thành phố Hồ Chí Minh", s)
    s = re.sub(r"\b[Hh]\. ?(?=\w)", "huyện ", s)
    for short, unit in (("P", "phường"), ("X", "xã"), ("Q", "quận")):
        s = re.sub(rf"(?i)(?<!\S){short}\. ?(?=\w)", unit + " ", s)
    s = re.sub(r"(?i)\bpt ?dt ?bt\b", "Phổ thông dân tộc bán trú", s)
    s = re.sub(r"(?i)\bpt ?dt ?(nt|nội trú)\b", "Phổ thông dân tộc nội trú", s)
    s = re.sub(r"\s+", " ", s.replace("–", "-")).strip(" -.,:")
    # "Chợ Mường Tè Cho Muong Te": the same again without diacritics
    words = s.split(" ")
    half = len(words) // 2
    if len(words) % 2 == 0 and half and fold(" ".join(words[:half])) == fold(" ".join(words[half:])):
        s = " ".join(words[:half])
    if s.isascii():
        s = accented(s, area)
        if s is None:
            return None
    s = re.sub(r"^Truong\b", "Trường", s)
    if BROKEN.search(f" {plain(s)} "):
        return None
    # " - Phong Thổ - Lai Châu" says where it is, not what it is called.
    parts = [p.strip(" )") for p in re.split(r"\s*-\s+|\s+-|,\s*|\s*\(", s) if p.strip(" )")]
    if not parts:
        return None
    s = parts[0] if proper_words(parts[0]) and len(parts[0].split()) > 2 else " - ".join(parts[:2])
    s = re.sub(r"\s*&\s*", " và ", s)
    s = re.sub(r"(?<!\w)[A-Za-zĐđ]+(?!\w)\.?", lambda m: LONG[fold(m[0])] + " " if fold(m[0]) in LONG else m[0], s)
    s = re.sub(r"\s+", " ", s).replace(" ,", ",").strip()
    s = re.sub(r"(?i)tiểu học học", "Tiểu học", s)
    if province:
        short = re.sub(r"^(Tỉnh|Thành phố) ", "", province)
        cut = re.sub(rf"\s+((tỉnh|thành phố)\s+)?{re.escape(short)}$", "", s, flags=re.I)
        if len(proper_words(cut)) > 1:
            s = cut
    # Capitals: common words as OSM writes them, every other word is part of a proper name.
    result, end = [], 0
    for m in [*PHRASE.finditer(s), None]:
        for w in re.split(r"(\s+)", s[end:m.start() if m else len(s)]):
            shouted = len(w) > 1 and w.isupper() and not w.isascii()
            if (w.islower() or shouted or (w.isupper() and len(w) > 4)
                or re.search(r"[a-zà-ỹ][A-ZÀ-Ỹ]$", w)) and not ROMAN.match(w):
                w = w.capitalize()
            result.append(w)
        if m:
            result.append(WRITTEN[m[0].lower()])
            end = m.end()
    s = re.sub(r"\s+", " ", "".join(result)).strip(" -.,")
    s = s[:1].upper() + s[1:]
    return s if 2 <= len(s.split()) <= 18 and len(s) <= 90 else None
