#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../../frontend"
out="${1:?supply an absolute path to an empty build directory}"
mkdir -p "$out/static"
web="$PWD/../deployment/personal/web"
export NODE_PATH="$PWD/node_modules"
esbuild "$web/index.tsx" --bundle --minify --jsx=automatic --target=es2022 \
 --alias:@="$PWD" --alias:next/link="$web/link.tsx" --alias:next/image="$web/image.tsx" \
 --alias:next/navigation="$web/navigation.ts" --define:process.env.NEXT_PUBLIC_API_URL='"/api"' \
 --define:process.env.NODE_ENV='"production"' --outfile="$out/static/app.js"
node_modules/.bin/tailwindcss --config "$web/tailwind.cjs" -i app/globals.css -o "$out/static/app.css" --minify
cp public/logo*.png "$out/"
cp app/fonts/*.woff2 "$out/static/"
for file in "$out"/static/*.woff2; do
    filename=$(basename "$file")
    family=${filename%-*}
    weight=${filename##*-}
    echo "@font-face{font-family:$family;src:url(./$filename);font-weight:${weight%.woff2};font-display:swap}" >> "$out/static/app.css"
done
echo ':root{--font-sans:PlexSans,system-ui,sans-serif;--font-mono:PlexMono,monospace}' >> "$out/static/app.css"
js=$(shasum -a 256 "$out/static/app.js" |cut -c1-12)
css=$(shasum -a 256 "$out/static/app.css" |cut -c1-12)
cat > "$out/index.html" <<HTML
<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Trading Noobs · 个人交易日志</title><link rel="icon" href="/logo.png"><link rel="stylesheet" href="/static/app.css?v=$css"><script defer src="/static/app.js?v=$js"></script></head><body><div id="root"><div class="min-h-screen flex items-center justify-center bg-canvas" role="status" aria-label="加载中"><div class="animate-spin rounded-full h-8 w-8 border-2 border-line border-t-ink"></div></div></div></body></html>
HTML
