"""Tests of addons/address. Python only:

    python3 -m unittest addons/tests/test_address.py

The expected answers come from the resolutions of the National Assembly Standing Committee of
16 June 2025, quoted as number/clause.
"""
import csv
import http.client
import io
import json
import os
import sys
import threading
import unicodedata
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "address"))
import batch  # noqa: E402
import geocode  # noqa: E402
import server  # noqa: E402
from convert import Converter  # noqa: E402

TODAY = "2026-12-23"
C = Converter(today=TODAY)

EXACT = [
    # Merged
    ("Phường Bến Nghé, Quận 1, Thành phố Hồ Chí Minh", "Phường Sài Gòn, Thành phố Hồ Chí Minh"),  # 1685/1
    ("Phường Phạm Ngũ Lão, Quận 1, TP. Hồ Chí Minh", "Phường Bến Thành, Thành phố Hồ Chí Minh"),  # 1685/3
    ("Phường Linh Trung, Thành phố Thủ Đức, TP.HCM", "Phường Linh Xuân, Thành phố Hồ Chí Minh"),  # 1685/70
    ("Thị trấn Tân Thạnh, huyện Tân Thạnh, tỉnh Long An", "Xã Tân Thạnh, Tỉnh Tây Ninh"),  # 1682/15
    ("Xã Mỹ Hưng, Huyện Quảng Hòa, Tỉnh Cao Bằng", "Xã Phục Hòa, Tỉnh Cao Bằng"),  # 1657/38
    ("Xã Phú Thịnh, Huyện Yên Sơn, Tỉnh Tuyên Quang", "Xã Thái Bình, Tỉnh Tuyên Quang"),  # 1684/28
    # Two names that differ by diacritics only
    ("Thị trấn Ba Tơ, Huyện Ba Tơ, Tỉnh Quảng Ngãi", "Xã Ba Tơ, Tỉnh Quảng Ngãi"),  # 1677/45
    ("Xã Ba Tô, Huyện Ba Tơ, Tỉnh Quảng Ngãi", "Xã Ba Tô, Tỉnh Quảng Ngãi"),  # 1677/43
    # Renamed
    ("Xã Krông Na, Huyện Buôn Đôn, Tỉnh Đắk Lắk", "Xã Buôn Đôn, Tỉnh Đắk Lắk"),  # 1660
    ("Xã Bà Gia, Huyện Đạ Huoai, Tỉnh Lâm Đồng", "Xã Đạ Huoai 3, Tỉnh Lâm Đồng"),  # 1671
    # Unchanged, in a province that changed or not
    ("Xã Thạnh An, Huyện Cần Giờ, TP. Hồ Chí Minh", "Xã Thạnh An, Thành phố Hồ Chí Minh"),  # 1685/164
    ("Phường Thới Hòa, Thành phố Bến Cát, Tỉnh Bình Dương", "Phường Thới Hòa, Thành phố Hồ Chí Minh"),  # 1685/164
    # Changed again in 2026: province 39/2026/QH16, ward 388/NQ-UBTVQH16
    ("Thị trấn Bố Hạ, Huyện Yên Thế, Tỉnh Bắc Giang", "Phường Bố Hạ, Thành phố Bắc Ninh"),  # 1658/52
    # A district that became one unit
    ("Huyện Lý Sơn, Quảng Ngãi", "Đặc khu Lý Sơn, Tỉnh Quảng Ngãi"),  # 1677/91
    ("Xã Lại Sơn, Huyện Kiên Hải, Kiên Giang", "Đặc khu Kiên Hải, Tỉnh An Giang"),  # 1654/94
]

