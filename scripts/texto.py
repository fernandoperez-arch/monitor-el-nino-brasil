#!/usr/bin/env python3
"""Baixa uma página (ou PDF) e imprime só o texto, para leitura na análise diária.

Uso: python3 scripts/texto.py URL [max_caracteres]
"""
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from coletar import baixar  # noqa: E402


def main() -> int:
    url = sys.argv[1]
    limite = int(sys.argv[2]) if len(sys.argv) > 2 else 12000
    bruto = baixar(url, timeout=90)
    if bruto[:4] == b"%PDF":
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(bruto)
            f.flush()
            texto = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True).stdout.decode("utf-8", "replace")
    else:
        t = bruto.decode("utf-8", "replace")
        t = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", t)
        t = html.unescape(re.sub(r"(?s)<[^>]+>", " ", t))
        texto = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\f\v]+", " ", t))
    print(texto.strip()[:limite])
    return 0


if __name__ == "__main__":
    sys.exit(main())
