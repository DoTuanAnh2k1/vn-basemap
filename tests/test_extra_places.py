"""Names and evidence used for build/extra-places.tsv:  python3 -m unittest tests/test_extra_places.py"""
import csv
import os
import sys
import unicodedata
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "build"))
from pick_places import KINDS, NOT_PLACES, PROVINCES, Area, is_current, kind_of  # noqa: E402
from vn_names import plain, proper_words, same_name, tidy  # noqa: E402


class Names(unittest.TestCase):
    def test_tidy(self):
        for name, area, province, expected in [
            ("Thpt Mường Kim", (), None, "Trung học phổ thông Mường Kim"),
            ("Trường TH&THCS Hồ Thầu", (), None, "Trường Tiểu học và Trung học cơ sở Hồ Thầu"),
            ("Truong THPT Than Uyen", ["Huyện Than Uyên"], None, "Trường Trung học phổ thông Than Uyên"),
            ("Chợ Mường Tè Cho Muong Te", (), None, "Chợ Mường Tè"),
            ("Trường THPT Chu Văn An - Lai Châu", (), "Tỉnh Lai Châu", "Trường Trung học phổ thông Chu Văn An"),
            ("Bệnh viện Đa khoa tỉnh Lai Châu", (), None, "Bệnh viện Đa khoa tỉnh Lai Châu"),
            ("Chùa Khoái Nghiêm", (), None, "Chùa Khoái Nghiêm"),
            ("Uỷ Ban Nhân Dân Xã Bản Lang", (), None, "Ủy ban nhân dân xã Bản Lang"),
            ("Chùa Đại Hùng 大雄寺", (), None, "Chùa Đại Hùng"),
            ("Trường Tiểu học Hàn Quốc (한국학교)", (), None, "Trường Tiểu học Hàn Quốc"),
            ("Truong Nguyen Hue", (), None, None),
            ("Chợ ❤ Lớn", (), None, None),
        ]:
            self.assertEqual(tidy(name, area, province), expected)

    def test_same_name(self):
        self.assertEqual(same_name("Trường THPT Than Uyên"), same_name("Trung học phổ thông Than Uyên"))
        self.assertNotEqual(same_name("Trường THCS Than Uyên"), same_name("Trường THPT Than Uyên"))

    def test_proper_words(self):
        self.assertFalse(proper_words("Trường Mầm non thị trấn"))
        self.assertTrue(proper_words("Trường Mầm non Hoa Sen"))

    def test_kind(self):
        self.assertEqual(kind_of("Chợ Pắc Ta", ["shopping", "market"])[0], "marketplace")
        self.assertIsNone(kind_of("Phụ tùng ô tô", ["cultural_and_historic"]))
        self.assertIsNone(kind_of("Bệnh viện thú y", ["lifestyle_services", "veterinarian"]))


class Evidence(unittest.TestCase):
    def setUp(self):
        self.area = Area.__new__(Area)
        self.area.admin = [["Xã Than Uyên", "Tỉnh Lai Châu"]]
        self.area.units = [({"than uyen", "muong cang"}, {"than uyen"})]
        self.area.streets = {0: {"ly tu trong"}}
        self.area.provinces = {"lai chau", "ha tinh"}

    def test_evidence(self):
        for name, address, expected in [
            ("Trường THCS Mường Cang", "", "name"),
            ("Trường THCS Thị trấn Thạch Hà", "QL32", None),
            ("Trường Mầm non Hoa Sen", "12 Lý Tự Trọng", "street"),
            ("Trường Mầm non Hoa Sen", "Tỉnh Hà Tĩnh", None),
            ("Trường Mầm non Hoa Sen", "Xã Than Uyên", "address"),
            ("Trường Mầm non Hoa Sen", "QL32", ""),
        ]:
            self.assertEqual(self.area.evidence(0, name, address), expected, name)

    def test_former_offices(self):
        self.assertTrue(is_current("Ủy ban nhân dân xã Bình Lư", "Xã Bình Lư", "Tỉnh Lai Châu"))
        self.assertFalse(is_current("Ủy ban nhân dân xã Pha Mu", "Xã Mường Kim", "Tỉnh Lai Châu"))
        self.assertFalse(is_current("Ủy ban nhân dân huyện Tam Đường", "Xã Bình Lư", "Tỉnh Lai Châu"))


class File(unittest.TestCase):
    """The committed file, which people may also edit by hand."""

    def test_rows(self):
        with open(os.path.join(ROOT, "build", "extra-places.tsv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
        self.assertGreater(len(rows), 10_000)
        for r in rows:
            self.assertIn(r["kind"], KINDS)
            self.assertIn(r["province"], PROVINCES)
            self.assertFalse([c for c in r["name"] if c.isalpha() and not unicodedata.name(c).startswith("LATIN")], r)
            # Never in Hoang Sa or Truong Sa, whose names are not taken from here.
            self.assertTrue(102 < float(r["lon"]) < 109.5 and 8 < float(r["lat"]) < 23.5, r)
            self.assertFalse(NOT_PLACES.search(f" {plain(r['name'].removesuffix(' (cũ)'))} "), r)


if __name__ == "__main__":
    unittest.main()
