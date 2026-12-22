#!/usr/bin/env python3
"""Read-only explorer for the Bitcoin Classic developer network."""
import argparse
import base64
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import re
import socket
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
HASH = re.compile(r"[0-9a-fA-F]{64}")
HEIGHT = re.compile(r"[0-9]{1,10}")
PAGE = 10
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), "/coin.svg": ("coin.svg", "image/svg+xml")}


class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Node:
    """Only local, cookie-authenticated RPC. Never forward a browser-provided method."""
    def __init__(self, datadir, port, genesis):
        self.cookie = datadir / ".cookie"
        self.port = port
        self.genesis = genesis

    def request(self, calls):
        cookie = self.cookie.read_bytes().strip()
        headers = {"Authorization": "Basic " + base64.b64encode(cookie).decode(),
                   "Content-Type": "application/json"}
        body = [{"jsonrpc": "2.0", "id": i, "method": method, "params": args}
                for i, (method, *args) in enumerate(calls)]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            conn.request("POST", "/", json.dumps(body), headers)
            response = conn.getresponse()
            if response.status == 401:
                raise Problem(503, "Node authentication failed. Check the node data directory and RPC port.")
            if response.status != 200:
                raise Problem(503, "The node is starting or busy. Try again shortly.")
            rows = json.loads(response.read(32 * 1024 * 1024))
        finally:
            conn.close()
        results = {row["id"]: row for row in rows}
        for i, (method, *_) in enumerate(calls):
            error = results[i].get("error")
            if not error:
                continue
            code = error["code"]
            if code == -28:
                raise Problem(503, "The node is warming up. Try again shortly.")
            if method == "getrawtransaction" and code in (-5, -8):
                raise Problem(404, "Transaction unavailable. Check the ID or open it from its block. Global lookup needs a synced transaction index.")
            if code in (-5, -8):
                raise Problem(404, "Block unavailable. Check the height or hash on this developer network.")
            if code == -1 and method == "getblock":
                raise Problem(404, "This block is unavailable on the node. The node may have pruned it.")
            raise Problem(503, "The node could not finish this request. Check the node log.")
        return [results[i]["result"] for i in range(len(calls))]

    def one(self, *call):
        return self.request([call])[0]

    def check(self):
        if self.one("getblockhash", 0) != self.genesis:
            raise Problem(409, "Wrong network. The connected node has a different genesis block.")


def height(value):
    if not HEIGHT.fullmatch(value) or int(value) > 2147483647:
        raise Problem(400, "Enter a valid block height.")
    return int(value)


def hash_id(value):
    if not HASH.fullmatch(value):
        raise Problem(400, "Enter a 64-character block hash or transaction ID.")
    return value.lower()


def block_row(block):
    return {k: block[k] for k in ("height", "hash", "nTx", "time")}


