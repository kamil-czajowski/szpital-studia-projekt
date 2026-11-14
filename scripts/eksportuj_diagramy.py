#!/usr/bin/env python3
"""Eksportuje diagramy Mermaid z dokumentacji do diagramy/*.svg i *.png.

Źródłem diagramów są bloki ```mermaid w plikach docs/*.md – katalog diagramy/
zawiera tylko wygenerowane obrazy (do raportu i prezentacji).

Wymaga Node.js. Domyślnie używa `npx -y @mermaid-js/mermaid-cli@11`
(przy pierwszym uruchomieniu pobierze Chromium). Można to zmienić zmiennymi:
    MMDC="/sciezka/do/mmdc"                 – własna instalacja mermaid-cli
    PUPPETEER_CONFIG="puppeteer.json"       – np. {"executablePath": "...Google Chrome"}

Użycie:
    python3 scripts/eksportuj_diagramy.py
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

# (plik dokumentacji, numer bloku mermaid w pliku, nazwa wyjściowa)
DIAGRAMS = [
    ("02-przeplywy-danych-dfd.md", 1, "dfd-poziom-0-kontekst"),
    ("02-przeplywy-danych-dfd.md", 2, "dfd-poziom-1"),
    ("03-model-purdue.md", 1, "model-purdue"),
    ("04-strefy-i-kanaly.md", 1, "strefy-i-kanaly"),
    ("06-schemat-sieci.md", 1, "schemat-sieci"),
]


def main() -> int:
    mmdc = shlex.split(os.environ.get("MMDC", "npx -y @mermaid-js/mermaid-cli@11"))
    extra = ["-p", os.environ["PUPPETEER_CONFIG"]] if os.environ.get("PUPPETEER_CONFIG") else []
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for doc, index, name in DIAGRAMS:
            text = (ROOT / "docs" / doc).read_text(encoding="utf-8")
            blocks = re.findall(r"```mermaid\n(.*?)```", text, re.S)
            if len(blocks) < index:
                print(f"Brak bloku mermaid nr {index} w {doc}")
                return 1
            src = Path(tmp) / f"{name}.mmd"
            src.write_text(blocks[index - 1], encoding="utf-8")
            for ext, opts in (("svg", []), ("png", ["-w", "2400", "-b", "white"])):
                dst = OUT / f"{name}.{ext}"
                cmd = [*mmdc, *extra, "-q", "-i", str(src), "-o", str(dst), *opts]
                if subprocess.run(cmd).returncode != 0:
                    print(f"Błąd eksportu: {doc} → {dst.name}")
                    return 1
            print(f"OK: diagramy/{name}.svg, .png  ← docs/{doc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
