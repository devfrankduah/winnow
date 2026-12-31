#!/usr/bin/env bash
# Starts Ollama on one of GitHub's Linux machines, without the parts for a GPU, and gets one model.
set -euo pipefail

folder=$RUNNER_TEMP/ollama
curl -sSfL -o "$RUNNER_TEMP/ollama.tar.zst" https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-linux-amd64.tar.zst
echo "af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d  $RUNNER_TEMP/ollama.tar.zst" | sha256sum -c
mkdir "$folder"
tar --zstd -xf "$RUNNER_TEMP/ollama.tar.zst" -C "$folder" --exclude='*cuda*' --exclude='*vulkan*' --exclude='*rocm*'
rm "$RUNNER_TEMP/ollama.tar.zst"
"$folder/bin/ollama" serve > "$RUNNER_TEMP/ollama.log" 2>&1 &
timeout 60 bash -c 'until curl -sf http://127.0.0.1:11434/api/version; do sleep 1; done'
"$folder/bin/ollama" pull "$1" 2>&1 | tail -n 1
