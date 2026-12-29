#!/usr/bin/env python3
"""Take over the earlier collection, keeping only company facts."""
import argparse
import csv
import json
import shutil
from pathlib import Path

import store

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    source = parser.parse_args().source
    if store.parts():
        raise SystemExit("The data folder already has records")
    kept, closed, people, empty = set(), 0, 0, []
    files = sorted(source.glob("registry_agency_data_mega*.csv"), key=lambda path: int(path.stem.rsplit("part", 1)[1]) if "part" in path.stem else 1)
    number, handle, writer = 0, None, None
    with (store.DATA / "skipped_uics.txt").open("w") as skipped:
        for path in files:
            with path.open(encoding="utf-8-sig", newline="") as reader:
                for row in csv.DictReader(reader):
                    clean = store.company(row)
                    if clean is None:
                        if (row.get("Правна форма") or "").strip():
                            people += 1
                            skipped.write(row["UIC_Query"] + "\n")
                        else:
                            empty.append(row["UIC_Query"])  # Read again later: the page may not have loaded.
                        continue
                    if handle is None or handle.tell() >= store.PART_BYTES:
                        if handle:
                            handle.close()
                        number += 1
                        handle = (store.DATA / (f"{store.NAME}.csv" if number == 1 else f"{store.NAME}_part{number}.csv")).open("w", encoding="utf-8", newline="")
                        writer = csv.DictWriter(handle, store.FIELDS, lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(clean)
                    kept.add(clean["UIC_Query"])
                    closed += clean["Заглавие (Статус)"] == store.CLOSED
    handle.close()
    shutil.copy(source / "100_percent_valid_uics.txt", store.DATA / "known_uics.txt")
    for uic in dict.fromkeys(empty):
        if uic not in kept:
            store.add_to_list("known_uics.txt", uic)
    store.save_state({"list_index": json.loads((source / "savegame_registry_agency.json").read_text())["priority_index"], "recheck_index": 0})
    print(f"Companies {len(kept) - closed}, struck off {closed}, sole traders left out {people}, empty pages to read again {len(empty)}, files {number}")
