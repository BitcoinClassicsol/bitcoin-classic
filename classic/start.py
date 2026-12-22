#!/usr/bin/env python3
"""Run two Bitcoin Classic nodes and a read-only explorer on this computer."""
import argparse
import contextlib
import http.client
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
NETWORK = json.loads((ROOT / "classic/network.json").read_text(encoding="utf-8"))
WIN = os.name == "nt"
BINDIR = ROOT / "bin" if (ROOT / "bin").is_dir() else ROOT / "build/bin"
DEFAULT_STATE = ((Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BitcoinClassicLab")
                 if WIN else Path.home() / ".bitcoinclassic-lab")
RPC = NETWORK["rpc_port"]
P2P = NETWORK["p2p_port"]
EXE = ".exe" if WIN else ""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait_until(fn, name, seconds=65):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return
        time.sleep(0.25)
    raise RuntimeError("Timed out waiting for " + name)


def check_ports(ports):
    for port in ports:
        with socket.socket() as s:
            if not WIN:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
            except OSError as e:
                raise RuntimeError(f"Port {port} is in use. Close another running lab first.") from e


class Node:
    def __init__(self, index, base, bindir):
        self.idx = index
        self.name = ("producer", "receiver")[index]
        self.path = base / self.name
        self.rpc = RPC + 10 * index
        self.peer = P2P + 10 * index
        self.daemon = bindir / ("bitcoinclassicd" + EXE)
        self.cli = bindir / ("bitcoinclassic-cli" + EXE)
        self.proc = None
        self.log = None
        self.ready = False

    def call(self, *args, raw=False):
        cmd = [str(self.cli), f"-datadir={self.path}", "-noconf", "-rpcconnect=127.0.0.1",
               f"-rpcport={self.rpc}", "-rpcclienttimeout=30", *map(str, args)]
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=45)
        if p.returncode:
            raise RuntimeError(f"{self.name} {args[0]} failed. {p.stderr.strip()}")
        data = p.stdout.strip()
        if raw:
            return data
        try:
            return json.loads(data)
        except ValueError:
            return data

    def check_alive(self):
        if self.proc.poll() is not None:
            raise RuntimeError(f"{self.name} exited. Check {self.path / 'console.log'} and debug.log")

    def start(self):
        self.path.mkdir(exist_ok=True, mode=0o700)
        (self.path / "wallets").mkdir(exist_ok=True, mode=0o700)
        self.log = (self.path / "console.log").open("ab")
        options = [f"-datadir={self.path}", "-noconf", "-nosettings", "-chain=classicdev",
                   "-server=1", "-daemon=0", "-txindex=1", "-dnsseed=0", "-fixedseeds=0",
                   "-discover=0", "-dns=0", "-listenonion=0", "-natpmp=0", "-onlynet=ipv4",
                   "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1", f"-rpcport={self.rpc}",
                   f"-port={self.peer}", "-fallbackfee=0.00002000", "-dbcache=64",
                   "-keypool=40", "-par=2", "-printtoconsole=0"]
        if WIN:
            options.remove("-daemon=0")
        if self.idx == 0:
            options += ["-listen=1", f"-bind=127.0.0.1:{self.peer}", "-connect=0"]
        else:
            options += ["-listen=0", f"-connect=127.0.0.1:{P2P}"]
        self.proc = subprocess.Popen([str(self.daemon), *options], stdout=self.log,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WIN else 0,
                                     start_new_session=not WIN)

        def online():
            self.check_alive()
            if not (self.path / ".cookie").is_file():
                return False
            try:
                genesis = self.call("getblockhash", 0, raw=True)
            except RuntimeError:
                return False
            require(genesis == NETWORK["genesis_hash"], "Unexpected genesis, refusing to use this node")
            return True

        wait_until(online, self.name + " RPC", 90)
        self.ready = True
        require(self.call("getblockchaininfo")["chain"] == "classicdev", "Wrong network name")
        require("BitcoinClassicDev" in self.call("getnetworkinfo")["subversion"], "Wrong client")
        wallets = self.call("listwalletdir")["wallets"]
        if self.name not in [item["name"] for item in wallets]:
            self.call("createwallet", self.name)
        elif self.name not in self.call("listwallets"):
            self.call("loadwallet", self.name)

    def close(self):
        if self.proc is not None and self.proc.poll() is None:
            if self.ready:
                with contextlib.suppress(Exception):
                    self.call("stop")
            else:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=35)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait(timeout=15)
        if self.log:
            self.log.close()


