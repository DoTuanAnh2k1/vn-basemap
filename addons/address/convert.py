"""Convert an address from the units before 1 July 2025 (province, district, commune) to the current ones.

    from convert import Converter
    Converter().convert("12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM")

An address is read from its end. Every way to read it gets a cost, the cheapest ones are kept, and all
the units they lead to are returned: nothing is chosen between two units that fit equally well.
"""
import collections
import datetime
import functools
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = {"all": "toàn bộ", "people": "một phần diện tích, toàn bộ dân số", "part": "một phần", "area": "một phần diện tích"}

COMMUNE = {"Phường", "Xã", "Thị trấn", "Đặc khu"}
DISTRICT = {"Quận", "Huyện", "Thị xã", "Thành phố"}
PROVINCE = {"Tỉnh", "Thành phố"}
WORDS = {"phuong": {"Phường"}, "p": {"Phường"}, "ph": {"Phường"}, "f": {"Phường"}, "ward": {"Phường"},
         "xa": {"Xã"}, "x": {"Xã"}, "commune": {"Xã"}, "thi tran": {"Thị trấn"}, "tt": {"Thị trấn"}, "t t": {"Thị trấn"},
         "town": {"Thị trấn", "Thị xã"}, "dac khu": {"Đặc khu"}, "dk": {"Đặc khu"},
         "quan": {"Quận"}, "q": {"Quận"}, "huyen": {"Huyện"}, "h": {"Huyện"}, "huyen dao": {"Huyện"}, "district": {"Quận", "Huyện"},
         "thi xa": {"Thị xã"}, "tx": {"Thị xã"}, "t x": {"Thị xã"}, "thanh pho": {"Thành phố"}, "tp": {"Thành phố"},
         "t p": {"Thành phố"}, "tinh": {"Tỉnh"}, "t": {"Tỉnh"}, "province": {"Tỉnh"},
         "citi": {"Thành phố", "Thị xã"}}  # keys() turns a final y into i
AFTER = {"ward", "commune", "town", "district", "citi", "province"}  # "Ben Nghe Ward"
# What follows is a street, not a unit: "12 phố Nguyễn Du".
STREET = {"duong", "pho", "ngo", "ngach", "hem", "kiet", "so", "street", "dao"}

PROVINCE_ALIASES = {"hcm": "ho chi minh", "tphcm": "ho chi minh", "hcmc": "ho chi minh", "sai gon": "ho chi minh",
                    "sg": "ho chi minh", "hn": "ha noi", "thua thien hue": "hue", "tt hue": "hue", "brvt": "ba ria vung tau",
                    "dac lac": "dak lak", "dak lac": "dak lak", "dac nong": "dak nong", "bac can": "bac kan"}
# The first three were merged into the city of Thủ Đức in 2021 (1111/NQ-UBTVQH14) and are still common in addresses.
DISTRICT_ALIASES = {"2": "769", "9": "769", "thu duc": "769", "buon me thuot": "643", "phan rang": "582"}
ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}

TONES = "̣̀́̃̉"
Token = collections.namedtuple("Token", "key exact start end hard soft")
Match = collections.namedtuple("Match", "unit start name end cost loose typed exact")
Reading = collections.namedtuple("Reading", "cost new targets start province commune unknown")


def fold(s):
    """Lower case, no diacritics, words separated by one space. The same as in web/files/vn-places.js."""
    s = unicodedata.normalize("NFD", s.lower()).replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", re.sub("[̀-ͯ]", "", s)).strip()


@functools.lru_cache(1 << 14)
def keys(word):
    """(key without diacritics, key with them). Hoà = Hòa, Quí = Quý, 01 = 1, II = 2."""
    if word.lower() in ROMAN:
        return ROMAN[word.lower()], ROMAN[word.lower()]
    marked = unicodedata.normalize("NFD", word.lower())
    tone = "".join(c for c in marked if c in TONES)
    marked = "".join(c for c in marked if c not in TONES)
    key = fold(marked).replace(" ", "")
    if re.search(r"(^|[^aeou]|qu)y$", key):
        key, marked = key[:-1] + "i", re.sub("y$", "i", marked)
    if key.isdigit():
        key = marked = key.lstrip("0") or "0"
    return key, marked + tone


