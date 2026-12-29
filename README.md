# Bulgarian company register

Company facts read from the public pages of the Commercial Register (Registry Agency, portal.registryagency.bg): name, UIC, legal form, status, registered address, activity and the date of the page.

Not saved: people (managers, partners, owners, sole traders), phone numbers, emails and personal identifiers.

- `data/registry_agency_data_mega*.csv` — the records. A company that moved or changed its name has a later row; the newest date is current. A row without a legal form and address means that the entry was struck off.
- `parser/collect.py` — first looks for newly registered companies, then continues the list, then reads saved companies again from the oldest.
- **Collect companies** runs on GitHub all the time: each run works about five hours, saves every 75 minutes and starts the next one. It reads one page at a time and waits when the register asks for a pause.

A registered address proves neither ownership of a property nor activity there. Check the official page before relying on a record.