def sync(a, b):
    tip = a.call("getbestblockhash")
    wait_until(lambda: b.call("getbestblockhash") == tip, "the second node to validate the same tip")
    return tip


def mine(a, b, count):
    address = a.call("getnewaddress", "block", "bech32")
    require(address.startswith("bcdev1"), "Unexpected mining address")
    ids = a.call("generatetoaddress", count, address)
    require(len(ids) == count, "Block generation stopped early")
    return sync(a, b)


def payment(a, b):
    recipient = b.call("getnewaddress", "transfer", "bech32m")
    require(recipient.startswith("bcdev1p"), "Wrong receiver prefix")
    txid = a.call("-named", "sendtoaddress", "address=" + recipient, "amount=1", "fee_rate=2")
    mine(a, b, 1)
    def confirmed():
        try:
            tx = b.call("gettransaction", txid)
        except RuntimeError:
            return False
        return tx["confirmations"] >= 1 and tx["amount"] == 1
    wait_until(confirmed, "1 tBC in the receiver wallet")
    print("Confirmed 1 tBC on the second node. Transaction", txid, flush=True)
    return txid


def explorer_json(port, endpoint):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        conn.request("GET", "/api/" + endpoint)
        reply = conn.getresponse()
        data = json.loads(reply.read())
        require(reply.status == 200, "Explorer failed. " + str(data))
        return data
    finally:
        conn.close()


def ensure_lab(base):
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    flag = base / "classic-lab.json"
    if not flag.exists():
        require(not any(base.iterdir()), "Choose an empty lab folder to avoid reusing other wallets")
        flag.write_text(json.dumps({"genesis": NETWORK["genesis_hash"]}), encoding="utf8")
    require(json.loads(flag.read_text(encoding="utf8"))["genesis"] == NETWORK["genesis_hash"],
            "Incompatible lab data")


