"""All names are invented."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import collect
import store

PAGE = [("1. ЕИК/ПИК", "106617365\nФирмено дело: 1/2004"), ("2. Фирма/Наименование", "ПРИМЕР"), ("3. Правна форма", "Дружество с ограничена отговорност"),
        ("5. Седалище и адрес на управление", "Държава: БЪЛГАРИЯ\nОбласт: Бургас, Община: Бургас\nНаселено място: гр. Бургас, п.к. 8000\nул. Първа № 1\nТел.: 0888123456\nАдрес на електронна поща: x@example.com"),
        ("6. Предмет на дейност", "Търговия"), ("7. Управители", "ТАЙНО ЛИЦЕ"), ("19. Съдружници", "ТАЙНО ЛИЦЕ")]


class Fake:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def read(self, uic):
        self.asked.append(uic)
        value = self.pages.get(uic)
        if isinstance(value, Exception):
            raise value
        return value


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "DATA", self.folder))
        self.enterContext(patch.object(collect, "PAUSE", 0))

    def record(self, uic, **changes):
        return collect.parse(uic, "ПРИМЕР ООД", "състояние към дата: 29.12.2026г.", PAGE) | changes

    def text(self):
        return "".join(path.read_text(encoding="utf-8") for path in self.folder.iterdir())

    def run_once(self, register, visits=10_000):
        left = iter(range(visits))
        collector = collect.Collector(register, lambda: next(left, None) is None)
        collector.run()
        return collector

    def test_only_company_facts_are_saved(self):
        row = store.company(self.record("106617365"))
        self.assertEqual((row["Адрес"], row["Населено място"], row["Състояние към дата"], row["Фирмено дело"]), ("ул. Първа № 1", "гр. Бургас, п.к. 8000", "29.12.2026г.", "1/2004"))
        store.append(row)
        for hidden in ("ТАЙНО", "0888", "example.com"):
            self.assertNotIn(hidden, self.text())
        old = store.company(self.record("106617365", **{"Адрес": "бул./ул. ХРИСТО БОТЕВ № 14, ет. 1 Телефон: 899155688, Адрес на електронна поща: a@b.bg", "Предмет на дейност": "Търговия, тел. 0888 123 456"}))
        self.assertEqual((old["Адрес"], old["Предмет на дейност"]), ("бул./ул. ХРИСТО БОТЕВ № 14, ет. 1", "Търговия"))
        self.assertIsNone(store.company(self.record("106617365", **{"Правна форма": "Едноличен търговец"})))

    def test_list_new_companies_and_changes(self):
        numbers = [f"{n:09d}" for n in range(203000000, 203000200) if store.valid_uic(f"{n:09d}")]
        (self.folder / "known_uics.txt").write_text(numbers[2] + "\n")
        pages = {numbers[2]: self.record(numbers[2]), numbers[4]: self.record(numbers[4], **{"Правна форма": "Едноличен търговец"})}
        self.run_once(Fake(pages), 400)
        self.assertEqual([row["UIC_Query"] for row in store.rows()], [numbers[2]])
        self.assertIn(numbers[4], store.read_list("skipped_uics.txt"))
        self.assertEqual(store.state()["list_index"], 1)
        # A number that was free gets a company, and the first one moves away.
        pages |= {numbers[7]: self.record(numbers[7]), numbers[2]: self.record(numbers[2], **{"Адрес": "ул. Втора № 2"})}
        with patch.object(collect, "NEW_GAP", 20):
            counts = self.run_once(Fake(pages), 700).counts
        self.assertEqual((counts["new"], counts["changed"]), (1, 1))
        self.assertEqual([row["Адрес"] for row in store.rows() if row["UIC_Query"] == numbers[2]], ["ул. Първа № 1", "ул. Втора № 2"])

    def test_struck_off_company_keeps_no_name(self):
        (self.folder / "known_uics.txt").write_text("106617365\n")
        store.append(store.company(self.record("106617365")))
        gone = self.record("106617365", **{"Заглавие (Статус)": "ЕТ ТАЙНО ЛИЦЕ - Заличен търговец/ЮЛНЦ", "Състояние към дата": "30.12.2026г.", "Правна форма": ""})
        self.assertEqual(self.run_once(Fake({"106617365": gone}), 90).counts["closed"], 1)
        last = list(store.rows())[-1]
        self.assertEqual((last["ЕИК/ПИК"], last["Правна форма"], last["Адрес"], last["Състояние към дата"]), ("106617365", "", "", "30.12.2026г."))
        self.assertNotIn("ТАЙНО", self.text())
        self.assertEqual(self.run_once(Fake({}), 90).register.asked.count("106617365"), 0)

    def test_errors_and_pauses_are_not_empty_pages(self):
        (self.folder / "known_uics.txt").write_text("106617365\n")
        self.run_once(Fake({"106617365": TimeoutError()}), 90)
        self.assertNotIn("106617365", store.read_list("skipped_uics.txt"))
        store.save_state({"list_index": 0, "recheck_index": 0})
        self.run_once(Fake({"106617365": collect.LimitReached()}), 90)
        self.assertEqual(store.state()["list_index"], 0)

    def test_parts_stay_small(self):
        with patch.object(store, "PART_BYTES", 900):
            for _ in range(6):
                store.append(store.company(self.record("106617365")))
        self.assertGreater(len(store.parts()), 1)
        self.assertEqual(len(list(store.rows())), 6)


if __name__ == "__main__":
    unittest.main()