def tokenize(text):
    text = re.sub(r"\((cũ|mới|cu|moi)\)", lambda m: " " * len(m[0]), text, flags=re.I)
    tokens, last = [], 0
    for m in re.finditer(r"[^\W_]+", text):
        between = text[last:m.start()]
        hard, soft = bool(re.search(r"[,;|/()\n\t]", between)), bool(re.search("[-–]", between))
        last = m.end()
        joined = re.fullmatch(r"(q|p|f|quận|quan|phường|phuong)(\d+)", m[0], re.I)  # Q1, P12
        for g in (1, 2) if joined else (0,):
            part = joined or m
            start = m.start() + part.start(g) - part.start(0) if joined else m.start()
            key, exact = keys(part[g])
            if key:
                tokens.append(Token(key, exact, start, start + len(part[g]), hard and g < 2, soft and g < 2))
    return tokens


def split_type(full):
    """`Phường Bến Nghé` -> (Phường, Bến Nghé)"""
    return next((t, full[len(t) + 1:]) for t in COMMUNE | DISTRICT | PROVINCE if full.startswith(t + " "))


def changes(today):
    """[(code, new full name)] of changes.tsv, as far as they are in force."""
    with open(os.path.join(HERE, "changes.tsv"), encoding="utf-8") as f:
        rows = [line.rstrip("\n").split("\t") for line in f if line.strip() and not line.startswith("#")]
    return [(code, name) for date, code, name, _ in rows if date <= today]


class Unit:
    def __init__(self, code, full, **fields):
        self.code, self.name = code, full
        kind, bare = split_type(full)
        self.types, self.exact = {kind}, {self.exact_key(bare)}
        self.key = tuple(t.key for t in tokenize(bare))
        self.__dict__.update(fields)

    @staticmethod
    def exact_key(bare):
        return tuple(t.exact for t in tokenize(bare))


class Index(dict):
    """Units by the words of their name: {(key, ...): [(unit, extra cost)]}"""
    longest = 0

    def add(self, key, unit, cost=0):
        if (unit, cost) not in self.setdefault(key, []):
            self[key].append((unit, cost))
        self.longest = max(self.longest, len(key))


