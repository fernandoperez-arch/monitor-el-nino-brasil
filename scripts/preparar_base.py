#!/usr/bin/env python3
"""Prepara os dados de base (rodar uma vez, ou quando a base mudar).

1. Malha das UFs (IBGE, qualidade mínima) -> dados/base/uf_malha.json
2. Risco de estresse hídrico por UF (AdaptaBrasil/MCTI, indicador 2, 2020),
   agregado a partir do CSV municipal da pasta `plataforma-hidro-brasil`
   -> dados/base/estresse_hidrico_uf.json

Uso: python3 scripts/preparar_base.py [caminho/BRASIL_TODOS_5570_MUNICIPIOS_2020.csv]
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from coletar import RAIZ, UF_POR_CODIGO, baixar  # noqa: E402

BASE = RAIZ / "dados" / "base"
MALHA = ("https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
         "?formato=application/vnd.geo%2Bjson&qualidade=minima&intrarregiao=UF")
CSV_PADRAO = RAIZ.parent / "plataforma-hidro-brasil" / "dados_adaptabrasil_por_estado" / "BRASIL_TODOS_5570_MUNICIPIOS_2020.csv"
REGIAO = {"1": "Norte", "2": "Nordeste", "3": "Sudeste", "4": "Sul", "5": "Centro-Oeste"}


def malha():
    geo = json.loads(baixar(MALHA).decode("utf-8"))
    for f in geo["features"]:
        cod = f["properties"]["codarea"]
        f["properties"] = {"uf": UF_POR_CODIGO[cod], "regiao": REGIAO[cod[0]]}
    (BASE / "uf_malha.json").write_text(json.dumps(geo, separators=(",", ":")), "utf-8")
    print("uf_malha.json:", len(geo["features"]), "UFs")


def estresse(caminho: Path):
    faixas, valores = defaultdict(Counter), defaultdict(list)
    with open(caminho, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter=";"):
            faixas[r["uf"]][r["faixa_risco"]] += 1
            valores[r["uf"]].append(float(r["valor"]))
    saida = {}
    for uf, c in faixas.items():
        n = sum(c.values())
        alto = c.get("Alto", 0) + c.get("Muito alto", 0)
        saida[uf] = {"municipios": n, "faixas": dict(c), "pct_alto": round(100 * alto / n, 1),
                     "media": round(sum(valores[uf]) / n, 3)}
    (BASE / "estresse_hidrico_uf.json").write_text(json.dumps({
        "fonte": "AdaptaBrasil MCTI — Risco de estresse hídrico (indicador 2), ano-base 2020",
        "url": "https://sistema.adaptabrasil.mcti.gov.br/", "uf": saida}, ensure_ascii=False, indent=1), "utf-8")
    print("estresse_hidrico_uf.json:", len(saida), "UFs")


if __name__ == "__main__":
    BASE.mkdir(parents=True, exist_ok=True)
    malha()
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else CSV_PADRAO
    if p.exists():
        estresse(p)
    else:
        print("CSV do AdaptaBrasil não encontrado em", p, "- etapa pulada")
