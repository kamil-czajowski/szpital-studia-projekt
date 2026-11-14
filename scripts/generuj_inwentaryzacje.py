#!/usr/bin/env python3
"""Generuje tabele inwentaryzacji w docs/01-inwentaryzacja-aktywow.md z pliku CSV.

Źródłem prawdy jest inwentaryzacja/aktywa.csv. Skrypt:
  1. sprawdza, czy klasa krytyczności każdego aktywa zgadza się z regułą
     z dokumentu (S=3 -> K1; S=2 lub I=3 lub A=3 -> K2; max(C,I,A)=2 -> K3; reszta K4),
  2. wstawia podsumowanie i tabele między znaczniki INWENTARYZACJA:START/END.

Użycie:
    python3 scripts/generuj_inwentaryzacje.py          # walidacja + aktualizacja dokumentu
    python3 scripts/generuj_inwentaryzacje.py --check  # tylko walidacja (kod wyjścia 1 przy błędach)
"""

from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "inwentaryzacja" / "aktywa.csv"
DOC_PATH = ROOT / "docs" / "01-inwentaryzacja-aktywow.md"
START = "<!-- INWENTARYZACJA:START -->"
END = "<!-- INWENTARYZACJA:END -->"

ZONES = {
    "Z0": "Internet i podmioty zewnętrzne",
    "Z1": "IT szpitala",
    "Z2": "IDMZ",
    "Z3": "Usługi centralne OT",
    "Z4": "Nadzór i inżynieria",
    "Z5": "HVAC krytyczny",
    "Z6": "Gazy medyczne",
    "Z7": "Zasilanie gwarantowane",
    "Z8": "HVAC ogólny",
    "Z9": "Kontrola dostępu",
    "Z10": "Monitoring i Edge AI",
    "Z11": "Zarządzanie siecią",
}
BADGE = {"K1": "🔴 K1", "K2": "🟠 K2", "K3": "🟡 K3", "K4": "🟢 K4"}
LEVELS = ["K1", "K2", "K3", "K4"]


def expected_class(row: dict[str, str]) -> str:
    c, i, a, s = (int(row[k]) for k in ("C", "I", "A", "S"))
    if s == 3:
        return "K1"
    if s == 2 or i == 3 or a == 3:
        return "K2"
    if max(c, i, a) == 2:
        return "K3"
    return "K4"


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


BOUNDARY = "Granice stref"


def primary_zone(zone: str) -> str:
    # Urządzenia na granicy kilku stref ("Z0/Z1/Z2", "Z3–Z10") liczymy osobno.
    if "/" in zone or "–" in zone:
        return BOUNDARY
    return zone.strip()


def zone_order(zone: str) -> int:
    return 99 if zone == BOUNDARY else int(zone[1:])


def render(rows: list[dict[str, str]]) -> str:
    out: list[str] = []
    total = Counter(r["krytycznosc"] for r in rows)
    out.append(f"**Liczba pozycji (klas aktywów): {len(rows)}** — " + ", ".join(
        f"{BADGE[k]}: {total.get(k, 0)}" for k in LEVELS))
    out.append("")

    out.append("#### Podsumowanie: strefy × krytyczność")
    out.append("")
    out.append("| Strefa | " + " | ".join(LEVELS) + " | Razem |")
    out.append("|---|" + "---:|" * (len(LEVELS) + 1))
    per_zone: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        per_zone[primary_zone(r["strefa"])][r["krytycznosc"]] += 1
    for z in sorted(per_zone, key=zone_order):
        cnt = per_zone[z]
        label = f"{z} (zapory, przełączniki)" if z == BOUNDARY else f"{z} {ZONES.get(z, '')}"
        out.append(f"| {label} | " + " | ".join(
            str(cnt.get(k, 0) or "·") for k in LEVELS) + f" | {sum(cnt.values())} |")
    out.append("")

    out.append("#### Tabela inwentaryzacji")
    out.append("")
    out.append("| ID | Aktywo | Szt. | Purdue | Strefa | Protokoły / porty | C | I | A | S | Krytyczność | MTD |")
    out.append("|---|---|---:|---|---|---|:-:|:-:|:-:|:-:|---|---|")
    for r in rows:
        out.append("| " + " | ".join([
            f"**{r['id']}**", cell(r["nazwa"]), cell(r["ilosc"]), cell(r["purdue"]),
            cell(r["strefa"]), cell(r["protokoly"]), r["C"], r["I"], r["A"], r["S"],
            BADGE[r["krytycznosc"]], cell(r["mtd"]),
        ]) + " |")
    out.append("")

    out.append("#### Adresacja: IP i MAC")
    out.append("")
    out.append("| ID | Aktywo | Szt. | IP – stan obecny (płaska sieć) | IP – docelowo (VLAN strefy) | MAC / adres na magistrali |")
    out.append("|---|---|---:|---|---|---|")
    for r in rows:
        out.append("| " + " | ".join([
            f"**{r['id']}**", cell(r["nazwa"]), cell(r["ilosc"]),
            cell(r["ip_obecny"]), cell(r["ip_docelowy"]), cell(r["mac"]),
        ]) + " |")
    out.append("")

    out.append("#### Szczegóły: dane, właściciel, uzasadnienie krytyczności, słabości stanu obecnego")
    out.append("")
    out.append("| ID | Typ | Lokalizacja | Przetwarzane dane | Właściciel | Uzasadnienie krytyczności | Stan obecny – słabości |")
    out.append("|---|---|---|---|---|---|---|")
    for r in rows:
        out.append("| " + " | ".join([
            f"**{r['id']}**", cell(r["typ"]), cell(r["lokalizacja"]), cell(r["dane"]),
            cell(r["wlasciciel"]), cell(r["uzasadnienie"]), cell(r["stan_obecny_slabosci"]),
        ]) + " |")
    return "\n".join(out)


def main() -> int:
    with CSV_PATH.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    errors = []
    seen = set()
    for r in rows:
        if r["id"] in seen:
            errors.append(f"{r['id']}: zduplikowany identyfikator")
        seen.add(r["id"])
        exp = expected_class(r)
        if r["krytycznosc"] != exp:
            errors.append(f"{r['id']}: krytyczność {r['krytycznosc']}, a z reguły wynika {exp}")
    if errors:
        print("Błędy walidacji inwentaryzacji:", *errors, sep="\n  ")
        return 1
    print(f"OK: {len(rows)} pozycji zgodnych z regułą krytyczności.")
    if "--check" in sys.argv:
        return 0

    doc = DOC_PATH.read_text(encoding="utf-8")
    if START not in doc or END not in doc:
        print(f"Brak znaczników {START} / {END} w {DOC_PATH}")
        return 1
    head, rest = doc.split(START, 1)
    _, tail = rest.split(END, 1)
    DOC_PATH.write_text(f"{head}{START}\n{render(rows)}\n{END}{tail}", encoding="utf-8")
    print(f"Zaktualizowano {DOC_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
