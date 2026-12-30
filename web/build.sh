#!/bin/sh
# Compiles the C++ engine to docs/engine.wasm. Needs: pip install ziglang==0.17.1
set -e
cd "$(dirname "$0")/.."
python3 -m ziglang c++ -target wasm32-wasi -mexec-model=reactor -std=c++17 -O2 \
    -fno-exceptions -Wl,--strip-all web/engine_web.cpp -o docs/engine.wasm
