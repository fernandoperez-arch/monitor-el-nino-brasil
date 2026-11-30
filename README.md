# Monitor El Niño Brasil

Painel público, em um único arquivo HTML, que acompanha os impactos e riscos do El Niño 2026-27 no Brasil. Identidade visual da Great People Sustainability & ESG.

- **Site:** https://elninobrasil.netlify.app (gerado na pasta `site/`).
- **Dados:** coletados de hora em hora pelo GitHub Actions.
- **Análise ("Leitura do dia") e curadoria:** todos os dias às 11h (horário de Brasília), de domingo a domingo.

## O que o painel mostra

| Bloco | Fonte | Atualização |
|---|---|---|
| Temperatura do Pacífico (ONI e Niño 3.4 semanal) | NOAA/CPC | a cada coleta |
| Mapa do Pacífico com as regiões Niño | NOAA Coral Reef Watch (imagem diária) | a cada coleta (baixa no máximo a cada 6 h) |
| Avisos meteorológicos ativos | INMET (Alert-AS) | coleta diária e ao vivo no navegador, a cada 10 min |
| Focos de fogo (satélite de referência AQUA) | INPE, Programa Queimadas | coleta diária e ao vivo (dia corrente, parcial) |
| Energia armazenada nos reservatórios | ONS, Dados Abertos | coleta diária |
| Tempo e chuva prevista nas capitais | Open-Meteo | coleta diária e ao vivo, a cada 15 min |
| Boletins do Painel El Niño 2026-2027 | Cemaden (RSS) | coleta diária |
| Estresse hídrico estrutural por estado | AdaptaBrasil/MCTI (pasta `plataforma-hidro-brasil`) | base fixa, 2020 |
| Impactos por região e setor, leitura do dia | curadoria dos boletins oficiais | rotina diária (análise) |
| Camadas do mapa por setor (agropecuária, saúde, territórios) | `mapa_setores` em `dados/curadoria.json`, conforme os documentos oficiais | a cada boletim novo |
| Camada "Água e energia" | ONS, por subsistema | a cada coleta |

## Estrutura

```
site/index.html          painel pronto (arquivo único) — é o que vai ao ar
site/dados.json          os mesmos dados, para reuso
src/painel.template.html modelo do painel (edite aqui, nunca em site/)
src/marca/               logo, ícone e fonte Plus Jakarta Sans da Great People
src/vendor/              floating-ui (embutido no HTML)
scripts/coletar.py       lê as fontes e grava dados/atual.json
scripts/montar.py        embute dados, marca e bibliotecas no modelo -> site/index.html
scripts/atualizar.sh     coletar + montar
scripts/publicar.sh      publica site e dados no ramo gh-pages (GitHub Pages)
scripts/texto.py         baixa uma página ou PDF e devolve só o texto (para a análise)
scripts/preparar_base.py malha do IBGE e estresse hídrico por UF (rodar uma vez)
dados/atual.json         retrato do dia (gerado)
dados/curadoria.json     impactos por região e setor, com fonte em cada item (editorial)
dados/analise.json       "Leitura do dia" exibida no topo do painel (editorial)
dados/historico/         um resumo por dia e o cache de focos
dados/base/              malha das UFs e estresse hídrico
analises/AAAA-MM-DD.md   registro de cada análise diária
Referencias/             PDFs de apoio (fora do git)
CLAUDE.md                roteiro da rotina diária
netlify.toml             configuração de publicação
config.json              endereço público do dados.json atualizado de hora em hora (GitHub Pages)
```

## Uso

```bash
sh scripts/atualizar.sh
```

```bash
python3 -m http.server 8765 --directory site
```

Só é preciso Python 3.9 ou mais novo, sem instalar pacotes.

## Bibliotecas

- **kepler.gl 3.3** (mapa interativo): carregado do CDN quando a seção do mapa aparece na tela. Baixa cerca de 4 MB (React 19 via esm.sh, MapLibre, mapa-base Carto). Em celular ou com economia de dados, só carrega se a pessoa pedir. Se o CDN falhar, o painel mantém o mapa simples em SVG, que não depende de nada externo.
- **floating-ui 1.8** (dicas ao passar o mouse): embutido no HTML.
- Gráficos em SVG próprio, sem biblioteca.

## Publicação e atualização de hora em hora

Endereços:

- **Site oficial:** https://elninobrasil.netlify.app (Netlify)
- **Espelho e dados:** https://fernandoperez-arch.github.io/monitor-el-nino-brasil/ (GitHub Pages)

O plano gratuito do Netlify dá 300 créditos por mês e cada publicação custa 15, ou seja, cerca de 20 publicações por mês. Republicar o site a cada coleta não cabe. Por isso tudo roda no GitHub e o Netlify só serve a página:

1. **Coleta (GitHub Actions):** `.github/workflows/coleta-horaria.yml` roda no minuto 17 de cada hora, coleta as fontes, remonta o painel e publica `index.html` e `dados.json` no ramo `gh-pages`. Não escreve no `main`.
2. **Painel:** ao abrir, em qualquer dos dois endereços, busca o `dados.json` do GitHub Pages (`config.json` → `dados_url`) e usa o que for mais novo que o embutido; a cada 10 minutos confere de novo e oferece "Nova atualização · recarregar".
3. **Netlify:** só precisa receber um `site/index.html` novo quando o painel em si muda (visual, marca, bibliotecas). Dá para arrastar o arquivo no Netlify ou ligar o projeto ao repositório; nesse caso a regra `ignore` do `netlify.toml` evita publicações a cada commit de dados.
4. **Rotina das 11h (local):** além de escrever a análise, publica na hora com `sh scripts/publicar.sh`.

Avisos do INMET, tempo nas capitais e focos do dia continuam consultados ao vivo pelo navegador. O agendamento do GitHub pode atrasar alguns minutos e, raramente, pular uma hora.

## Limites conhecidos

- O prognóstico de verão do INMET (PDF) recusa download automático; precisa ser lido manualmente.
- O serviço XML do CPTEC respondeu erro 500 nos testes; o tempo nas capitais usa Open-Meteo.
- "Reservatórios do SIN" é a média dos quatro subsistemas ponderada pela capacidade, calculada aqui; pode diferir em décimos do número oficial do ONS.
- A tendência de chuva é por região, como descrita no boletim; não é previsão por estado.
- No mapa do kepler.gl, avisos e focos refletem o momento em que o mapa foi aberto; recarregue a página para atualizar.