def run(args, base):
    for program in ("bitcoinclassicd", "bitcoinclassic-cli"):
        require((args.bin / (program + EXE)).is_file(), "Missing " + program + ". Run classic/build.sh first.")
    ensure_lab(base)
    check_ports([RPC, RPC + 10, P2P, args.port])
    a, b = [Node(i, base, args.bin) for i in range(2)]
    print("BITCOIN CLASSIC   |   LOCAL DEVNET   |   TEST UNITS ONLY", flush=True)
    print("Starting two local nodes. Data in", base, flush=True)
    try:
        a.start()
        b.start()
        wait_until(lambda: all(any("BitcoinClassicDev" in p["subver"] for p in n.call("getpeerinfo"))
                               for n in (a, b)), "peer handshake")
        sync(a, b)
        print("Two peers connected. Genesis", NETWORK["genesis_hash"], flush=True)
        height = a.call("getblockcount")
        if height < 101:
            print("Creating the initial 101 test blocks for coinbase maturity.", flush=True)
            mine(a, b, 101-height)
        if args.self_test:
            # Refuse genuine Bitcoin addresses and verify both nodes decoded the same header.
            for node in (a, b):
                require(not node.call("validateaddress", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")["isvalid"],
                        "A Bitcoin address was accepted")
                require(node.call("getblockheader", NETWORK["genesis_hash"], "false", raw=True)
                        == NETWORK["header_hex"], "Header mismatch")
            require(a.call("getblock", a.call("getblockhash", 1), 2)["tx"][0]["vout"][0]["value"]
                    == NETWORK["first_subsidy"], "Subsidy mismatch")
        txid = payment(a, b) if height < 102 or args.self_test else None
        tip = sync(a, b)
        explorer_cmd = [sys.executable, "-u", str(ROOT / "explorer/server.py"), "--datadir",
                        str(a.path), "--rpcport", str(a.rpc), "--port", str(args.port)]
        with (base / "explorer.log").open("ab") as log:
            server = subprocess.Popen(explorer_cmd, stdout=log, stderr=subprocess.STDOUT)
            try:
                def live():
                    require(server.poll() is None, f"Explorer stopped. See {base / 'explorer.log'}")
                    try:
                        return explorer_json(args.port, "status")["hash"] == tip
                    except OSError:
                        return False
                wait_until(live, "explorer")
                url = f"http://127.0.0.1:{args.port}/"
                print(f"Both nodes at height {a.call('getblockcount')}   |   {url}", flush=True)
                if args.self_test:
                    require(all(n.call("verifychain", 4, 0) for n in (a, b)), "Chain verification failed")
                    require(explorer_json(args.port, "block/0")["hash"] == NETWORK["genesis_hash"], "Explorer genesis")
                    require(txid in explorer_json(args.port, "block/" + tip)["tx"], "Payment missing in explorer")
                    wait_until(lambda: a.call("getindexinfo", "txindex").get("txindex", {}).get("synced"), "txindex")
                    tx = explorer_json(args.port, "tx/" + txid)
                    require(tx["txid"] == txid and tx["blockhash"] == tip, "Explorer transaction mismatch")
                    proof = dict(network=NETWORK["network"], genesis=NETWORK["genesis_hash"],
                                 height=a.call("getblockcount"), producer_tip=tip, receiver_tip=b.call("getbestblockhash"),
                                 transfer_id=txid, confirmed_tBC=b.call("gettransaction", txid)["amount"],
                                 verifychain_level=4, verified_nodes=2, peer_transport=a.call("getpeerinfo")[0].get("transport_protocol_type"),
                                 explorer_verified=True, btc_address_rejected=True)
                    print(json.dumps(proof, indent=2), flush=True)
                    if args.report:
                        args.report.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf8")
                    return
                if not args.no_browser:
                    webbrowser.open(url)
                print("Explorer ready. Leave this window open. Press Ctrl+C to stop both nodes.", flush=True)
                next_block = time.monotonic() + 60
                while True:
                    a.check_alive()
                    b.check_alive()
                    require(server.poll() is None, "Explorer stopped")
                    if not args.manual and time.monotonic() >= next_block:
                        print("New local test block", mine(a, b, 1), flush=True)
                        next_block = time.monotonic() + 60
                    time.sleep(0.5)
            finally:
                if server.poll() is None:
                    server.terminate()
                server.wait(timeout=10)
    finally:
        try:
            b.close()
        finally:
            a.close()
        print("Local lab stopped.", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bin", type=Path, default=BINDIR)
    ap.add_argument("--state", type=Path, help="Empty or previously initialized lab directory")
    ap.add_argument("--port", type=int, default=8080, help="Local browser port")
    ap.add_argument("--self-test", action="store_true", help="Use fresh temporary wallets, make a transfer and exit")
    ap.add_argument("--report", type=Path, help="Save verification JSON during --self-test")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--manual", action="store_true", help="Skip the automatic one-minute block timer")
    args = ap.parse_args()
    if args.self_test and args.state:
        ap.error("Self-test requires temporary data. Omit --state.")
    if args.report and not args.self_test:
        ap.error("--report requires --self-test")
    if args.port in [RPC, P2P, RPC+10, P2P+10] or not 1024 <= args.port <= 65535:
        ap.error("Choose an unused explorer port from 1024 to 65535")
    args.bin = args.bin.resolve()
    if not WIN:
        os.umask(0o077)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        if args.self_test:
            with tempfile.TemporaryDirectory(prefix="classic-lab-") as tmp:
                run(args, Path(tmp))
        else:
            run(args, (args.state or DEFAULT_STATE).resolve())
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        sys.exit(f"Bitcoin Classic stopped. {exc}")


if __name__ == "__main__":
    main()
