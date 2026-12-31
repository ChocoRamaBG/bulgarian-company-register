#!/usr/bin/env python3
"""Read company pages of the Commercial Register, one at a time.

Order of work: 1) newly registered companies, 2) the numbers around every
number in known_uics.txt, 3) companies already saved, again from the oldest,
so that a move, a new name or a closed company is noticed. Nothing about people is saved.
"""
from __future__ import annotations

import argparse
import time

import store
from store import log

PAGE = "https://portal.registryagency.bg/CR/Reports/ActiveConditionTabResult?uic="
LIMIT_TEXT = "Достигнат е максимално допустимият брой заявки"
PAUSE = 10  # The register allows about six pages a minute.
WAITS = (60, 180, 600)  # When the register asks for a pause.
NEW_GAP = 400  # Valid numbers without a company before we stop looking for newer ones.
LABELS = {"UIC/PIC": "ЕИК", "ЕИК/ПИК": "ЕИК", "Company/Name": "Име", "Фирма/Наименование": "Име", "Legal form": "Форма", "Правна форма": "Форма",
          "Head office and registered office": "Адрес", "Седалище и адрес на управление": "Адрес", "Scope of business activity": "Дейност", "Предмет на дейност": "Дейност"}


class LimitReached(Exception):
    pass


def parse(uic: str, title: str, subtitle: str, fields: list[tuple[str, str]]) -> dict:
    """Only the listed company fields are looked at; the others are not kept."""
    row = {"UIC_Query": uic, "URL": PAGE + uic, "Заглавие (Статус)": title.strip(), "Състояние към дата": subtitle.split("състояние към дата:")[-1].strip()}
    for heading, text in fields:
        kind = LABELS.get(heading.split(". ", 1)[-1].strip())
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not kind or not lines:
            continue
        if kind == "ЕИК":
            row["ЕИК/ПИК"] = lines[0]
            row["Фирмено дело"] = next((line.split(":", 1)[1].strip() for line in lines[1:] if line.startswith("Фирмено дело:")), "")
        elif kind == "Име":
            row["Фирма/Наименование"] = " ".join(lines)
        elif kind == "Форма":
            row["Правна форма"] = " ".join(lines)
        elif kind == "Дейност":
            row["Предмет на дейност"] = "\n".join(lines)
        else:
            rest = []
            for line in lines:
                if line.startswith("Държава:"):
                    row["Държава"] = line.split(":", 1)[1].strip()
                elif line.startswith("Област:"):
                    row["Област и Община"] = line
                elif line.startswith("Населено място:"):
                    row["Населено място"] = line.split(":", 1)[1].strip()
                elif not line.lower().startswith(("тел", "факс", "адрес на електронна", "интернет", "email", "e-mail")):
                    rest.append(line)
            row["Адрес"] = ", ".join(rest)
    return row


class Register:
    def __init__(self, page):
        self.page = page

    def read(self, uic: str) -> dict | None:
        """The page's facts, or None when the number has no company."""
        for wait in (*WAITS, None):
            time.sleep(PAUSE)
            self.page.goto(PAGE + uic, wait_until="domcontentloaded", timeout=20_000)
            try:
                self.page.wait_for_selector(".field-container, .page-heading", timeout=5_000)
            except Exception:
                pass
            if LIMIT_TEXT not in self.page.content():
                break
            if wait is None:
                raise LimitReached
            log(f"The register asks for a pause: {wait} s")
            time.sleep(wait)
        title, subtitle, blocks = self.page.evaluate("""() => {
            const text = (node) => node ? node.innerText.trim() : '';
            return [text(document.querySelector('.page-heading-title')), text(document.querySelector('.page-heading-sub-title')),
                [...document.querySelectorAll('.field-container')].map((box) => [text(box.querySelector('.field-title')), [...box.querySelectorAll('.field-text')].map(text).filter(Boolean).join('\\n')])];
        }""")
        return parse(uic, title, subtitle, blocks) if title or blocks else None


class Collector:
    def __init__(self, register, finished):
        self.register, self.finished, self.state = register, finished, store.state()
        self.saved = {row["UIC_Query"]: {field: row[field] for field in ("Фирма/Наименование", "Правна форма", "Населено място", "Адрес", "Заглавие (Статус)")} for row in store.rows()}
        self.skipped = set(store.read_list("skipped_uics.txt"))
        self.failed = set(store.read_list("failed_uics.txt"))
        self.counts = {"new": 0, "changed": 0, "closed": 0, "no company": 0, "errors": 0}

    def visit(self, uic: str, again: bool = False) -> str:
        if not again and (uic in self.saved or uic in self.skipped):
            return "known"
        try:
            found = self.register.read(uic)
        except LimitReached:
            raise
        except Exception as error:
            self.counts["errors"] += 1
            log(f"{uic}: {type(error).__name__}")
            if not again and uic not in self.failed:  # One more try at the end of the list.
                self.failed.add(uic)
                store.add_to_list("failed_uics.txt", uic)
                store.add_to_list("known_uics.txt", uic)
            return "error"
        row = store.company(found) if found else None
        if row is None:
            if not again:
                store.add_to_list("skipped_uics.txt", uic)
                self.skipped.add(uic)
            self.counts["no company"] += 1
            return "person" if found else "empty"
        facts = {field: row[field] for field in ("Фирма/Наименование", "Правна форма", "Населено място", "Адрес", "Заглавие (Статус)")}
        if self.saved.get(uic) != facts:
            self.counts["closed" if row["Заглавие (Статус)"] == store.CLOSED else "changed" if uic in self.saved else "new"] += 1
            store.append(row)
            self.saved[uic] = facts
        return "company"

    def newest(self) -> None:
        number, gap = max((int(uic) for uic in self.saved if uic.startswith("20")), default=0), 0
        while number and gap < NEW_GAP and not self.finished():
            number += 1
            uic = f"{number:09d}"
            if store.valid_uic(uic):
                # A number that was free last time can have a company today.
                result = self.visit(uic, again=uic in self.skipped)
                gap = 0 if result in ("company", "person") else gap + 1

    def around_known(self) -> None:
        known = store.read_list("known_uics.txt")
        while self.state["list_index"] < len(known) and not self.finished():
            base = int(known[self.state["list_index"]][:9])
            for number in range(max(0, base - 30), base + 31):
                if self.finished():
                    return
                if store.valid_uic(f"{number:09d}"):
                    self.visit(f"{number:09d}")
            self.state["list_index"] += 1
            if self.state["list_index"] % 50 == 0:
                store.save_state(self.state)
                log(f"List: {self.state['list_index']} of {len(known)}; {self.counts}")

    def again(self) -> None:
        order = [uic for uic, facts in self.saved.items() if facts["Заглавие (Статус)"] != store.CLOSED]
        while order and not self.finished():
            self.visit(order[self.state["recheck_index"] % len(order)], again=True)
            self.state["recheck_index"] = (self.state["recheck_index"] + 1) % len(order)

    def run(self) -> None:
        try:
            for step in (self.newest, self.around_known, self.again):
                step()
        except LimitReached:
            log("The register still asks for a pause; continuing in the next run")
        finally:
            store.save_state(self.state)
            log(f"{self.counts}; saved companies: {len(self.saved)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=75)
    args = parser.parse_args()
    end = time.monotonic() + args.minutes * 60
    from playwright.sync_api import sync_playwright
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_context(locale="bg-BG", extra_http_headers={"Accept-Language": "bg-BG,bg;q=0.9"}).new_page()
        Collector(Register(page), lambda: time.monotonic() >= end).run()
        browser.close()


if __name__ == "__main__":
    main()
