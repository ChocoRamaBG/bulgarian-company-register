#!/usr/bin/env python3
"""Read a saved company again; stop when the page no longer gives its facts."""
from playwright.sync_api import sync_playwright

import collect
import store

if __name__ == "__main__":
    samples = [row["UIC_Query"] for row, _ in zip((row for row in store.rows() if row["Адрес"] and "ликвидация" not in row["Заглавие (Статус)"]), range(3))]
    with sync_playwright() as play:
        page = play.chromium.launch().new_context(locale="bg-BG").new_page()
        for uic in samples:
            try:
                found = collect.Register(page).read(uic)
            except Exception as error:  # A slow or busy register: try the next company.
                print(uic, type(error).__name__)
                continue
            row = store.company(found) if found else None
            if row and row["ЕИК/ПИК"] == uic and row["Населено място"] and row["Адрес"]:
                print("The page is read correctly:", uic, row["Фирма/Наименование"], "|", row["Населено място"], "|", row["Състояние към дата"])
                break
        else:
            raise SystemExit("The company page changed or does not answer; nothing was collected")
