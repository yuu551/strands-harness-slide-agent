#!/bin/sh
set -eu
KIT_SOURCE=https://github.com/yuu551/jinno-slide-kit.git
work=$(mktemp -d)
git clone --no-local "$KIT_SOURCE" "$work/kit"
(
  cd "$work/kit"
  git rev-parse --verify '72b3b8c^{commit}' >/dev/null 2>&1 || git fetch origin refs/remotes/origin/main
  git checkout --detach 72b3b8c
  pnpm install --frozen-lockfile --ignore-scripts
  node marp/bin/slides.mjs check examples/gallery/strands-ecosystem/slides.md --contact
)
mkdir -p "$work/deps" "$work/chrome"
cp "$work/kit/package.json" "$work/kit/pnpm-lock.yaml" "$work/kit/pnpm-workspace.yaml" "$work/deps/"
(cd "$work/deps" && pnpm install --frozen-lockfile --ignore-scripts --config.node-linker=hoisted)
curl -fsSL https://github.com/Sparticuz/chromium/releases/download/v158.0.1/chromium-v158.0.1-pack.arm64.tar -o "$work/chrome/arm.tar"
echo "30000a9cf258b2d933cb2a319325d8625281be2bbf97b239445e5119310a5956  $work/chrome/arm.tar" | shasum -a 256 -c -
tar -xf "$work/chrome/arm.tar" -C "$work/chrome"
uv pip install --target "$work/runtime" --python-version 3.12 --python-platform aarch64-manylinux_2_34 --only-binary :all: -r requirements.txt
uv run --no-project --python 3.12 pack.py "$work/kit" "$work/deps" "$work/chrome" "$work/runtime" "$work/out"
echo "$work/out"