class Converter:
    def __init__(self, today=None):
        with open(os.path.join(HERE, "table.json"), encoding="utf-8") as f:
            t = self.table = json.load(f)
        self.provinces = {code: Unit(code, name) for code, name in t["provinces"].items()}
        self.communes = {code: Unit(code, name, province=self.provinces[p], sources=set()) for code, (name, p) in t["communes"].items()}
        self.commune_names, self.old_names, self.district_names, self.province_names = Index(), Index(), Index(), Index()
        self.apply_changes(today or datetime.date.today().isoformat())
        for c in self.communes.values():
            self.commune_names.add(c.key, c)

        self.districts = {code: Unit(code, name, province=p, communes=[]) for code, (name, p) in t["old_districts"].items()}
        merged = collections.defaultdict(set)  # new province: old ones
        for code, (name, d, targets, former) in t["old_communes"].items():
            d = self.districts[d]
            old = Unit(code, name, district=d, targets=targets)
            d.communes.append(old)
            merged[self.communes[targets[0][0]].province.code].add(d.province)
            for new, _ in targets:
                self.communes[new].sources.add(d.province)
            self.old_names.add(old.key, old)
            for bare in former:
                f = Unit(code, "Xã " + bare, district=d, targets=targets, into=old, bare=bare)
                f.types = COMMUNE
                if f.key != old.key:
                    self.old_names.add(f.key, f, 1)
        for d in self.districts.values():
            whole = t["old_whole_districts"].get(d.code)
            d.targets = sorted({whole} if whole else {new for c in d.communes for new, _ in c.targets})
            self.district_names.add(d.key, d)
        for key, code in DISTRICT_ALIASES.items():
            self.districts[code].types.add("Quận")
            self.districts[code].exact.add((key,))
            self.district_names.add(tuple(key.split()), self.districts[code])

        # A province name gives the old and the new provinces it may stand for: {code: extra cost}.
        units = {}
        for code, name in t["old_provinces"].items():
            u = Unit(code, name, old={code: 0}, new={p: 2 for p, olds in merged.items() if code in olds})
            units[u.key] = u
        for p in self.provinces.values():
            u = units.setdefault(p.key, Unit(p.code, p.name, old={}, new={}))
            u.types |= p.types
            u.new = {p.code: 0}
            for code in merged[p.code]:
                u.old.setdefault(code, 1)
        for key, u in list(units.items()):
            self.province_names.add(key, u)
            self.province_names.add(("".join(key),), u)  # HaNoi
        for alias, name in PROVINCE_ALIASES.items():
            key = tuple(alias.split())
            u = units[tuple(keys(w)[0] for w in name.split())]
            u.exact.add(key)
            self.province_names.add(key, u)

    def apply_changes(self, today):
        for code, name in changes(today):
            units = self.provinces if len(code) == 2 else self.communes
            u, before = units[code], (units[code].key, set(units[code].types), units[code].exact)
            u.__init__(code, name)
            u.types |= before[1]
            if u.key == before[0]:
                u.exact |= before[2]
            elif len(code) == 5:
                self.commune_names.add(before[0], u, 1)

    # Reading

    def matches(self, tokens, end, index, level, accented):
        """Units of a level whose name ends right before token `end`."""
        word, last = None, end
        if end and tokens[end - 1].key in AFTER:
            word, last = WORDS[tokens[end - 1].key], end - 1
        for n in range(1, min(index.longest, last) + 1):
            name = last - n
            key = tuple(t.key for t in tokens[name:last])
            if key not in index:
                continue
            start, types = name, word
            for k in (2, 1):
                before = " ".join(t.key for t in tokens[max(name - k, 0):name])
                if name >= k and before in WORDS and not any(t.hard for t in tokens[name - k + 1:name + 1]):
                    start, types = name - k, WORDS[before]
                    break
            cost, loose = -n / 100 + (4 if any(t.hard for t in tokens[name + 1:last]) else 0), 0
            if types is None:
                if "".join(key).isdigit():
                    continue  # a house number
                if name and not (tokens[name].hard or tokens[name].soft):
                    before = tokens[name - 1].key
                    number = before[0].isdigit() and not (name > 1 and tokens[name - 2].key in WORDS)
                    # In "12 Phan Bội Châu, Quận 1" no word of the street may pass for a ward.
                    if level is not PROVINCE and (before in STREET and before != "dao" or number) or \
                            level is COMMUNE and any(t.hard for t in tokens):
                        continue
                    loose = 2
            exact = tuple(t.exact for t in tokens[name:last])
            for unit, extra in index[key]:
                c = cost + loose + extra
                if types is not None and not types & unit.types:
                    if not types & level:
                        continue
                    c += 3
                if accented and exact not in unit.exact:
                    c += 1
                yield Match(unit, start, name, last, c, loose, types is not None, exact in unit.exact or not accented)

    def readings(self, tokens, accented):
        end = len(tokens)
        for _ in range(2):
            for country in (["viet", "nam"], ["vietnam"], ["vn"]):
                if [t.key for t in tokens[max(end - len(country), 0):end]] == country:
                    end -= len(country)
            if end > 1 and re.fullmatch(r"\d{5,6}", tokens[end - 1].key):  # postal code
                end -= 1
        nowhere = Match(None, end, end, end, 1, 0, False, True)
        provinces = list(self.matches(tokens, end, self.province_names, PROVINCE, accented))
        for p in provinces + [nowhere]:
            old = p.unit.old if p.unit else None
            part = next((i for i in range(p.start - 1, 0, -1) if tokens[i].hard), 0)

            for c in self.matches(tokens, p.start, self.commune_names, COMMUNE, accented):
                extra = p.unit.new.get(c.unit.province.code) if p.unit else 0
                if extra and p.unit.code not in c.unit.sources:
                    continue  # "Xã Tân Thành, Long An" is not the new Tân Thành, in another part of Tây Ninh
                if not c.typed and (not p.unit or self.typed(tokens, c.start, COMMUNE) is not None):
                    continue  # in "Phường Tân An, Hội An" the second is a district
                if extra is not None:
                    yield Reading(p.cost + c.cost + extra, c.unit, [], c, p, c, None)

            def communes(end, cost, district=None, unknown=None):
                for c in self.matches(tokens, end, self.old_names, COMMUNE, accented):
                    d = c.unit.district
                    extra = 0 if old is None else old.get(d.province)
                    if extra is not None and district in (None, d) and (district or p.unit or c.typed):
                        targets = [(new, part, c.unit) for new, part in c.unit.targets]
                        yield Reading(p.cost + c.cost + cost + extra, None, targets, c, p, c, unknown)

            yield from communes(p.start, 2)
            known = False
            for d in self.matches(tokens, p.start, self.district_names, DISTRICT, accented):
                extra = 0 if old is None else old.get(d.unit.province)
                if not p.unit and any(m.name < d.name for m in provinces):
                    continue  # "Đắk Lắk" is not the district Lắk
                if extra is not None:
                    known = known or d.start <= part
                    yield from communes(d.start, d.cost - d.loose, d.unit)
                    yield Reading(p.cost + d.cost + extra + 6, None, [(new, None, d.unit) for new in d.unit.targets], d, p, None, None)
            # "Thành phố Huế, Tỉnh Thừa Thiên Huế", or a district the table does not know
            if p.unit and part and not known:
                if any(m.unit is p.unit and m.start <= part for m in self.matches(tokens, p.start, self.province_names, PROVINCE, accented)):
                    yield from communes(part, 2)
                elif self.typed(tokens, p.start, DISTRICT) is not None or self.typed(tokens, part, COMMUNE) is not None:
                    yield from communes(part, 5, unknown=(part, p.start))

    @staticmethod
    def typed(tokens, end, level):
        """Start of the last part before `end`, if it begins like `Phường Bến Nghé`."""
        first = next((i for i in range(end - 1, 0, -1) if tokens[i].hard), 0)
        for k in (2, 1):
            types = WORDS.get(" ".join(t.key for t in tokens[first:first + k]))
            if types and first + k < end:
                flat = re.fullmatch(r"\d{3,}", tokens[first + k].key)  # P1203 is a flat
                return first if types <= level and not flat else None
        return None

    def convert(self, query):
        query = unicodedata.normalize("NFC", query)
        tokens = tokenize(query)
        accented = any(t.key != t.exact for t in tokens)
        readings = sorted(self.readings(tokens, accented), key=lambda r: r.cost)
        if not readings:
            p = min(self.matches(tokens, len(tokens), self.province_names, PROVINCE, accented), key=lambda m: m.cost, default=None)
            now = " hoặc ".join(self.provinces[c].name for c in p.unit.new) if p else ""
            return self.answer(query, "not_found", note=f"Chỉ nhận ra tỉnh, nay là {now}." if p else "Không nhận ra đơn vị hành chính.")

        def as_good(cost):
            return [r for r in readings if r.cost < cost + 0.001]
        first, notes = readings[0], []
        best = as_good(first.cost if first.province.unit else first.cost + 2.05 if first.new else first.cost)
        new = list(dict.fromkeys(r.new for r in best if r.new))
        targets = [t for r in best for t in r.targets]
        street = self.street(query, tokens, first.start)

        if len(new) == 1 and {t[0] for t in targets} <= {new[0].code}:
            # The same words may be an address of before July 2025 without its district, or without its ward.
            other = [r for r in as_good(first.cost + 2.05) if r.commune and r.targets]
            district = [] if first.commune.typed else [r for r in as_good(first.cost + 6.05) if not r.commune]
            more = [t for r in other + district for t in r.targets if t[0] != new[0].code]
            if not more:
                return self.answer(query, "already_new", street, [(new[0].code, None, None)])
            if first.province.unit and not any(t[0] != new[0].code for r in district for t in r.targets):
                names = ", ".join(dict.fromkeys(self.communes[t[0]].name for t in more))
                return self.answer(query, "already_new", street, [(new[0].code, None, None)] + more, [
                    f"Trước 1/7/2025 cũng có đơn vị tên này, nay thuộc {names}: kiểm lại nếu đây là địa chỉ cũ thiếu quận, huyện."])
            notes.append("Không rõ đây là đơn vị mới hay địa chỉ cũ bị thiếu.")
            return self.answer(query, "ambiguous", street, [(new[0].code, None, None)] + more, notes)

        targets = [(n.code, None, None) for n in new] + targets
        codes = {t[0] for t in targets}
        if first.unknown:
            a, b = first.unknown
            notes.append(f"Không nhận ra \"{query[tokens[a].start:tokens[b - 1].end]}\".")
        elif not first.commune:
            place = first.start.unit.name
            typed = self.typed(tokens, first.start.start, COMMUNE | DISTRICT)
            if len(codes) > 1 and typed is not None:
                typed = query[tokens[typed].start:tokens[first.start.start - 1].end]
                return self.answer(query, "not_found", note=f"Không tìm thấy \"{typed}\" trong {place}.")
            if len(codes) > 1:
                notes.append(f"Thiếu phường, xã: đây là mọi đơn vị nhận một phần {place}.")
        else:
            unit = first.commune.unit
            if hasattr(unit, "into"):
                notes.append(f"{unit.bare} đã nhập vào {unit.into.name} trước 1/7/2025.")
            elif not first.commune.exact and len({t[2] for t in targets}) == 1:
                notes.append(f"Đọc là {unit.name}.")
            if not first.commune.typed and first.commune.name and not any(t.hard or t.soft for t in tokens):
                notes.append(f"Địa chỉ không có dấu phẩy, đọc phường, xã là {unit.name}.")
            people = [t for t in targets if t[1] == "people"]
            if len(codes) > 1 and len({t[2] for t in targets}) == 1:
                notes.append(f"{unit.name} được chia cho {len(codes)} đơn vị." + (
                    f" Toàn bộ dân số thuộc {self.communes[people[0][0]].name}, nơi khác chỉ nhận đất." if len(people) == 1 else ""))
        return self.answer(query, "exact" if len(codes) == 1 and not first.unknown else "ambiguous", street, targets, notes)

    @staticmethod
    def street(query, tokens, match):
        """What comes before the first unit. `Đảo Trường Sa` keeps its name."""
        island = match.start and match.start == match.name and tokens[match.start - 1].key == "dao"
        end = tokens[match.end - 1].end if island else tokens[match.start].start
        return re.sub(r"[\s,;|/(–-]+$", "", query[:end]).strip()


    def answer(self, query, status, street="", targets=(), note=()):
        candidates = {}
        for code, part, old in targets:
            c = self.communes[code]
            if code not in candidates:
                candidates[code] = {
                    "commune": c.name, "commune_code": code, "province": c.province.name, "province_code": c.province.code,
                    "address": ", ".join(filter(None, [street, c.name, c.province.name])),
                    "part": PARTS.get(part), "old": self.old_name(old)}
        found = next(iter(candidates.values())) if status in ("exact", "already_new") else {}
        return {"query": query, "status": status,
                **{k: found.get(k) for k in ("address", "commune", "commune_code", "province", "province_code")},
                "street": street, "candidates": list(candidates.values()), "note": note if isinstance(note, str) else " ".join(note)}

    def old_name(self, unit):
        if unit is None:
            return None
        d = getattr(unit, "district", unit)
        names = [getattr(unit, "into", unit).name] if unit is not d else []
        return ", ".join(names + [d.name, self.table["old_provinces"][d.province]])
