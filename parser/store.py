"""The saved company records and lists. Companies only: never people."""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

csv.field_size_limit(2**31 - 1)
DATA = Path(__file__).resolve().parents[1] / "data"
NAME = "registry_agency_data_mega"
PART_BYTES = 20_000_000  # Small files keep each update of the repository small.
ACTIVITY = 500
CLOSED = "Заличен търговец/ЮЛНЦ"
FIELDS = ["UIC_Query", "URL", "Заглавие (Статус)", "Състояние към дата", "ЕИК/ПИК", "Фирмено дело", "Фирма/Наименование", "Правна форма",
          "Държава", "Област и Община", "Населено място", "Адрес", "Предмет на дейност"]
# The name of a sole trader is the name of a person.
PEOPLE = re.compile(r"едноличен търговец|физическо лице|упражняващ", re.I)

# Contacts are published inside the address and sometimes in the activity.
CONTACT_TAIL = re.compile(r"[\s,;]*(?<!\w)(?:тел(?:ефон)?(?:ен)?|факс|gsm|моб(?:илен)?|e-?mail|е-?мейл|имейл|адрес на електронна поща|електронна поща|интернет страница|уебсайт)\s*[.:№].*", re.I | re.S)
CONTACT = re.compile(r"\S*@\S*|(?:https?://|www\.)\S*|(?<![\w.])(?:\+|00)?[0-9][0-9 ()/-]{7,}[0-9](?![\w.])")


def valid_uic(value: str) -> bool:
    if not re.fullmatch(r"[0-9]{9}", value):
        return False
    digits = [int(char) for char in value]
    check = sum(digit * weight for digit, weight in zip(digits, range(1, 9))) % 11
    if check == 10:
        check = sum(digit * weight for digit, weight in zip(digits, range(3, 11))) % 11 % 10
    return check == digits[8]


def company(row: dict) -> dict | None:
    """The public company facts of a record, or None for people and empty pages.

    A struck-off entry keeps only its number and date: the title of a closed
    sole trader is a person's name. The empty form tells readers it is closed.
    """
    if "заличен" in (row.get("Заглавие (Статус)") or "").lower():
        return dict.fromkeys(FIELDS, "") | {"UIC_Query": row["UIC_Query"], "URL": row.get("URL") or "", "ЕИК/ПИК": row["UIC_Query"], "Заглавие (Статус)": CLOSED, "Състояние към дата": (row.get("Състояние към дата") or "").strip()}
    clean = {field: re.sub(r"[ \t]+", " ", (row.get(field) or "").strip()) for field in FIELDS}
    if not clean["Правна форма"] or PEOPLE.search(clean["Правна форма"]) or not (clean["Фирма/Наименование"] or clean["Заглавие (Статус)"]):
        return None
    for field in ("Адрес", "Предмет на дейност"):
        clean[field] = CONTACT.sub("", CONTACT_TAIL.sub("", clean[field])).strip(" ,;\n")
    clean["Предмет на дейност"] = clean["Предмет на дейност"][:ACTIVITY]
    return clean


def parts() -> list[Path]:
    found = []
    while True:
        path = DATA / (f"{NAME}.csv" if not found else f"{NAME}_part{len(found) + 1}.csv")
        if not path.is_file():
            return found
        found.append(path)


def rows():
    for path in parts():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            yield from csv.DictReader(handle)


def append(row: dict) -> None:
    existing = parts()
    path = existing[-1] if existing and existing[-1].stat().st_size < PART_BYTES else DATA / (f"{NAME}.csv" if not existing else f"{NAME}_part{len(existing) + 1}.csv")
    fresh = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS, lineterminator="\n")
        if fresh:
            writer.writeheader()
        writer.writerow(row)


def read_list(name: str) -> list[str]:
    path = DATA / name
    return path.read_text(encoding="utf-8").split() if path.is_file() else []


def add_to_list(name: str, value: str) -> None:
    with (DATA / name).open("a", encoding="utf-8") as handle:
        handle.write(value + "\n")


def state() -> dict:
    path = DATA / "state.json"
    return {"list_index": 0, "recheck_index": 0} | (json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {})


def save_state(value: dict) -> None:
    (DATA / "state.json.new").write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (DATA / "state.json.new").replace(DATA / "state.json")


def log(text: str) -> None:
    print(text, file=sys.stdout, flush=True)
