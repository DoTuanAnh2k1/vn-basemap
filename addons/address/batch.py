#!/usr/bin/env python3
"""Convert the addresses of a CSV file. Needs Python only.

    python3 addons/address/batch.py customers.csv converted.csv
    python3 addons/address/batch.py customers.csv converted.csv --column street --column ward --column district --column province

The input is UTF-8, or UTF-16 as Excel saves "Unicode Text". The output is UTF-8 with a BOM, which Excel needs.
"""
import argparse
import csv
import io
import sys

from convert import Converter, fold

ADDRESS = {"dia chi", "diachi", "address", "dia chi cu", "full address", "dia chi day du"}
COLUMNS = ["trang_thai", "dia_chi_moi", "xa_moi", "ma_xa", "tinh_moi", "ma_tinh", "kha_nang", "ghi_chu"]


class BadInput(ValueError):
    def __init__(self, text, columns=()):
        super().__init__(text)
        self.columns = columns  # of the file, when one has to be chosen


def text_of(raw):
    head = raw.peek(2)[:2] if hasattr(raw, "peek") else raw.getvalue()[:2]
    return io.TextIOWrapper(raw, encoding="utf-16" if head in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", newline="")


def choose(header, columns):
    names = [h.strip() for h in header]
    if columns:
        missing = [c for c in columns if c.strip() not in names]
        if missing:
            raise BadInput(f"Không có cột {', '.join(missing)}. Các cột trong file: {', '.join(names)}.", names)
        return [names.index(c.strip()) for c in columns]
    found = [i for i, n in enumerate(names) if fold(n) in ADDRESS]
    if len(found) == 1:
        return found
    if len(names) == 1:
        return [0]
    raise BadInput(f"Không rõ cột địa chỉ, hãy chọn bằng column. Các cột trong file: {', '.join(names)}.", names)


def convert_csv(raw, converter, columns, settle=None):
    """Yield the output in pieces. `raw` is a binary file; it is read as the output is consumed."""
    text = text_of(raw)
    try:
        if raw.seekable():  # find a wrong encoding before the first row is out
            while text.read(1 << 16):
                pass
            text.detach()
            raw.seek(0)
            text = text_of(raw)
        line = text.readline()
        if not line.strip():
            raise BadInput("File trống.")
        delimiter = max(",;\t", key=line.count)
        while line.count('"') % 2:  # a line break inside a quoted column name
            more = text.readline()
            if not more:
                raise BadInput("Dòng tiêu đề không hợp lệ.")
            line += more
        header = next(csv.reader(io.StringIO(line, newline=""), delimiter=delimiter))
        chosen = choose(header, columns)
        out = io.StringIO(newline="")
        writer = csv.writer(out, delimiter=delimiter)
        out.write("﻿")
        writer.writerow(header + COLUMNS)
        for row in csv.reader(text, delimiter=delimiter):
            if not row:
                continue
            a = converter.convert(", ".join(row[i].strip() for i in chosen if i < len(row) and row[i].strip()))
            if settle:
                a = settle(a)
            several = " | ".join(c["address"] + (f" ({c['part']})" if c["part"] else "") for c in a["candidates"]) \
                if len(a["candidates"]) > 1 or not a["address"] else ""
            row += [""] * (len(header) - len(row))
            writer.writerow(row + [a["status"], a["address"], a["commune"], a["commune_code"], a["province"],
                                   a["province_code"], several, a["note"]])
            if out.tell() > 1 << 15:
                yield out.getvalue().encode()
                out.seek(0)
                out.truncate()
        yield out.getvalue().encode()
    except UnicodeError:
        raise BadInput("File không phải UTF-8. Trong Excel, chọn Lưu thành, CSV UTF-8.") from None
    except csv.Error as e:
        raise BadInput(f"CSV không hợp lệ: {e}.") from None
    finally:
        text.detach()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--column", action="append", default=[], help="column with the address, or several from street to province")
    args = p.parse_args()
    try:
        with open(args.input, "rb") as src:
            pieces = convert_csv(src, Converter(), args.column)
            first = next(pieces)  # nothing is written when the input is refused
            with open(args.output, "wb") as out:
                out.write(first)
                out.writelines(pieces)
    except (BadInput, OSError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
