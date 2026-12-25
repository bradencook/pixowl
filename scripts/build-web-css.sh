#!/usr/bin/env bash
# Build the web app's stylesheet (pixowl/web/app/style.css) with Tailwind CSS + daisyUI.
# No Node: Tailwind's standalone CLI and daisyUI's plugin file are downloaded once into .tools/
# (git-ignored). Run this after changing classes in pixowl/web/app/*.js or input.css, then commit
# style.css. The Pi only serves the result.
set -euo pipefail
TAILWIND_VERSION=4.3.5
DAISYUI_VERSION=5.8.3

root="$(cd "$(dirname "$0")/.." && pwd)"
tools="$root/.tools"
mkdir -p "$tools"

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  asset=tailwindcss-macos-arm64 ;;
  Darwin-x86_64) asset=tailwindcss-macos-x64 ;;
  Linux-aarch64) asset=tailwindcss-linux-arm64 ;;
  Linux-x86_64)  asset=tailwindcss-linux-x64 ;;
  *) echo "no Tailwind standalone build for $(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac

tw="$tools/tailwindcss-$TAILWIND_VERSION"
if [ ! -x "$tw" ]; then
  curl -fsSL -o "$tw" "https://github.com/tailwindlabs/tailwindcss/releases/download/v$TAILWIND_VERSION/$asset"
  chmod +x "$tw"
fi
for f in daisyui.mjs daisyui-theme.mjs; do
  out="$tools/daisyui-$DAISYUI_VERSION/$f"
  if [ ! -f "$out" ]; then
    mkdir -p "$(dirname "$out")"
    curl -fsSL -o "$out" "https://github.com/saadeghi/daisyui/releases/download/v$DAISYUI_VERSION/$f"
  fi
done
# input.css loads the plugin from next to itself; point it at the pinned copy
ln -sf "$tools/daisyui-$DAISYUI_VERSION/daisyui.mjs" "$root/pixowl/web/app/daisyui.mjs"
ln -sf "$tools/daisyui-$DAISYUI_VERSION/daisyui-theme.mjs" "$root/pixowl/web/app/daisyui-theme.mjs"

"$tw" -i "$root/pixowl/web/app/input.css" -o "$root/pixowl/web/app/style.css" --minify
rm -f "$root/pixowl/web/app/daisyui.mjs" "$root/pixowl/web/app/daisyui-theme.mjs"
ls -l "$root/pixowl/web/app/style.css"
