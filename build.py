#!/usr/bin/env python3
"""將 712 班學生基本資料與英文段考成績加密打包為單頁靜態網站 index.html。"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

DEFAULT_SCORES_XLSX = os.environ.get("SCORES_XLSX", "data/scores.xlsx")
DEFAULT_INFO_XLSX = os.environ.get("INFO_XLSX", "data/info.xlsx")
PBKDF2_ITERATIONS = 200_000


def read_first_sheet_rows(xlsx_path: str | Path) -> list[list[str | None]]:
    """使用標準庫解析 .xlsx 第一個工作表，無需安裝 openpyxl/pandas。"""
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(xlsx_path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("main:si", ns):
                texts = [
                    t.text or ""
                    for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                ]
                shared.append("".join(texts))

        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {r.attrib["Id"]: r.attrib["Target"] for r in rels}

        first_sheet = wb.find(".//main:sheet", ns)
        if first_sheet is None:
            raise ValueError(f"找不到工作表：{xlsx_path}")

        rid = first_sheet.attrib[
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        ]
        target = rel_map[rid]
        if not target.startswith("xl/"):
            target = "xl/" + target.lstrip("/")

        sheet_root = ET.fromstring(zf.read(target))
        rows: list[list[str | None]] = []
        for row in sheet_root.findall(".//main:sheetData/main:row", ns):
            row_dict: dict[int, str | None] = {}
            max_col = 0
            for cell in row.findall("main:c", ns):
                ref = cell.attrib.get("r", "")
                match = re.match(r"([A-Z]+)", ref)
                if not match:
                    continue
                col_idx = 0
                for ch in match.group(1):
                    col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
                max_col = max(max_col, col_idx)

                cell_type = cell.attrib.get("t")
                v_el = cell.find("main:v", ns)
                is_el = cell.find("main:is", ns)
                val: str | None = None
                if cell_type == "s" and v_el is not None and v_el.text is not None:
                    val = shared[int(v_el.text)]
                elif cell_type == "inlineStr" and is_el is not None:
                    val = "".join(
                        t.text or ""
                        for t in is_el.iter(
                            "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"
                        )
                    )
                elif v_el is not None:
                    val = v_el.text
                row_dict[col_idx] = val

            if max_col > 0:
                rows.append([row_dict.get(i) for i in range(1, max_col + 1)])
        return rows


def normalize_seat(raw: str | None) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    return str(int(digits)) if digits else ""


def normalize_phone(raw: str | None) -> str:
    return re.sub(r"\D", "", str(raw or ""))


def load_merged_students(scores_xlsx: str | Path, info_xlsx: str | Path) -> list[dict]:
    scores_rows = read_first_sheet_rows(scores_xlsx)
    info_rows = read_first_sheet_rows(info_xlsx)

    score_map: dict[str, dict] = {}
    for row in scores_rows[1:]:
        seat = normalize_seat(row[0] if len(row) > 0 else None)
        if not seat:
            continue
        name = str(row[1]).strip() if len(row) > 1 and row[1] else ""
        if not name:
            continue
        english = float(row[2])
        listening = float(row[3])
        combined = float(row[4]) if len(row) > 4 and row[4] is not None else round(
            english * 0.8 + listening * 0.2, 2
        )
        score_map[seat] = {
            "seat": seat,
            "name": name,
            "english": english,
            "listening": listening,
            "combined": round(combined, 1),
        }

    info_map: dict[str, dict] = {}
    for row in info_rows[1:]:
        seat = normalize_seat(row[0] if len(row) > 0 else None)
        if not seat:
            continue
        name = str(row[1]).strip() if len(row) > 1 and row[1] else ""
        phone = normalize_phone(row[3] if len(row) > 3 else None)
        if not phone:
            raise ValueError(f"座號 {seat} ({name}) 缺少家長聯絡電話")
        info_map[seat] = {"name": name, "phone": phone}

    if set(score_map.keys()) != set(info_map.keys()):
        only_scores = set(score_map) - set(info_map)
        only_info = set(info_map) - set(score_map)
        raise ValueError(f"兩份檔案座號不一致：僅成績表={only_scores}，僅基本資料={only_info}")

    students: list[dict] = []
    for seat in sorted(score_map.keys(), key=int):
        s = score_map[seat]
        i = info_map[seat]
        if s["name"] != i["name"]:
            raise ValueError(f"座號 {seat} 姓名不一致：{s['name']} vs {i['name']}")
        students.append({**s, "phone": i["phone"]})
    return students


def encrypt_record(class_code: str, student: dict) -> dict[str, str]:
    salt = os.urandom(16)
    iv = os.urandom(12)
    passphrase = f"{class_code}|{student['seat']}|{student['phone']}".encode("utf-8")
    key = hashlib.pbkdf2_hmac("sha256", passphrase, salt, PBKDF2_ITERATIONS, dklen=32)

    payload = {
        "seat": student["seat"],
        "name": student["name"],
        "english": student["english"],
        "listening": student["listening"],
        "combined": student["combined"],
    }
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(iv, plaintext, None)

    return {
        "s": base64.b64encode(salt).decode("ascii"),
        "i": base64.b64encode(iv).decode("ascii"),
        "c": base64.b64encode(ciphertext).decode("ascii"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="建立加密版 712 班英文成績查詢網頁")
    parser.add_argument("--scores", default=DEFAULT_SCORES_XLSX, help="段考成績 Excel 路徑")
    parser.add_argument("--info", default=DEFAULT_INFO_XLSX, help="學生基本資料 Excel 路徑")
    parser.add_argument("--class-code", default="712", help="班級代碼")
    parser.add_argument("--term", default="115學年度 第1學期 第2次段考", help="學期考次標籤")
    parser.add_argument("--exam-title", default="第二次段考 英文科", help="結果卡片考次標題")
    parser.add_argument("--expires-at", default="", help="自動截止時間 (ISO 8601，例如 2026-12-05T00:00:00+08:00)")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent / "index.html"),
        help="輸出 HTML 路徑",
    )
    args = parser.parse_args()

    students = load_merged_students(args.scores, args.info)
    count = len(students)
    max_seat = max(int(s["seat"]) for s in students)

    class_meta = {
        "classCode": args.class_code,
        "term": args.term,
        "examTitle": args.exam_title,
        "studentCount": count,
        "pbkdf2Iterations": PBKDF2_ITERATIONS,
        "expiresAt": args.expires_at or None,
        "averages": {
            "english": round(sum(s["english"] for s in students) / count, 2),
            "listening": round(sum(s["listening"] for s in students) / count, 2),
            "combined": round(sum(s["combined"] for s in students) / count, 2),
        },
    }

    encrypted_records = {
        s["seat"]: encrypt_record(args.class_code, s) for s in students
    }

    template_path = Path(__file__).resolve().parent / "template.html"
    html = template_path.read_text(encoding="utf-8")
    replacements = {
        "__TERM_LABEL__": args.term,
        "__CLASS_NAME__": f"{args.class_code}班",
        "__EXAM_TITLE__": args.exam_title,
        "__MAX_SEAT__": str(max_seat),
        "__STUDENT_COUNT__": str(count),
        "__CLASS_META_JSON__": json.dumps(class_meta, ensure_ascii=False),
        "__ENCRYPTED_RECORDS_JSON__": json.dumps(encrypted_records, ensure_ascii=False),
    }
    for key, val in replacements.items():
        html = html.replace(key, val)

    out_path = Path(args.out)
    out_path.write_text(html, encoding="utf-8")
    print(f"已產生加密成績查詢網站：{out_path}")
    print(f"共處理 {count} 位學生（座號 1–{max_seat}）")
    print(
        f"班級平均：英語 {class_meta['averages']['english']:.1f} / "
        f"英聽 {class_meta['averages']['listening']:.1f} / "
        f"合併 {class_meta['averages']['combined']:.1f}"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        sys.exit(1)