# {new commune: part of the old one}
SPLIT = [
    ("Phường Đa Kao, Quận 1, TP.HCM", {"Phường Sài Gòn", "Phường Tân Định"}),  # 1685/1, 2
    ("Phường Nguyễn Thái Bình, Quận 1, TP.HCM", {"Phường Sài Gòn", "Phường Bến Thành"}),  # 1685/1, 3
    ("Phường Cầu Ông Lãnh, Quận 1, TP.HCM", {"Phường Bến Thành", "Phường Cầu Ông Lãnh"}),  # 1685/3, 4
    ("Xã Đặng Xá, Huyện Gia Lâm, Hà Nội", {"Xã Thuận An", "Xã Phù Đổng"}),  # 1656/110, 112
    ("Xã Hòa Thắng, Huyện Bắc Bình, Bình Thuận", {"Xã Hồng Thái", "Xã Hòa Thắng"}),  # 1671/46, 51
]

SOVEREIGN = [
    # 1659/92 and 1667/65
    ("Huyện Hoàng Sa, Thành phố Đà Nẵng", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
    ("huyen Hoang Sa, Da Nang", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
    ("H. Hoàng Sa, TP. Đà Nẵng, Việt Nam", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
    ("Huyện Hoàng Sa", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
    ("Xã Song Tử Tây, Huyện Trường Sa, Tỉnh Khánh Hòa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Xã Sinh Tồn, Huyện Trường Sa, Tỉnh Khánh Hòa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Thị trấn Trường Sa, Huyện Trường Sa, Tỉnh Khánh Hòa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("TT Truong Sa, H Truong Sa, Khanh Hoa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Huyện Trường Sa, Khánh Hòa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Xã Sinh Tồn, Khánh Hòa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Huyện đảo Hoàng Sa, Đà Nẵng", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
    ("Quần đảo Hoàng Sa, Đà Nẵng", "Quần đảo Hoàng Sa, Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
    ("Đảo Trường Sa Lớn, huyện đảo Trường Sa, tỉnh Khánh Hòa", "Đảo Trường Sa Lớn, Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Đảo Sinh Tồn Đông, Huyện Trường Sa, Khánh Hòa", "Đảo Sinh Tồn Đông, Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
    ("Đảo Song Tử Tây, Huyện Trường Sa, Khánh Hòa", "Đảo Song Tử Tây, Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
]


def plain(s):
    s = unicodedata.normalize("NFD", s.lower()).replace("đ", "d")
    return "".join(c for c in s if not unicodedata.combining(c))


def communes(answer):
    return {c["commune"] for c in answer["candidates"]}


class Convert(unittest.TestCase):
    def exact(self, q, address):
        a = C.convert(q)
        self.assertEqual((a["status"], a["address"]), ("exact", address), q)
        self.assertEqual(len(a["candidates"]), 1, q)
        return a

    def test_whole_units(self):
        for q, address in EXACT:
            with self.subTest(q):
                self.exact("12 Lê Lợi, " + q, "12 Lê Lợi, " + address)

    def test_without_diacritics(self):
        for q, address in EXACT:
            if "Ba T" in q:
                continue
            with self.subTest(q):
                self.exact(plain(q), address)
        self.assertEqual(communes(C.convert("xa ba to, huyen ba to, quang ngai")), {"Xã Ba Tô"})
        self.assertEqual(communes(C.convert("ba to, ba to, quang ngai")), {"Xã Ba Tơ", "Xã Ba Tô"})

    def test_split_units_are_never_settled(self):
        for q, expected in SPLIT:
            with self.subTest(q):
                a = C.convert("12 Lê Lợi, " + q)
                self.assertEqual(a["status"], "ambiguous")
                self.assertIsNone(a["address"])
                self.assertIsNone(a["commune"])
                self.assertEqual(communes(a), expected)
        # The whole population in one of them is said, not decided.
        a = C.convert("Xã Đặng Xá, Huyện Gia Lâm, Hà Nội")
        self.assertEqual({c["commune"]: c["part"] for c in a["candidates"]}["Xã Thuận An"],
                         "một phần diện tích, toàn bộ dân số")
        self.assertIn("Xã Thuận An", a["note"])

    def test_hoang_sa_and_truong_sa(self):
        for q, address in SOVEREIGN:
            with self.subTest(q):
                a = self.exact(q, address)
                self.assertEqual(a["commune_code"], "20333" if "Hoàng Sa" in address else "22736")
        for q, address in (("Đặc khu Hoàng Sa, Đà Nẵng", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
                           ("dac khu truong sa, tinh khanh hoa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
                           ("Đặc khu Trường Sa", "Đặc khu Trường Sa, Tỉnh Khánh Hòa")):
            with self.subTest(q):
                a = C.convert(q)
                self.assertEqual((a["status"], a["address"]), ("already_new", address))

    def test_abbreviations(self):
        for q in ("12 Lê Lợi, P. Bến Nghé, Q.1, TP.HCM", "12 Lê Lợi, P.Bến Nghé, Q1, TPHCM", "12 Lê Lợi, F Bến Nghé Q1 HCM",
                  "12 Lê Lợi - P. Bến Nghé - Q. 1 - Tp. Hồ Chí Minh", "12 Lê Lợi; Phường Bến Nghé; Quận 01; Sài Gòn",
                  "12 Lê Lợi, phường Bến Nghé (cũ), quận 1, TP Hồ Chí Minh, Việt Nam", "12 Lê Lợi, P.Bến Nghé, Q.1",
                  "12 Lê Lợi, Ben Nghe Ward, District 1, Ho Chi Minh City, Vietnam",
                  "12 Lê Lợi, Bến Nghé, Quận 1, Hồ Chí Minh 700000", "12 Lê Lợi Bến Nghé Quận 1 Hồ Chí Minh"):
            with self.subTest(q):
                self.exact(q, "12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh")
        self.exact("TT. Tân Thạnh, H. Tân Thạnh, T. Long An", "Xã Tân Thạnh, Tỉnh Tây Ninh")
        self.exact("X. Hoà Hiệp, H.Xuyên Mộc, BRVT", "Xã Hòa Hiệp, Thành phố Hồ Chí Minh")  # 1685/164
        self.exact("P. Ba Ngòi, TX. Cam Ranh, Khánh Hoà", "Phường Ba Ngòi, Tỉnh Khánh Hòa")  # was a town until 2010

    def test_numbered_wards(self):
        # 1685/5: wards 1, 2, 3, 5 and part of 4 of district 3 form Ban Co.
        for q in ("Phường 1, Quận 3, TP.HCM", "P1 Q3 TPHCM", "P.01, Q.03, HCM", "phuong 1 quan 3 tp hcm", "F1, Q3, HCM"):
            with self.subTest(q):
                self.exact(q, "Phường Bàn Cờ, Thành phố Hồ Chí Minh")
        # A bare number is a house number, not a ward.
        self.assertEqual(C.convert("1, Quận 3, TP.HCM")["status"], "ambiguous")

    def test_same_name_in_several_districts(self):
        a = C.convert("Phường 1, TP.HCM")
        self.assertEqual(a["status"], "ambiguous")
        self.assertGreater(len(a["candidates"]), 5)
        self.assertIn("Phường Bàn Cờ", communes(a))
        # Two districts of Long An, two answers. 1682
        self.assertEqual(communes(C.convert("Xã Tân Thành, Long An")),
                         {"Xã Mộc Hóa", "Xã Nhơn Ninh", "Xã Mỹ Thạnh", "Xã Thủ Thừa"})
        # Xã and thị trấn of one name in one district, both merged into the same commune. 1656/112
        self.exact("Yên Viên, Gia Lâm, Hà Nội", "Xã Phù Đổng, Thành phố Hà Nội")

    def test_district_missing(self):
        self.exact("Phường Bến Nghé, TP.HCM", "Phường Sài Gòn, Thành phố Hồ Chí Minh")
        self.exact("Phường Linh Trung, Quận Thủ Đức, TP.HCM", "Phường Linh Xuân, Thành phố Hồ Chí Minh")
        self.exact("Phường Thảo Điền, Quận 2, TP.HCM", "Phường An Khánh, Thành phố Hồ Chí Minh")  # 1685/78
        self.exact("Phường Vĩnh Ninh, Thành phố Huế, Tỉnh Thừa Thiên Huế", "Phường Thuận Hóa, Thành phố Huế")  # 1675

    def test_ward_missing(self):
        a = C.convert("36 Hàng Bài, Hoàn Kiếm, Hà Nội")
        self.assertEqual(a["status"], "ambiguous")
        self.assertLessEqual({"Phường Hoàn Kiếm", "Phường Cửa Nam"}, communes(a))
        a = C.convert("5 Lê Lợi, Quận 1, TP.HCM")
        self.assertEqual((a["status"], communes(a)), ("ambiguous", {
            "Phường Sài Gòn", "Phường Tân Định", "Phường Bến Thành", "Phường Cầu Ông Lãnh"}))
        self.assertIn("phường", a["note"])

    def test_already_new(self):
        for q, address in (("12 Lê Lợi, Phường Sài Gòn, TP.HCM", "12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh"),
                           ("phuong ban co, tp ho chi minh", "Phường Bàn Cờ, Thành phố Hồ Chí Minh"),
                           ("Xã Tân Thạnh, Tây Ninh", "Xã Tân Thạnh, Tỉnh Tây Ninh"),
                           ("Xã Tân Thành, Tây Ninh", "Xã Tân Thành, Tỉnh Tây Ninh"),
                           ("Phường 1 Bảo Lộc, Lâm Đồng", "Phường 1 Bảo Lộc, Tỉnh Lâm Đồng"),
                           # The name before the change of 2026
                           ("Xã Bố Hạ, tỉnh Bắc Ninh", "Phường Bố Hạ, Thành phố Bắc Ninh")):
            with self.subTest(q):
                a = C.convert(q)
                self.assertEqual((a["status"], a["address"]), ("already_new", address))
        # An old ward of the same name went elsewhere: the answer says so.
        a = C.convert("Phường Cầu Ông Lãnh, TP.HCM")
        self.assertEqual((a["status"], a["commune"]), ("already_new", "Phường Cầu Ông Lãnh"))
        self.assertEqual(communes(a), {"Phường Cầu Ông Lãnh", "Phường Bến Thành"})
        self.assertIn("Phường Bến Thành", a["note"])

    def test_not_found(self):
        for q in ("", "   ", "12 Lê Lợi", "Paris, France", "Phường Không Có, Quận 1, TP.HCM", "Tỉnh Bình Dương", ",,,", "?" * 5000):
            with self.subTest(q[:40]):
                a = C.convert(q)
                self.assertEqual((a["status"], a["address"]), ("not_found", None))

    def test_a_name_is_not_read_as_a_smaller_one(self):
        # Đắk Lắk is not the district Lắk, Đà Lạt not the commune Lát, Thủ Đức not the ward Đúc.
        self.exact("Phường Tân Lập, Buôn Mê Thuột, Đắk Lắk", "Phường Tân Lập, Tỉnh Đắk Lắk")
        a = C.convert("Đà Lạt")
        self.assertEqual((a["status"], len(a["candidates"])), ("ambiguous", 5))
        self.assertGreater(len(C.convert("TP Thủ Đức")["candidates"]), 5)
        for q in ("Khánh Hòa", "12 Lê Lợi, Long An"):
            self.assertEqual(C.convert(q)["status"], "not_found", q)

    def test_old_district_with_the_name_of_a_new_commune(self):
        self.exact("Phường Tân An, Hội An, Đà Nẵng", "Phường Hội An Tây, Thành phố Đà Nẵng")
        self.exact("phuong tan an hoi an quang nam", "Phường Hội An Tây, Thành phố Đà Nẵng")
        a = C.convert("117 tran duy hung trung hoa cau giay ha noi")
        self.assertEqual(communes(a), {"Phường Yên Hòa", "Phường Thanh Xuân", "Phường Đại Mỗ"})  # 1656/22, 27, 38
        a = C.convert("Xã Mễ Trì, Từ Liêm, Hà Nội")  # Từ Liêm was divided in 2013
        self.assertEqual(a["status"], "ambiguous")
        self.assertIn("Từ Liêm", a["note"])

    def test_street_with_the_name_of_a_ward(self):
        for q in ("12 Trần Hưng Đạo, Hoàn Kiếm, Hà Nội", "5 phố Nguyễn Du, Hai Bà Trưng, Hà Nội"):
            self.assertEqual(C.convert(q)["status"], "ambiguous", q)
        self.exact("120 Trường Sa, P.17, Q. Bình Thạnh, HCM", "120 Trường Sa, Phường Gia Định, Thành phố Hồ Chí Minh")  # 1685/60
        self.assertEqual(communes(C.convert("120 Hoàng Sa, P. Đa Kao, Q1, HCM")), {"Phường Sài Gòn", "Phường Tân Định"})
        # A flat, not a ward
        self.assertEqual(C.convert("P1203 Tòa A, Quận 1, TP.HCM")["status"], "ambiguous")

    def test_ward_not_in_the_district(self):
        # Merged into Võ Thị Sáu in 2021
        a = C.convert("Phường 6, Quận 3, TP.HCM")
        self.assertEqual((a["status"], a["candidates"]), ("not_found", []))
        self.assertIn("Phường 6", a["note"])

    def test_roman_numerals(self):
        for q in ("Phường Hải Châu I, Quận Hải Châu, Đà Nẵng", "Phường Hải Châu 1, Quận Hải Châu, Đà Nẵng"):
            self.exact(q, "Phường Hải Châu, Thành phố Đà Nẵng")  # 1659

    def test_unknown_district_is_said(self):
        a = C.convert("Phường Bến Nghé, Quận Không Có, TP.HCM")
        self.assertEqual((a["status"], communes(a)), ("ambiguous", {"Phường Sài Gòn"}))
        self.assertIn("Quận Không Có", a["note"])

    def test_ward_merged_before_2025(self):
        # 1196/NQ-UBTVQH15: merged into Tân Tiến on 1 November 2024, then 1667.
        a = C.convert("Phường Phước Tiến, Thành phố Nha Trang, Khánh Hòa")
        self.assertEqual((a["status"], a["commune"]), ("exact", "Phường Nha Trang"))
        self.assertIn("Tân Tiến", a["note"])

    def test_changes_apply_from_their_date(self):
        q = "Thị trấn Bố Hạ, Huyện Yên Thế, Tỉnh Bắc Giang"
        self.assertEqual(Converter(today="2026-09-19").convert(q)["address"], "Xã Bố Hạ, Tỉnh Bắc Ninh")
        self.assertEqual(Converter(today="2026-09-20").convert(q)["address"], "Phường Bố Hạ, Thành phố Bắc Ninh")


class Table(unittest.TestCase):
    def test_totals(self):
        t = C.table
        self.assertEqual((len(t["provinces"]), len(t["communes"]), len(t["old_provinces"]), len(t["old_districts"])),
                         (34, 3321, 63, 696))
        self.assertEqual(len(t["old_communes"]), 10035)
        self.assertEqual({new for o in t["old_communes"].values() for new, _ in o[2]} |
                         {new for new in t["old_whole_districts"].values()}, set(t["communes"]))

    def test_every_old_unit(self):
        """The full official name gives back the units of the table, and nothing else."""
        t = C.table
        for code, (name, district, targets, _) in t["old_communes"].items():
            d, p = t["old_districts"][district]
            q = f"{name}, {d}, {t['old_provinces'][p]}"
            a = C.convert(q)
            self.assertEqual({c["commune_code"] for c in a["candidates"]}, {new for new, _ in targets}, (code, q))
            self.assertEqual(a["status"], "exact" if len(targets) == 1 else "ambiguous", (code, q))

    def test_every_new_unit(self):
        for code, commune in C.communes.items():
            q = f"{commune.name}, {commune.province.name}"
            a = C.convert(q)
            self.assertEqual((a["status"], a["commune_code"]), ("already_new", code), q)


def read_csv(data):
    text = data.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text), delimiter=";" if text.split("\n")[0].count(";") else ","))


class Batch(unittest.TestCase):
    def run_batch(self, data, columns=()):
        return b"".join(batch.convert_csv(io.BytesIO(data), C, list(columns)))

    def test_output(self):
        out = self.run_batch('Mã,Địa chỉ\n1,"12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM"\n2,"Phường Đa Kao, Quận 1, TP.HCM"\n3,\n'.encode())
        self.assertTrue(out.startswith(b"\xef\xbb\xbf"))
        rows = read_csv(out)
        self.assertEqual(rows[0], ["Mã", "Địa chỉ"] + batch.COLUMNS)
        first, second, third = (dict(zip(rows[0], r)) for r in rows[1:])
        self.assertEqual((first["trang_thai"], first["dia_chi_moi"], first["ma_xa"]),
                         ("exact", "12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh", "26740"))
        self.assertEqual((second["trang_thai"], second["dia_chi_moi"]), ("ambiguous", ""))
        self.assertEqual(second["kha_nang"], "Phường Tân Định, Thành phố Hồ Chí Minh (một phần) | "
                                             "Phường Sài Gòn, Thành phố Hồ Chí Minh (một phần)")
        self.assertEqual(third["trang_thai"], "not_found")

    def test_excel_input(self):
        table = "Địa chỉ;Ghi chú\nPhường Bến Nghé, Quận 1, TP.HCM;a\n"
        for data in (("﻿" + table).encode(), table.replace(";", "\t").encode("utf-16")):
            rows = read_csv(self.run_batch(data).replace(b"\t", b";"))
            self.assertEqual(rows[1][:3], ["Phường Bến Nghé, Quận 1, TP.HCM", "a", "exact"])

    def test_several_columns(self):
        out = self.run_batch("so_nha,phuong,quan,tinh\n5 Lê Lợi,Phường Bến Nghé,Quận 1,TP.HCM\n".encode(),
                             ["so_nha", "phuong", "quan", "tinh"])
        self.assertIn("5 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh", read_csv(out)[1])

    def test_errors(self):
        for data, columns in ((b"a,b\n1,2\n", []), (b"a,b\n1,2\n", ["c"]), (b"", []),
                              ("Địa chỉ\nPhường Bến Nghé".encode("utf-16-le")[:9], []), (b"dia chi\nHu\x8a\n", [])):
            with self.subTest(data), self.assertRaises(batch.BadInput):
                self.run_batch(data, columns)

    def test_streaming(self):
        """The first rows leave before the last ones are read."""
        def lines():
            yield b"dia chi\n"
            for i in range(200000):
                self.read = i
                yield b'"Phuong Ben Nghe, Quan 1, TP.HCM"\n'

        class Source(io.RawIOBase):
            data = lines()

            def readable(self):
                return True

            def readinto(self, b):
                line = next(self.data, b"")
                b[:len(line)] = line
                return len(line)
        chunks = batch.convert_csv(io.BufferedReader(Source()), C, [])
        for _ in range(3):
            next(chunks)
        self.assertLess(self.read, 50000)


class Fake(BaseHTTPRequestHandler):
    """Search and gis add-ons that know two streets of the old ward Đa Kao."""
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        if url.path == "/search":
            body = []
            if "Mai Thị Lựu" in q["q"] and "Tân Định" in q["q"]:
                body = [{"lon": "106.69", "lat": "10.79", "address": {"road": "Đường Mai Thị Lựu"}}]
            elif "Đinh Tiên Hoàng" in q["q"]:
                lon = "106.69" if "Tân Định" in q["q"] else "106.70"
                body = [{"lon": lon, "lat": "10.79", "address": {"road": "Đinh Tiên Hoàng"}}]
            elif "Lạc Đường" in q["q"]:  # an answer that is not the street asked for
                body = [{"lon": "106.70", "lat": "10.79", "address": {"road": "Lê Duẩn"}}]
        else:
            commune = "Phường Tân Định" if q["lon"] == "106.69" else "Phường Sài Gòn"
            body = {"features": [{"properties": {"commune": commune, "province": "Thành phố Hồ Chí Minh"}}]}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"


class Geocode(unittest.TestCase):
    def setUp(self):
        self.fake, url = serve(Fake)
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)
        self.locator = geocode.Locator(url, url)

    def ask(self, street, ward="Phường Đa Kao, Quận 1, TP.HCM"):
        return self.locator.settle(C.convert(f"{street}, {ward}"))

    def test_settled(self):
        a = self.ask("5 Mai Thị Lựu")
        self.assertEqual((a["status"], a["address"]), ("geocoded", "5 Mai Thị Lựu, Phường Tân Định, Thành phố Hồ Chí Minh"))
        self.assertEqual(len(a["candidates"]), 2)
        self.assertIn("bản đồ", a["note"])

    def test_not_settled(self):
        for street in ("5 Đinh Tiên Hoàng", "5 Lạc Đường", "Tòa nhà A"):
            with self.subTest(street):
                a = self.ask(street)
                self.assertEqual((a["status"], a["address"]), ("ambiguous", None))
        self.assertEqual(self.locator.settle(C.convert("Phường Đa Kao, Quận 1, TP.HCM"))["status"], "ambiguous")

    def test_add_ons_not_running(self):
        a = geocode.Locator("http://127.0.0.1:9", "http://127.0.0.1:9").settle(C.convert("5 Mai Thị Lựu, Phường Đa Kao, Quận 1, TP.HCM"))
        self.assertEqual(a["status"], "ambiguous")


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.url = serve(server.handler(C, geocode.Locator("", "")))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url + path) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_convert(self):
        status, a = self.get("/convert?q=" + urllib.parse.quote("Xã Sinh Tồn, Huyện Trường Sa, Khánh Hòa"))
        self.assertEqual((status, a["status"], a["address"]), (200, "exact", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"))

    def test_errors(self):
        self.assertEqual(self.get("/convert")[0], 400)
        self.assertEqual(self.get("/convert?q=" + "a" * 3000)[0], 400)
        self.assertEqual(self.get("/nothing")[0], 404)
        self.assertEqual(self.get("/health")[0], 200)

    def post(self, body, path="/batch", headers={}):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=60)
        self.addCleanup(c.close)
        c.request("POST", path, body, headers)
        r = c.getresponse()
        return r, r.read()

    def test_batch(self):
        n = 20000
        body = ("Địa chỉ\n" + '"Phường Bến Nghé, Quận 1, TP.HCM"\n' * n).encode()
        r, data = self.post(body, "/batch?column=" + urllib.parse.quote("Địa chỉ"))
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/csv; charset=utf-8"))
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), "*")  # the demo page is on another port
        rows = read_csv(data)
        self.assertEqual((len(rows), rows[-1][1]), (n + 1, "exact"))

    def test_batch_errors(self):
        r, data = self.post(b"a,b\n1,2\n")
        self.assertEqual(r.status, 400)
        self.assertIn("column", json.loads(data)["error"])
        self.assertEqual(json.loads(data)["columns"], ["a", "b"])
        r, data = self.post('"Số, đường", Tỉnh \n1,2\n'.encode(), "/batch?column=x")
        self.assertEqual(json.loads(data)["columns"], ["Số, đường", "Tỉnh"])
        r, data = self.post(b"")
        self.assertEqual(json.loads(data), {"error": "File trống."})
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=60)
        self.addCleanup(c.close)
        c.putrequest("POST", "/batch")
        c.putheader("Transfer-Encoding", "chunked")
        c.endheaders()
        self.assertEqual(c.getresponse().status, 411)

    def test_client_that_leaves(self):
        left, errors = threading.Event(), []
        self.server.handle_error = lambda *args: errors.append(sys.exc_info()[1])
        self.server.shutdown_request = lambda request: (type(self.server).shutdown_request(self.server, request), left.set())
        self.addCleanup(self.server.__dict__.pop, "handle_error")
        self.addCleanup(self.server.__dict__.pop, "shutdown_request")
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=60)
        c.request("POST", "/batch", ("Địa chỉ\n" + '"Phường Bến Nghé, Quận 1, TP.HCM"\n' * 100000).encode())
        c.getresponse().close()
        c.close()
        self.assertTrue(left.wait(10), "the conversion went on")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
