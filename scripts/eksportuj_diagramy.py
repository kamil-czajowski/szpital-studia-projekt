#!/usr/bin/env python3
"""Eksportuje diagramy Mermaid do diagramy/*.svg i *.png.

Źródła diagramów:
  - bloki ```mermaid w plikach docs/*.md (lista DIAGRAMS poniżej),
  - pliki diagramy/zrodla/*.mmd (diagramy do sprawozdań; nazwa pliku = nazwa obrazu).

Wymaga Node.js. Domyślnie używa `npx -y @mermaid-js/mermaid-cli@11`
(przy pierwszym uruchomieniu pobierze Chromium). Można to zmienić zmiennymi:
    MMDC="/sciezka/do/mmdc"                 – własna instalacja mermaid-cli
    PUPPETEER_CONFIG="puppeteer.json"       – np. {"executablePath": "...Google Chrome"}

Użycie:
    python3 scripts/eksportuj_diagramy.py                        # wszystkie diagramy
    python3 scripts/eksportuj_diagramy.py architektura-purdue    # tylko wskazane
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "diagramy"
SOURCES = OUT / "zrodla"

# (plik dokumentacji, numer bloku mermaid w pliku, nazwa wyjściowa)
DIAGRAMS = [
    ("02-przeplywy-danych-dfd.md", 1, "dfd-poziom-0-kontekst"),
    ("02-przeplywy-danych-dfd.md", 2, "dfd-poziom-1"),
    ("03-model-purdue.md", 1, "model-purdue"),
    ("04-strefy-i-kanaly.md", 1, "strefy-i-kanaly"),
    ("06-schemat-sieci.md", 1, "schemat-sieci"),
]


def collect() -> list[tuple[str, str, str]]:
    """Zwraca listę (opis źródła, kod Mermaid, nazwa wyjściowa)."""
    jobs = []
    for doc, index, name in DIAGRAMS:
        text = (ROOT / "docs" / doc).read_text(encoding="utf-8")
        blocks = re.findall(r"```mermaid\n(.*?)```", text, re.S)
        if len(blocks) < index:
            sys.exit(f"Brak bloku mermaid nr {index} w {doc}")
        jobs.append((f"docs/{doc}", blocks[index - 1], name))
    for src in sorted(SOURCES.glob("*.mmd")):
        jobs.append((f"diagramy/zrodla/{src.name}", src.read_text(encoding="utf-8"), src.stem))
    return jobs


def main() -> int:
    mmdc = shlex.split(os.environ.get("MMDC", "npx -y @mermaid-js/mermaid-cli@11"))
    extra = ["-p", os.environ["PUPPETEER_CONFIG"]] if os.environ.get("PUPPETEER_CONFIG") else []
    only = set(sys.argv[1:])
    jobs = [j for j in collect() if not only or j[2] in only]
    if only - {j[2] for j in jobs}:
        print("Nieznane diagramy:", ", ".join(sorted(only - {j[2] for j in jobs})))
        return 1
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for label, code, name in jobs:
            src = Path(tmp) / f"{name}.mmd"
            src.write_text(code, encoding="utf-8")
            for ext, opts in (("svg", []), ("png", ["-w", "2400", "-b", "white"])):
                dst = OUT / f"{name}.{ext}"
                cmd = [*mmdc, *extra, "-q", "-i", str(src), "-o", str(dst), *opts]
                if subprocess.run(cmd).returncode != 0:
                    print(f"Błąd eksportu: {label} → {dst.name}")
                    return 1
            print(f"OK: diagramy/{name}.svg, .png  ← {label}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
