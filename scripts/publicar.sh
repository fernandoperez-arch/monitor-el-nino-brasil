#!/bin/sh
# Publica o painel e os dados no ramo gh-pages (GitHub Pages), sem tocar no main.
# O ramo é recriado a cada publicação (um único commit), para o repositório não inchar.
# Uso: sh scripts/publicar.sh      (no GitHub Actions, PUB_URL traz o endereço com o token)
set -e
cd "$(dirname "$0")/.."
DESTINO="${PUB_URL:-$(git remote get-url origin)}"
NOME="$(git config user.name || echo monitor-el-nino)"
EMAIL="$(git config user.email || echo actions@users.noreply.github.com)"
rm -rf _pub && mkdir -p _pub/historico
cp site/index.html site/dados.json _pub/
[ -f site/pacifico.png ] && cp site/pacifico.png _pub/
cp dados/historico/*.json _pub/historico/
touch _pub/.nojekyll
cd _pub
git init -q -b gh-pages
git add -A
git -c user.name="$NOME" -c user.email="$EMAIL" commit -q -m "Publicação de $(TZ=America/Sao_Paulo date '+%F %H:%M')"
git push -q -f "$DESTINO" gh-pages
cd .. && rm -rf _pub
echo "Publicado no ramo gh-pages."
