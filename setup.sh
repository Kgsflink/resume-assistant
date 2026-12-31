#!/usr/bin/env bash
# Resume Assistant Pro — one-shot setup
set -e
cd "$(dirname "$0")"

echo "==> Creating virtual environment"
python3 -m venv .venv
source .venv/bin/activate

echo "==> Installing core dependencies"
pip install -r requirements.txt

echo ""
echo "==> Done. Start the app with:"
echo "    source .venv/bin/activate && python app.py"
echo "    -> http://127.0.0.1:5000"
echo ""
echo "==> Optional: enable the local LLM polish engine (Qwen3-4B-CyberSec)"
echo "    pip install torch --index-url https://download.pytorch.org/whl/cpu"
echo "    pip install transformers"
echo "    huggingface-cli download akashps/Qwen3-4B-CyberSec --local-dir models/Qwen3-4B-CyberSec"
echo "    export RESUME_LLM_MODEL=models/Qwen3-4B-CyberSec"
echo "    (or keep the default hub id and let transformers cache it)"
