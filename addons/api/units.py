"""Provinces and communes with their official codes, from the table of addons/address."""
import datetime
import json
import os
import re

from convert import COMMUNE, HERE, PROVINCE, Unit, changes

VIETNAM = {"code": "VN", "name": "Việt Nam"}


def split(name, types):
    """("Xã", key of the rest), or (None, key) without a type. The key does not depend on how accents are typed."""
    kind = next((t for t in types if name.startswith(t + " ")), None)
    return kind, Unit.exact_key(name[len(kind) + 1:] if kind else name)


class Units:
    def __init__(self, today=None):
        with open(os.path.join(HERE, "table.json"), encoding="utf-8") as f:
            table = json.load(f)
        names = {**table["provinces"], **{code: name for code, (name, _) in table["communes"].items()}}
        names.update(changes(today or datetime.date.today().isoformat()))
        self.provinces = [{"code": code, "name": names[code]} for code in sorted(table["provinces"])]
        self.communes = {p["code"]: [] for p in self.provinces}
        for code, (_, province) in sorted(table["communes"].items()):
            self.communes[province].append({"code": code, "name": names[code]})
        self.by_name = {split(p["name"], PROVINCE)[1]: p for p in self.provinces}
        # No two communes of a province share a name, apart from their type.
        self.commune_by_name = {(province, split(c["name"], COMMUNE)[1]): c
                                for province, communes in self.communes.items() for c in communes}

    def province(self, name):
        """With or without its type: `Tỉnh Khánh Hòa`, `Khánh Hoà`. None when there is no such province."""
        return self.by_name.get(split(name, PROVINCE)[1])

    def commune(self, name, province):
        """With any type, which may be an earlier or later one: communes become wards."""
        kind, key = split(name, COMMUNE)
        return self.commune_by_name.get((province["code"], key)) if kind and province else None

    def in_address(self, address):
        """(commune, province) named in "Phố Lê Thái Tổ, Phường Hoàn Kiếm, Hà Nội, 11024, Việt Nam", or None for each."""
        parts = re.split(", *", address)[::-1]  # from the end: streets are named after provinces too
        for i, part in enumerate(parts):
            province = self.province(part)
            if province:
                return next(filter(None, (self.commune(p, province) for p in parts[i + 1:])), None), province
        return None, None

    def named(self, commune, province):
        """Both as {code, name}. A name that is not in the list stays, without a code."""
        p = province and (self.province(province) or {"code": None, "name": province})
        return commune and (self.commune(commune, p) or {"code": None, "name": commune}), p
