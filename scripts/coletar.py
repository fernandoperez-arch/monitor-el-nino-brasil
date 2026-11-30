#!/usr/bin/env python3
"""Coletor diário do Monitor El Niño Brasil.

Lê as fontes públicas oficiais e grava `dados/atual.json` (retrato do dia) e
`dados/historico/AAAA-MM-DD.json` (resumo, para acompanhar a evolução).

Só usa a biblioteca padrão do Python 3.9+. Cada fonte é independente: se uma
falhar, o valor anterior é mantido e a falha fica registrada em `fontes`.

Uso:  python3 scripts/coletar.py [--dias-focos 30]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
HIST = DADOS / "historico"
BRT = timezone(timedelta(hours=-3))
UA = "Mozilla/5.0 (compatible; monitor-el-nino-brasil/1.0)"
UA_NAVEGADOR = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

URLS = {
    "oni": "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
    "nino_semanal": "https://www.cpc.ncep.noaa.gov/data/indices/wksst9120.for",
    "avisos_inmet": "https://apiprevmet3.inmet.gov.br/avisos/ativos",
    "focos_inpe": "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/diario/Brasil/focos_diario_br_{d}.csv",
    "reservatorios_ons": "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/ear_subsistema_di/EAR_DIARIO_SUBSISTEMA_{ano}.csv",
    "boletins_cemaden": "https://www.gov.br/cemaden/pt-br/assuntos/monitoramento/el-nino/RSS",
    "capitais_openmeteo": "https://api.open-meteo.com/v1/forecast",
    "pacifico_png": "https://coralreefwatch.noaa.gov/data_current/5km/v3.1_op/daily/png/ct5km_ssta_v3.1_pacific_current.png",
}

UF_POR_CODIGO = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

# Capitais: (UF, cidade, latitude, longitude)
CAPITAIS = [
    ("AC", "Rio Branco", -9.97, -67.81), ("AL", "Maceió", -9.67, -35.74),
    ("AP", "Macapá", 0.03, -51.07), ("AM", "Manaus", -3.12, -60.02),
    ("BA", "Salvador", -12.97, -38.50), ("CE", "Fortaleza", -3.73, -38.52),
    ("DF", "Brasília", -15.78, -47.93), ("ES", "Vitória", -20.32, -40.34),
    ("GO", "Goiânia", -16.69, -49.26), ("MA", "São Luís", -2.53, -44.30),
    ("MT", "Cuiabá", -15.60, -56.10), ("MS", "Campo Grande", -20.47, -54.62),
    ("MG", "Belo Horizonte", -19.92, -43.94), ("PA", "Belém", -1.46, -48.50),
    ("PB", "João Pessoa", -7.12, -34.86), ("PR", "Curitiba", -25.43, -49.27),
    ("PE", "Recife", -8.05, -34.88), ("PI", "Teresina", -5.09, -42.80),
    ("RJ", "Rio de Janeiro", -22.91, -43.17), ("RN", "Natal", -5.79, -35.21),
    ("RS", "Porto Alegre", -30.03, -51.23), ("RO", "Porto Velho", -8.76, -63.90),
    ("RR", "Boa Vista", 2.82, -60.67), ("SC", "Florianópolis", -27.59, -48.55),
    ("SP", "São Paulo", -23.55, -46.63), ("SE", "Aracaju", -10.91, -37.07),
    ("TO", "Palmas", -10.18, -48.33),
]

SATELITE_REF = "AQUA_M-T"  # satélite de referência do INPE para séries comparáveis
MESES = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


def _contexto_ssl() -> ssl.SSLContext:
    """Usa os certificados do sistema quando o Python não traz os seus (comum no macOS)."""
    for cafile in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if Path(cafile).exists():
            return ssl.create_default_context(cafile=cafile)
    return ssl.create_default_context()


CTX = _contexto_ssl()


def baixar(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
            return resp.read()
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, ssl.SSLError, ConnectionError, TimeoutError) as e:
        # Alguns servidores (ex.: gov.br) recusam a conexão do Python por cadeia de
        # certificado incompleta ou por filtro de rede. O curl usa o repositório de
        # certificados do sistema e costuma passar. A verificação continua ligada.
        if shutil.which("curl"):
            r = subprocess.run(["curl", "-sSL", "--fail", "--retry", "2", "-m", str(timeout), "-A", UA_NAVEGADOR, url],
                               capture_output=True, timeout=3 * timeout + 20)
            if r.returncode == 0:
                return r.stdout
            raise RuntimeError(f"curl falhou ({r.returncode}): {r.stderr.decode('utf-8', 'replace')[:120]}") from e
        raise


def agora() -> str:
    return datetime.now(BRT).isoformat(timespec="seconds")


# ---------------------------------------------------------------- ENOS (NOAA)

def classe_enos(v: float) -> str:
    a = abs(v)
    fase = "El Niño" if v >= 0.5 else "La Niña" if v <= -0.5 else "Neutro"
    if fase == "Neutro":
        return "Neutro"
    forca = "muito forte" if a >= 2.0 else "forte" if a >= 1.5 else "moderado" if a >= 1.0 else "fraco"
    return f"{fase} {forca}"


def coletar_oni() -> dict:
    texto = baixar(URLS["oni"]).decode("utf-8", "replace")
    serie = []
    for linha in texto.splitlines()[1:]:
        p = linha.split()
        if len(p) == 4:
            serie.append({"t": p[0], "ano": int(p[1]), "v": float(p[3])})
    ultimo = serie[-1]
    # Eventos de referência: 24 trimestres a partir de JFM do ano de início
    eventos = {}
    for rotulo, ano0 in [("1982-83", 1982), ("1997-98", 1997), ("2015-16", 2015),
                         ("2023-24", 2023), ("2026-27", 2026)]:
        eventos[rotulo] = [s["v"] for s in serie if s["ano"] in (ano0, ano0 + 1)]
    pico_hist = max((s for s in serie if s["ano"] < 2026), key=lambda s: s["v"])
    return {
        "serie": serie[-180:],  # 15 anos de trimestres móveis
        "ultimo": ultimo,
        "classe": classe_enos(ultimo["v"]),
        "eventos": eventos,
        "recorde": {"t": pico_hist["t"], "ano": pico_hist["ano"], "v": pico_hist["v"]},
    }


def coletar_nino_semanal() -> dict:
    texto = baixar(URLS["nino_semanal"]).decode("utf-8", "replace")
    padrao = re.compile(
        r"^\s*(\d{2})([A-Z]{3})(\d{4})"
        r"\s+([\d.]+)\s*(-?[\d.]+)\s+([\d.]+)\s*(-?[\d.]+)\s+([\d.]+)\s*(-?[\d.]+)\s+([\d.]+)\s*(-?[\d.]+)")
    linhas = []
    for linha in texto.splitlines():
        m = padrao.match(linha)
        if not m:
            continue
        d = date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
        linhas.append({"d": d.isoformat(), "n12": float(m.group(5)), "n3": float(m.group(7)),
                       "n34": float(m.group(9)), "n4": float(m.group(11)),
                       "sst34": float(m.group(8))})
    ult = linhas[-1]
    recorde = max((x for x in linhas if x["d"] < "2026"), key=lambda x: x["n34"])
    return {"serie": linhas[-78:], "ultimo": ult,
            "recorde_n34": {"d": recorde["d"], "v": recorde["n34"]}}


# ------------------------------------------------------------ Avisos (INMET)

ORDEM_SEV = {"Perigo Potencial": 1, "Perigo": 2, "Grande Perigo": 3}


def simplificar(geo: dict) -> dict:
    """Arredonda coordenadas a 2 casas (~1 km) para reduzir o peso do polígono."""
    def r(c):
        return [round(c[0], 2), round(c[1], 2)] if isinstance(c[0], (int, float)) else [r(x) for x in c]
    return {"type": geo["type"], "coordinates": r(geo["coordinates"])}


def coletar_avisos() -> dict:
    bruto = json.loads(baixar(URLS["avisos_inmet"]).decode("utf-8", "replace"))
    lista, por_uf = [], defaultdict(lambda: {"n": 0, "sev": 0, "eventos": set()})
    for quando in ("hoje", "futuro"):
        for a in bruto.get(quando, []):
            ufs = sorted({UF_POR_CODIGO.get(g.strip()[:2], "") for g in (a.get("geocodes") or "").split(",")} - {""})
            sev = a.get("severidade", "")
            try:
                poligono = simplificar(json.loads(a["poligono"]))
            except Exception:
                poligono = None
            lista.append({
                "id": a.get("id"), "quando": quando, "evento": a.get("descricao", ""),
                "severidade": sev, "cor": a.get("aviso_cor", ""),
                "inicio": a.get("inicio", ""), "fim": a.get("fim", ""),
                "riscos": a.get("riscos") or [], "instrucoes": [i.strip() for i in (a.get("instrucoes") or [])],
                "ufs": ufs, "regioes": a.get("regioes", ""),
                "n_municipios": len([g for g in (a.get("geocodes") or "").split(",") if g.strip()]),
                "poligono": poligono, "link": f"https://avisos.inmet.gov.br/{a.get('id')}",
            })
            for uf in ufs:
                por_uf[uf]["n"] += 1
                por_uf[uf]["sev"] = max(por_uf[uf]["sev"], ORDEM_SEV.get(sev, 0))
                por_uf[uf]["eventos"].add(a.get("descricao", ""))
    lista.sort(key=lambda x: (-ORDEM_SEV.get(x["severidade"], 0), x["inicio"]))
    return {
        "total": len(lista),
        "por_severidade": dict(Counter(a["severidade"] for a in lista)),
        "por_evento": dict(Counter(a["evento"] for a in lista)),
        "por_uf": {uf: {"n": v["n"], "sev": v["sev"], "eventos": sorted(v["eventos"])} for uf, v in por_uf.items()},
        "lista": lista,
    }


# ------------------------------------------------------------- Focos (INPE)

NOME_UF = {
    "ACRE": "AC", "ALAGOAS": "AL", "AMAPÁ": "AP", "AMAZONAS": "AM", "BAHIA": "BA", "CEARÁ": "CE",
    "DISTRITO FEDERAL": "DF", "ESPÍRITO SANTO": "ES", "GOIÁS": "GO", "MARANHÃO": "MA",
    "MATO GROSSO": "MT", "MATO GROSSO DO SUL": "MS", "MINAS GERAIS": "MG", "PARÁ": "PA",
    "PARAÍBA": "PB", "PARANÁ": "PR", "PERNAMBUCO": "PE", "PIAUÍ": "PI", "RIO DE JANEIRO": "RJ",
    "RIO GRANDE DO NORTE": "RN", "RIO GRANDE DO SUL": "RS", "RONDÔNIA": "RO", "RORAIMA": "RR",
    "SANTA CATARINA": "SC", "SÃO PAULO": "SP", "SERGIPE": "SE", "TOCANTINS": "TO",
}


def focos_do_dia(d: date) -> dict | None:
    try:
        texto = baixar(URLS["focos_inpe"].format(d=d.strftime("%Y%m%d")), timeout=120).decode("utf-8", "replace")
    except Exception:
        return None
    por_uf, por_bioma, pontos, todos = Counter(), Counter(), [], 0
    for r in csv.DictReader(io.StringIO(texto)):
        todos += 1
        if r.get("satelite") != SATELITE_REF:
            continue
        uf = NOME_UF.get((r.get("estado") or "").strip().upper(), "")
        por_uf[uf] += 1
        por_bioma[(r.get("bioma") or "Sem bioma").strip() or "Sem bioma"] += 1
        try:
            frp = float(r["frp"]) if r.get("frp") else 0.0
            pontos.append([round(float(r["lat"]), 3), round(float(r["lon"]), 3), round(frp, 1),
                           (r.get("municipio") or "").title(), uf])
        except ValueError:
            pass
    return {"d": d.isoformat(), "ref": sum(por_uf.values()), "todos": todos,
            "por_uf": dict(por_uf), "por_bioma": dict(por_bioma), "pontos": pontos}


def coletar_focos(dias: int) -> dict:
    cache_p = HIST / "focos_diario.json"
    cache = json.loads(cache_p.read_text("utf-8")) if cache_p.exists() else {}
    hoje = datetime.now(BRT).date()
    alvo = [hoje - timedelta(days=i) for i in range(dias)]
    # Hoje e ontem ainda recebem passagens de satélite: sempre recoletar.
    faltam = [d for d in alvo if d.isoformat() not in cache or (hoje - d).days <= 1]
    with ThreadPoolExecutor(max_workers=6) as pool:
        resultados = list(pool.map(focos_do_dia, faltam))
    pontos_por_dia = {}
    for res in resultados:
        if res:
            pontos_por_dia[res["d"]] = res.pop("pontos")
            cache[res["d"]] = res
    HIST.mkdir(parents=True, exist_ok=True)
    cache_p.write_text(json.dumps(cache, ensure_ascii=False, sort_keys=True), "utf-8")
    serie = [cache[d.isoformat()] for d in sorted(alvo) if d.isoformat() in cache]
    if not serie:
        raise RuntimeError("nenhum arquivo diário de focos disponível")
    # Dia de referência = último dia completo (ontem); hoje é parcial.
    completos = [s for s in serie if s["d"] < hoje.isoformat()] or serie
    ref = completos[-1]
    ult7 = completos[-7:]
    ant7 = completos[-14:-7]
    return {
        "satelite": SATELITE_REF,
        "dia": ref,
        "pontos": pontos_por_dia.get(ref["d"], []),
        "serie": [{"d": s["d"], "ref": s["ref"], "todos": s["todos"]} for s in serie],
        "soma7": sum(s["ref"] for s in ult7),
        "soma7_anterior": sum(s["ref"] for s in ant7) if len(ant7) == 7 else None,
        "por_uf_7d": dict(sum((Counter(s["por_uf"]) for s in ult7), Counter())),
        "por_bioma_7d": dict(sum((Counter(s["por_bioma"]) for s in ult7), Counter())),
        "parcial_hoje": next((s for s in serie if s["d"] == hoje.isoformat()), None),
    }


# ------------------------------------------------------- Reservatórios (ONS)

def coletar_reservatorios() -> dict:
    ano = datetime.now(BRT).year
    series = defaultdict(list)
    for a in (ano - 1, ano):
        try:
            texto = baixar(URLS["reservatorios_ons"].format(ano=a)).decode("utf-8", "replace")
        except Exception:
            if a == ano:
                raise
            continue
        for r in csv.DictReader(io.StringIO(texto), delimiter=";"):
            series[r["id_subsistema"].strip()].append(
                {"d": r["ear_data"], "pct": round(float(r["ear_verif_subsistema_percentual"]), 1),
                 "mwmes": float(r["ear_verif_subsistema_mwmes"]), "max": float(r["ear_max_subsistema"]),
                 "nome": r["nom_subsistema"].title()})
    saida = []
    for sid, pts in series.items():
        pts.sort(key=lambda p: p["d"])
        ult = pts[-1]
        ha1ano = next((p for p in pts if p["d"] == f"{int(ult['d'][:4]) - 1}{ult['d'][4:]}"), None)
        ha30 = pts[-31] if len(pts) > 31 else None
        saida.append({
            "id": sid, "nome": ult["nome"], "data": ult["d"], "pct": ult["pct"],
            "pct_30d": ha30["pct"] if ha30 else None, "pct_1ano": ha1ano["pct"] if ha1ano else None,
            "max_mwmes": ult["max"],
            "serie": [{"d": p["d"], "pct": p["pct"]} for p in pts[-365:]][::3] + [{"d": ult["d"], "pct": ult["pct"]}],
        })
    ordem = {"SE": 0, "S": 1, "NE": 2, "N": 3}
    saida.sort(key=lambda s: ordem.get(s["id"], 9))
    tot_max = sum(s["max_mwmes"] for s in saida)
    sin = sum(s["pct"] * s["max_mwmes"] for s in saida) / tot_max if tot_max else None
    return {"data": saida[0]["data"], "sin_pct": round(sin, 1) if sin else None, "subsistemas": saida}


# ---------------------------------------------------- Boletins (CEMADEN RSS)

def coletar_boletins() -> list:
    raiz = ET.fromstring(baixar(URLS["boletins_cemaden"]))
    ns = {"r": "http://purl.org/rss/1.0/", "dc": "http://purl.org/dc/elements/1.1/"}
    itens = []
    for it in raiz.findall("r:item", ns):
        itens.append({
            "titulo": (it.findtext("r:title", "", ns) or "").strip(),
            "url": (it.findtext("r:link", "", ns) or "").strip(),
            "resumo": (it.findtext("r:description", "", ns) or "").strip(),
            "data": (it.findtext("dc:date", "", ns) or "")[:10],
            "fonte": "Painel El Niño 2026-2027 (Cemaden/MCTI)",
        })
    itens.sort(key=lambda x: x["data"], reverse=True)
    return itens


# ------------------------------------------------------ Capitais (Open-Meteo)

def _openmeteo(lote: list) -> list:
    lat = ",".join(str(c[2]) for c in lote)
    lon = ",".join(str(c[3]) for c in lote)
    url = (f"{URLS['capitais_openmeteo']}?latitude={lat}&longitude={lon}"
           "&current=temperature_2m,relative_humidity_2m,precipitation"
           "&daily=precipitation_sum,temperature_2m_max&timezone=America%2FSao_Paulo"
           "&past_days=7&forecast_days=7")
    erro = None
    # O serviço falha por instantes quando um modelo está sendo atualizado:
    # alterna entre o modelo padrão e modelos específicos antes de desistir.
    modelos = ["", "&models=ecmwf_ifs025", "&models=gfs_seamless"]
    for tentativa in range(6):
        try:
            dados = json.loads(baixar(url + modelos[tentativa % 3]).decode("utf-8"))
            if isinstance(dados, list) and len(dados) == len(lote) and "precipitation_sum" in dados[0]["daily"]:
                return dados
            erro = RuntimeError("resposta incompleta")
        except Exception as e:
            erro = e
        time.sleep(1 + tentativa)
    raise erro


def coletar_capitais() -> list:
    saida = []
    for i in range(0, len(CAPITAIS), 9):
        lote = CAPITAIS[i:i + 9]
        for (uf, cidade, la, lo), d in zip(lote, _openmeteo(lote)):
            chuva = [x or 0 for x in d["daily"]["precipitation_sum"]]
            tmax = [x for x in d["daily"]["temperature_2m_max"] if x is not None]
            saida.append({
                "uf": uf, "cidade": cidade, "lat": la, "lon": lo,
                "temp": d["current"]["temperature_2m"], "umid": d["current"]["relative_humidity_2m"],
                "chuva_7d_passados": round(sum(chuva[:7]), 1), "chuva_7d_previstos": round(sum(chuva[7:]), 1),
                "tmax_7d_previstos": max(tmax[7:]) if len(tmax) > 7 else None,
                "hora": d["current"]["time"],
            })
    return saida


# ------------------------------------------ Mapa do Pacífico (NOAA Coral Reef Watch)

def coletar_pacifico(anterior: dict) -> dict:
    """Baixa a imagem diária de anomalia de temperatura do mar no Pacífico.

    A imagem muda uma vez por dia; para não sobrecarregar a NOAA, só baixa de
    novo se a cópia local tiver mais de 6 horas.
    """
    destino = DADOS / "pacifico.png"
    ant = anterior or {}
    if destino.exists() and ant.get("baixado_em"):
        idade = datetime.now(BRT) - datetime.fromisoformat(ant["baixado_em"])
        if idade < timedelta(hours=6):
            return ant
    bruto = baixar(URLS["pacifico_png"], timeout=120)
    if bruto[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("a resposta não é uma imagem PNG")
    destino.write_bytes(bruto)
    return {"arquivo": "pacifico.png", "baixado_em": agora(), "bytes": len(bruto), "url": URLS["pacifico_png"],
            "credito": "NOAA Coral Reef Watch, anomalia diária de temperatura da superfície do mar (5 km, v3.1)"}


# --------------------------------------------------------------- Orquestração

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias-focos", type=int, default=30)
    args = ap.parse_args()

    DADOS.mkdir(exist_ok=True)
    HIST.mkdir(exist_ok=True)
    atual_p = DADOS / "atual.json"
    anterior = json.loads(atual_p.read_text("utf-8")) if atual_p.exists() else {}
    saida = dict(anterior)
    fontes = dict(anterior.get("fontes", {}))

    tarefas = [
        ("oni", "NOAA/CPC — Índice Oceânico Niño (ONI)", URLS["oni"], coletar_oni),
        ("nino_semanal", "NOAA/CPC — TSM semanal das regiões Niño", URLS["nino_semanal"], coletar_nino_semanal),
        ("avisos", "INMET — Avisos meteorológicos ativos", "https://alertas2.inmet.gov.br/", coletar_avisos),
        ("focos", "INPE — Programa Queimadas (focos diários)", "https://data.inpe.br/queimadas/bdqueimadas/",
         lambda: coletar_focos(args.dias_focos)),
        ("reservatorios", "ONS — Energia armazenada por subsistema", "https://dados.ons.org.br/dataset/ear-diario-por-subsistema",
         coletar_reservatorios),
        ("boletins", "Cemaden — Painel El Niño 2026-2027", "https://www.gov.br/cemaden/pt-br/assuntos/monitoramento/el-nino",
         coletar_boletins),
        ("capitais", "Open-Meteo — Tempo nas capitais", "https://open-meteo.com/", coletar_capitais),
        ("pacifico", "NOAA Coral Reef Watch — Mapa de anomalia do Pacífico", "https://coralreefwatch.noaa.gov/product/5km/index_5km_ssta.php",
         lambda: coletar_pacifico(anterior.get("pacifico"))),
    ]
    falhas = 0
    for chave, nome, url, fn in tarefas:
        try:
            saida[chave] = fn()
            fontes[chave] = {"nome": nome, "url": url, "ok": True, "coletado_em": agora()}
            print(f"  ok     {nome}")
        except Exception as e:  # mantém o dado anterior e registra a falha
            falhas += 1
            ant = fontes.get(chave, {})
            fontes[chave] = {"nome": nome, "url": url, "ok": False, "erro": f"{type(e).__name__}: {e}"[:200],
                             "coletado_em": ant.get("coletado_em")}
            print(f"  FALHA  {nome}: {e}", file=sys.stderr)

    saida["fontes"] = fontes
    saida["gerado_em"] = agora()
    atual_p.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")), "utf-8")

    # Resumo diário (leve) para a série histórica do próprio monitor
    resumo = {"data": saida["gerado_em"][:10], "gerado_em": saida["gerado_em"]}
    if "oni" in saida:
        resumo["oni"] = saida["oni"]["ultimo"]
    if "nino_semanal" in saida:
        resumo["nino34_semanal"] = saida["nino_semanal"]["ultimo"]
    if "avisos" in saida:
        resumo["avisos"] = {k: saida["avisos"][k] for k in ("total", "por_severidade", "por_evento")}
    if "focos" in saida:
        resumo["focos"] = {"dia": saida["focos"]["dia"]["d"], "ref": saida["focos"]["dia"]["ref"],
                           "soma7": saida["focos"]["soma7"]}
    if "reservatorios" in saida:
        resumo["reservatorios"] = {s["id"]: s["pct"] for s in saida["reservatorios"]["subsistemas"]}
        resumo["reservatorios"]["SIN"] = saida["reservatorios"]["sin_pct"]
    (HIST / f"{resumo['data']}.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1), "utf-8")

    print(f"dados/atual.json gravado ({atual_p.stat().st_size / 1024:.0f} kB) — {len(tarefas) - falhas}/{len(tarefas)} fontes ok")
    return 0 if falhas < len(tarefas) else 1


if __name__ == "__main__":
    sys.exit(main())
