#!/usr/bin/env python3
"""Monta o dashboard: embute os dados no modelo e grava `site/index.html`.

Entrada:  config.json, src/painel.template.html, dados/atual.json, dados/curadoria.json,
          dados/analise.json, dados/base/*.json
Saída:    site/index.html (arquivo único, sem dependências externas)
          site/dados.json (os mesmos dados, para reuso)

Uso: python3 scripts/montar.py
"""
import base64
import json
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MARCA = "/*__DADOS__*/"


def uri(rel: str, mime: str) -> str:
    """Arquivo de marca embutido como data URI, para o HTML continuar único."""
    return f"data:{mime};base64," + base64.b64encode((RAIZ / rel).read_bytes()).decode("ascii")


def ler(rel: str):
    return json.loads((RAIZ / rel).read_text("utf-8"))


def main() -> int:
    dados = {
        "atual": ler("dados/atual.json"),
        "curadoria": ler("dados/curadoria.json"),
        "analise": ler("dados/analise.json"),
        "base": {"malha": ler("dados/base/uf_malha.json"), "estresse": ler("dados/base/estresse_hidrico_uf.json")},
    }
    faltam = [k for k in ("oni", "nino_semanal", "avisos", "focos", "reservatorios", "boletins", "capitais") if k not in dados["atual"]]
    if faltam:
        print("Dados ausentes em dados/atual.json:", ", ".join(faltam), "- rode scripts/coletar.py", file=sys.stderr)
        return 1
    modelo = (RAIZ / "src" / "painel.template.html").read_text("utf-8")
    if MARCA not in modelo:
        print("Marcador de dados não encontrado no modelo.", file=sys.stderr)
        return 1
    bruto = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
    # Dentro de <script>, "</" e "<!--" encerrariam ou confundiriam o bloco.
    seguro = bruto.replace("</", "<\\/").replace("<!--", "<\\!--")
    site = RAIZ / "site"
    site.mkdir(exist_ok=True)
    html = modelo.replace(MARCA, seguro)
    for marca, valor in {
        "__FONTE__": uri("src/marca/PlusJakartaSans-latin.woff2", "font/woff2"),
        "__LOGO_CLARO__": uri("src/marca/logo-claro.png", "image/png"),
        "__LOGO_ESCURO__": uri("src/marca/logo-escuro.png", "image/png"),
        "__FAVICON__": uri("src/marca/favicon.png", "image/png"),
        "/*__FLOATING_UI__*/": (RAIZ / "src/vendor/floating-ui.umd.min.js").read_text("utf-8"),
        "__DADOS_URL__": ler("config.json").get("dados_url", ""),
    }.items():
        if marca not in html:
            print(f"Marcador {marca} ausente no modelo.", file=sys.stderr)
            return 1
        html = html.replace(marca, valor)
    (site / "index.html").write_text(html, "utf-8")
    (site / "dados.json").write_text(bruto, "utf-8")
    pacifico = RAIZ / "dados" / "pacifico.png"   # imagem diária da NOAA (fora do git)
    if pacifico.exists():
        shutil.copyfile(pacifico, site / "pacifico.png")
    kb = (site / "index.html").stat().st_size / 1024
    print(f"site/index.html gravado ({kb:.0f} kB) — dados de {dados['atual']['gerado_em']}, análise de {dados['analise']['data']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
