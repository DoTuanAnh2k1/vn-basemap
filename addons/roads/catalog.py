"""Identify supported traffic sign codes. Keep the survey tag and flag ambiguity."""
import json
from pathlib import Path
import re

SIGNS = json.loads((Path(__file__).parent / "www/signs.json").read_text(encoding="utf8"))
CODE = re.compile(r"(?:VN:)?(DP|P)\.?([0-9]{3})([a-z]?)(?:\[([0-9]+)\])?", re.I)


def describe(raw, speed=None):
    match = CODE.fullmatch(raw.strip())
    if not match:
        return {"sign_check": "unmapped"}
    prefix, number, suffix, value = match.groups()
    code = f"{prefix.upper()}.{number}{suffix.lower()}"
    if code not in SIGNS:
        return {"sign_check": "unmapped"}
    result = dict(sign_code=code, sign_label=SIGNS[code], sign_standard="QCVN 41:2024/BGTVT")
    if code == "P.127":
        if value and speed and value != str(speed):
            result["sign_check"] = "speed_conflict"
        elif not re.fullmatch(r"[1-9][0-9]*", str(value or speed)):
            result["sign_check"] = "verify_speed"
    elif value:
        result["sign_check"] = "verify_value"
    return result
