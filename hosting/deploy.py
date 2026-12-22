#!/usr/bin/env python3
"""Provision a private, two-host Bitcoin Classic devnet. No network activity by default."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import ipaddress
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NETWORKS = [ipaddress.ip_network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
UNIT = "bitcoinclassic-devnet.service"
CLI = ["sudo", "-n", "-u", "bcdevnet", "/opt/bitcoinclassic-devnet/bitcoinclassic-cli",
       "-datadir=/var/lib/bitcoinclassic-devnet", "-conf=/etc/bitcoinclassic-devnet/bitcoinclassic.conf",
       "-rpcconnect=127.0.0.1", "-rpcport=29442", "-rpcwait", "-rpcwaittimeout=60", "-rpcclienttimeout=60"]


def private_ip(s):
    ip = ipaddress.IPv4Address(s)
    if not any(ip in net and ip not in (net.network_address, net.broadcast_address) for net in NETWORKS):
        raise argparse.ArgumentTypeError("Use a private, routed RFC 1918 IPv4 address")
    return str(ip)


def config(ip, peer, listener):
    p2p = f"listen=1\nbind={ip}:29443\nconnect=0" if listener else f"listen=0\nconnect={peer}:29443"
    return f"""# Bitcoin Classic devnet only
server=1
txindex=1
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcport=29442
dnsseed=0
fixedseeds=0
dns=0
discover=0
listenonion=0
natpmp=0
port=29443
{p2p}
"""


def build_files():
    """Include only the source tree and build inputs. Never package a workspace or node datadir."""
    names = ["CMakeLists.txt", "COPYING", "libbitcoinkernel.pc.in", "contrib/filter-lcov.py", "contrib/devtools/split-debug.sh.in",
             "classic/build.sh", "classic/network.json", "classic/genesis.py", "test/fuzz/test_runner.py", "doc/CMakeLists.txt", "doc/Doxyfile.in",
             "test/CMakeLists.txt", "test/config.ini.in"]
    for folder in ("cmake", "src", "share"):
        for file in sorted((ROOT / folder).rglob("*")):
            relative = file.relative_to(ROOT)
            if any(part.startswith(".") or part in ("__pycache__", "build", "wallets") for part in relative.parts):
                continue
            if file.is_file() and (str(relative) == "src/node/data/ip_asn.dat" or file.suffix.lower() not in (".pyc", ".key", ".pem", ".dat", ".sqlite", ".log", ".env")):
                names.append(str(relative))
    for name in names:
        path = ROOT / name
        if path.resolve() != path:
            raise ValueError(f"Refusing symlinked input {name}")
        yield name, path.read_bytes(), 0o755 if path.stat().st_mode & 0o111 else 0o644


def bundle(ip, peer, listener):
    unit = (HERE / (UNIT + ".in")).read_text().replace("@PEER@", peer)
    stream = io.BytesIO()
    digest = hashlib.sha256((HERE / "remote.sh").read_bytes())
    with tarfile.open(fileobj=stream, mode="w:gz", compresslevel=2) as tar:
        def put(name, data, mode):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            digest.update(info.tobuf())
            digest.update(data)
            tar.addfile(info, io.BytesIO(data))
        for entry in build_files():
            put(*entry)
        put("bitcoinclassic.conf", config(ip, peer, listener).encode(), 0o644)
        put(UNIT, unit.encode(), 0o644)
    return digest.hexdigest(), stream.getvalue()


def ssh(target, args, data=None):
    cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no", "-o", "ConnectTimeout=10",
           "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4", target, shlex.join(args)]
    p = subprocess.run(cmd, input=data or b"", stdout=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(f"{target} failed, exit {p.returncode}. Review SSH or service logs.")
    return p.stdout.decode().strip()


def deploy(targets, jobs):
    remote = (HERE / "remote.sh").read_bytes()
    staged = []
    for i, target in enumerate(targets):
        ip = target.split("@")[1]
        release, data = bundle(ip, targets[1-i].split("@")[1], i == 0)

        def action(phase, target=target, ip=ip, release=release):
            return ssh(target, ["bash", "-s", "--", phase, ip, release, str(jobs)], remote)

        state = action("preflight")
        if state not in ("fresh", "installed"):
            raise RuntimeError(f"{target} returned an unexpected preflight result")
        staged.append((target, release, data, action, state))

    def compile_node(node):
        target, release, data, action, state = node
        if state == "fresh":
            print(f"{target} • building as the SSH user", flush=True)
            stage = f'stage="$HOME/.cache/bitcoinclassic-devnet/{release}"'
            ssh(target, ["bash", "-ec", f'umask 077; {stage}; mkdir -p "$stage"; tar -xzf - --no-same-owner -C "$stage"'], data)
            action("build")

    # Preflight both machines before writes. Finish both builds before starting services.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(compile_node, staged))
    for target, _, _, action, state in staged:
        print(f"{target} • enabling {UNIT}", flush=True)
        action("install" if state == "fresh" else "resume")


def rpc(target, *args):
    return ssh(target, [*CLI, *args])


def wait_for_sync(targets, minimum=0):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        tips = []
        for i, target in enumerate(targets):
            peer = targets[1-i].split("@")[1]
            conns = json.loads(rpc(target, "getpeerinfo"))
            if len(conns) > 1 or any(c["addr"].rsplit(":", 1)[0] != peer for c in conns):
                raise RuntimeError(f"{target} has unexpected peers. Check private firewall rules.")
            if conns and conns[0].get("version", 0) and conns[0]["inbound"] == (i == 0):
                info = json.loads(rpc(target, "getblockchaininfo"))
                tips.append((info["blocks"], info["bestblockhash"]))
        if len(tips) == 2 and tips[0] == tips[1] and tips[0][0] >= minimum:
            return tips[0]
        time.sleep(2)
    raise RuntimeError("Timed out waiting for peer handshake and matching chain tips. Check TCP 29443 and journals.")


def verify(targets, genesis, mine_first):
    for target in targets:
        if rpc(target, "getblockhash", "0") != genesis:
            raise RuntimeError(f"{target} has a different genesis block. Stopping before any wallet operation.")
    height, tip = wait_for_sync(targets)
    if mine_first and height == 0:
        node = targets[0]
        wallet = "devnet-block-one"
        if wallet not in json.loads(rpc(node, "listwallets")):
            wallets = json.loads(rpc(node, "listwalletdir"))["wallets"]
            rpc(node, "loadwallet" if any(w["name"] == wallet for w in wallets) else "createwallet", wallet)
        address = rpc(node, f"-rpcwallet={wallet}", "getnewaddress")
        blocks = json.loads(rpc(node, "generatetoaddress", "1", address))
        if len(blocks) != 1:
            raise RuntimeError("The node could not produce a test block.")
        height, tip = wait_for_sync(targets, minimum=1)
        if rpc(targets[1], "getblockhash", "1") != blocks[0]:
            raise RuntimeError("Peer did not validate the expected block 1.")
    print(f"Verified both nodes • genesis {genesis} • height {height} • tip {tip}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("listener", type=private_ip)
    p.add_argument("outbound", type=private_ip)
    p.add_argument("--user", default="ubuntu")
    p.add_argument("--jobs", default=1, type=int, choices=range(1, 17), help="Compiler jobs per VM")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Build and enable both devnet nodes")
    mode.add_argument("--check", action="store_true", help="Verify existing nodes over SSH")
    mode.add_argument("--dry-run", action="store_true", help="Show plan offline (default)")
    p.add_argument("--mine-first", action="store_true", help="With --apply, create one test block only at height 0")
    a = p.parse_args(argv)
    if a.listener == a.outbound or not re.fullmatch("[a-z_][a-z0-9_-]{0,30}", a.user) or a.user == "root":
        p.error("Use two distinct private addresses and a non-root Linux username.")
    if a.mine_first and not a.apply:
        p.error("--mine-first requires --apply")
    manifest = json.loads((ROOT / "classic/network.json").read_text())
    if manifest.get("network") != "classicdev" or manifest.get("live_funds") is not False:
        p.error("Only the private development network is supported.")
    genesis = manifest["genesis_hash"]
    if not re.fullmatch("[0-9a-f]{64}", genesis):
        p.error("Invalid network genesis hash.")
    targets = [f"{a.user}@{ip}" for ip in (a.listener, a.outbound)]
    if not a.apply and not a.check:
        print(f"Offline plan • {UNIT} • {genesis}")
        print(f"{targets[1]} → {targets[0]}:29443 • RPC at 127.0.0.1:29442 on each VM")
        for i, ip in enumerate((a.listener, a.outbound)):
            print(f"\n[{ip}]\n{config(ip, a.outbound if i == 0 else a.listener, i == 0)}")
        return
    if a.apply:
        deploy(targets, a.jobs)
    verify(targets, genesis, a.mine_first)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        sys.exit(f"Deployment stopped • {exc}")
