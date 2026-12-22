#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 classic/genesis.py --check
cmake -S . -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DENABLE_IPC=OFF -DBUILD_TESTS=OFF -DBUILD_GUI=OFF \
  -DBUILD_DAEMON=ON -DENABLE_WALLET=ON -DBUILD_WALLET_TOOL=ON -DBUILD_CLI=ON \
  -DBUILD_BITCOIN_BIN=OFF -DWITH_EMBEDDED_ASMAP=OFF -DINSTALL_MAN=OFF "$@"
cmake --build build --parallel "${JOBS:-2}" --target bitcoind bitcoin-cli bitcoin-wallet
build/bin/bitcoinclassicd -version
