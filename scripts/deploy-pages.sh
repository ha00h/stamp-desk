#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FRONTEND="$ROOT/frontend"
DOCS="$ROOT/docs"
DIST="$FRONTEND/dist"

cd "$FRONTEND"
npm run build:pages

test -f "$DIST/index.html"
test -d "$DIST/assets"

rm -rf "$DOCS/assets"
cp -R "$DIST/assets" "$DOCS/assets"
cp "$DIST/index.html" "$DOCS/index.html"
cp "$DIST/index.html" "$DOCS/404.html"

if [[ -f "$DIST/favicon.svg" ]]; then
  cp "$DIST/favicon.svg" "$DOCS/favicon.svg"
elif [[ -f "$FRONTEND/public/favicon.svg" ]]; then
  cp "$FRONTEND/public/favicon.svg" "$DOCS/favicon.svg"
fi

if [[ -f "$DIST/stamp-mark.jpg" ]]; then
  cp "$DIST/stamp-mark.jpg" "$DOCS/stamp-mark.jpg"
elif [[ -f "$FRONTEND/public/stamp-mark.jpg" ]]; then
  cp "$FRONTEND/public/stamp-mark.jpg" "$DOCS/stamp-mark.jpg"
fi

echo "GitHub Pages 산출물을 docs/에 동기화했습니다."
echo "커밋·푸시 후 https://ha00h.github.io/stamp-desk/ 를 확인하세요."
