#!/usr/bin/env bash
# Installs everything on Ubuntu (WSL). Run once:  bash scripts/setup.sh
set -e
cd "$(dirname "$0")/.."
sudo apt-get update
sudo apt-get install -y iverilog gtkwave verilator yosys make python3-venv python3-pip
python3 -m venv ~/chipdebug-venv
~/chipdebug-venv/bin/pip install --no-cache-dir --upgrade pip
~/chipdebug-venv/bin/pip install --no-cache-dir -r requirements.txt
sudo apt-get clean
echo
echo "Done. In every new terminal first run:  source ~/chipdebug-venv/bin/activate"
