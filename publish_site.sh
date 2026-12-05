#!/bin/zsh
# Publish site/index.html to GitHub Pages (branch gh-pages of this repo).
# Live at https://adaacar.github.io/arcelik-uc09-dealer-receivables/
# Run after ./build.sh. The gh-pages branch holds only the website, rebuilt from scratch each time.
set -e
cd "${0:A:h}"
[[ -f site/index.html ]] || { echo "site/index.html missing: run ./build.sh first"; exit 1; }
REMOTE=$(git remote get-url origin)
TMP=$(mktemp -d)
cp site/index.html "$TMP/index.html"
touch "$TMP/.nojekyll"                      # serve the file as is, no Jekyll processing
git -C "$TMP" init -q -b gh-pages
git -C "$TMP" add -A
git -C "$TMP" -c user.name="$(git config user.name)" -c user.email="$(git config user.email)" \
  commit -q -m "Publish dashboard $(git rev-parse --short HEAD)"
git -C "$TMP" push -q -f "$REMOTE" gh-pages
rm -rf "$TMP"
echo "published: https://adaacar.github.io/arcelik-uc09-dealer-receivables/ (live within a minute or two)"