def api(node, path, query):
    node.check()
    if path == "/api/status":
        chain, peers, pool = node.request([("getblockchaininfo",), ("getconnectioncount",),
                                           ("getmempoolinfo",)])
        return {"height": chain["blocks"], "hash": chain["bestblockhash"], "peers": peers,
                "mempool": pool["size"], "genesis": node.genesis,
                "syncing": chain["initialblockdownload"]}
    if path == "/api/blocks":
        tip = node.one("getblockcount")
        top = min(tip, height(query["before"][0]) - 1) if "before" in query else tip
        if top < 0:
            return {"blocks": [], "tip": tip}
        ids = node.request([("getblockhash", n) for n in range(top, max(-1, top - PAGE), -1)])
        rows = node.request([("getblockheader", block_id) for block_id in ids])
        return {"blocks": [block_row(row) for row in rows], "tip": tip}
    if path.startswith("/api/block/"):
        value = path[len("/api/block/"):]
        block_hash = hash_id(value) if HASH.fullmatch(value) else node.one("getblockhash", height(value))
        block = node.one("getblock", block_hash, 1)
        return {**block_row(block), **{k: block[k] for k in
                ("confirmations", "size", "weight", "merkleroot", "nonce", "bits",
                 "previousblockhash", "nextblockhash", "tx") if k in block}}
    if path.startswith("/api/tx/"):
        txid = hash_id(path[len("/api/tx/"):])
        args = [hash_id(query["block"][0])] if "block" in query else []
        try:
            tx = node.one("getrawtransaction", txid, True, *args)
        except Problem as error:
            if error.status != 404 or (args and args[0] != node.genesis):
                raise
            # Core excludes the genesis coinbase from getrawtransaction.
            genesis = node.one("getblock", node.genesis, 2)
            if genesis["tx"][0]["txid"] != txid:
                raise
            tx = {**genesis["tx"][0], "blockhash": node.genesis,
                  "blocktime": genesis["time"], "confirmations": genesis["confirmations"]}
        result = {k: tx[k] for k in ("txid", "blockhash", "confirmations", "blocktime",
                                      "size", "vsize", "weight", "version", "locktime") if k in tx}
        result["inputs"] = [{"coinbase": True} if "coinbase" in vin else
                            {"txid": vin["txid"], "vout": vin["vout"]} for vin in tx["vin"]]
        result["outputs"] = [{"n": v["n"], "value": f'{v["value"]:.8f}',
                              "address": v["scriptPubKey"].get("address"),
                              "type": v["scriptPubKey"]["type"]} for v in tx["vout"]]
        return result
    raise Problem(404, "Unknown explorer route.")


class Handler(BaseHTTPRequestHandler):
    server_version = "ClassicExplorer"
    sys_version = ""

    def reply(self, code, kind, value):
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if (self.headers.get("Host", "").lower() not in self.server.allowed_hosts
                or self.headers.get("Sec-Fetch-Site", "") == "cross-site"):
            return self.reply(403, "application/json", {"error": "Use the local explorer URL."})
        try:
            url = urlsplit(self.path)
            if url.path in FILES:
                filename, mime = FILES[url.path]
                return self.reply(200, mime, (ROOT / filename).read_bytes())
            if not url.path.startswith("/api/"):
                raise Problem(404, "Unknown explorer route.")
            query = parse_qs(url.query, keep_blank_values=True, max_num_fields=3)
            result = api(self.server.node, url.path, query)
            self.reply(200, "application/json", result)
        except Problem as exc:
            self.reply(exc.status, "application/json", {"error": exc.message})
        except (OSError, http.client.HTTPException, json.JSONDecodeError, TypeError, KeyError):
            self.reply(503, "application/json", {"error": "Cannot reach the local node. Check the data directory, RPC port and node status."})
        except ValueError:
            self.reply(400, "application/json", {"error": "Invalid explorer URL."})


class Explorer(ThreadingHTTPServer):
    def __init__(self, node, host, port):
        if host == "localhost":
            host = "127.0.0.1"
        ip = ipaddress.ip_address(host)
        if not ip.is_loopback:
            raise ValueError("Explorer must bind to a loopback address.")
        self.address_family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
        super().__init__((host, port), Handler)
        self.node = node
        label = f"[{ip}]" if ip.version == 6 else str(ip)
        self.allowed_hosts = {f"{name}:{self.server_port}" for name in (label, "localhost")}
        if self.server_port == 80:
            self.allowed_hosts.update((label, "localhost"))
        self.url = f"http://{label}:{self.server_port}/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datadir", type=Path, required=True, help="Directory containing the node's .cookie")
    parser.add_argument("--rpcport", type=int, default=29442)
    parser.add_argument("--host", default="127.0.0.1", help="Local loopback address")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    try:
        network = json.loads((ROOT.parent / "classic/network.json").read_text())
        genesis = hash_id(network["genesis_hash"])
        node = Node(args.datadir.expanduser(), args.rpcport, genesis)
        with Explorer(node, args.host, args.port) as server:
            print(f"Bitcoin Classic developer network explorer at {server.url}", flush=True)
            server.serve_forever()
    except (OSError, ValueError, KeyError, Problem, OverflowError) as error:
        parser.error(str(error))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
