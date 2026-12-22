#!/usr/bin/env python3
"""Reproduce Classic devnet 1 block zero with ordinary Bitcoin serialization."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

MANIFEST = Path(__file__).with_name("network.json")
MESSAGE = b"21 Dec 2026 | Bitcoin Classic | Open code, independent devnet 1"
TAG = b"BC DEV 1"
STAMP = 1797854400
BITS = 0x2000ffff


def sha256d(payload):
    return hashlib.sha256(hashlib.sha256(payload).digest()).digest()


def short(payload):
    if len(payload) > 75:
        raise ValueError("Expected a single direct data push")
    return bytes([len(payload)]) + payload


def build():
    script = bytes.fromhex("04ffff001d0104") + short(MESSAGE)
    output = b"\x6a" + short(TAG)  # Zero-value, provably unspendable OP_RETURN
    coinbase = (struct.pack("<iB", 1, 1) + bytes(32) + b"\xff"*4 + short(script)
                + b"\xff"*4 + b"\x01" + bytes(8) + short(output) + bytes(4))
    merkle = sha256d(coinbase)
    prefix = struct.pack("<I", 1) + bytes(32) + merkle + struct.pack("<II", STAMP, BITS)
    target = (BITS & 0x7fffff) << (8 * ((BITS >> 24)-3))
    for nonce in range(2**32):
        header = prefix + struct.pack("<I", nonce)
        digest = sha256d(header)
        if int.from_bytes(digest, "little") <= target:
            return dict(network="classicdev", revision=1, unit="tBC", live_funds=False,
                        genesis_hash=digest[::-1].hex(), merkle_root=merkle[::-1].hex(),
                        timestamp=STAMP, headline=MESSAGE.decode(), block_version=1,
                        nonce=nonce, bits=f"{BITS:08x}", header_hex=header.hex(),
                        coinbase_hex=coinbase.hex(), genesis_subsidy=0,
                        message_start="c4bcd7a1", p2p_port=29443, rpc_port=29442,
                        bech32_hrp="bcdev", base58=dict(p2pkh=28, p2sh=88, wif=156,
                        xpub="0451bc1e", xprv="0451bce4"), nominal_spacing_seconds=60,
                        fixed_difficulty=True, halving_interval=210000, first_subsidy=50,
                        coinbase_maturity=100)
    raise RuntimeError("No valid header")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    data = build()
    if args.check:
        if data != json.loads(MANIFEST.read_text(encoding="utf8")):
            raise SystemExit("Genesis or parameter mismatch")
        print("Verified", data["genesis_hash"])
    else:
        print(json.dumps(data, indent=2))
