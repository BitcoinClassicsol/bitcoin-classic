"""Local RPC and HTTP integration checks. Does not start a blockchain node."""
import base64
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from server import Explorer, Node

GENESIS = f"{1:064x}"
TX = "a" * 64
COOKIE = b"test:only"
ALLOWED = {"getblockhash", "getblockheader", "getblockcount", "getblock", "getrawtransaction",
           "getblockchaininfo", "getconnectioncount", "getmempoolinfo"}


class FakeRPC(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        auth = "Basic " + base64.b64encode(COOKIE).decode()
        if self.headers.get("Authorization") != auth:
            self.send_error(401)
            return
        requests = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        replies = []
        for row in requests:
            method, params = row["method"], row["params"]
            self.server.seen.add(method)
            reply = {"id": row["id"]}
            try:
                reply["result"] = self.answer(method, params)
            except LookupError:
                reply["error"] = {"code": -5, "message": "missing"}
            replies.append(reply)
        body = json.dumps(replies[::-1]).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def answer(self, method, params):
        if method == "getblockhash" and params[0] <= 101:
            return f"{params[0]+1:064x}"
        if method == "getblockcount":
            return 101
        if method == "getblockchaininfo":
            return {"blocks": 101, "bestblockhash": f"{102:064x}", "initialblockdownload": False}
        if method == "getconnectioncount":
            return 1
        if method == "getmempoolinfo":
            return {"size": 0}
        if method in ("getblockheader", "getblock") and 0 < int(params[0], 16) <= 102:
            n = int(params[0], 16) - 1
            return {"height": n, "hash": params[0], "nTx": 1, "size": 910, "weight": 1800,
                    "time": 1797854400 + n * 60, "nonce": 1, "bits": "2000ffff",
                    "merkleroot": TX, "confirmations": 102 - n,
                    "tx": [self.transaction("b"*64) if params[-1] == 2 else TX]}
        if method == "getrawtransaction" and params[0] == TX:
            return self.transaction(TX)
        raise LookupError

    @staticmethod
    def transaction(txid):
        return {"txid": txid, "blockhash": f"{102:064x}", "confirmations": 1,
                "version": 2, "locktime": 0, "size": 160, "vsize": 150, "vin": [{"coinbase": "00"}],
                "vout": [{"n": 0, "value": 0.00000001, "scriptPubKey": {"type": "witness_v0_keyhash"}}]}


@contextmanager
def running(server):
    with server:
        thread = Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def harness():
    with TemporaryDirectory() as tmp, running(ThreadingHTTPServer(("127.0.0.1", 0), FakeRPC)) as rpc:
        rpc.seen = set()
        node = Node(Path(tmp), rpc.server_port, GENESIS)
        node.cookie.write_bytes(COOKIE)
        with running(Explorer(node, "127.0.0.1", 0)) as web:
            yield web, rpc


class Tests(unittest.TestCase):
    def setUp(self):
        ctx = harness()
        self.web, self.rpc = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def get(self, path, code=200, headers=None):
        client = http.client.HTTPConnection("127.0.0.1", self.web.server_port, timeout=3)
        try:
            client.request("GET", path, headers=headers or {})
            result = client.getresponse()
            body = result.read()
            self.assertEqual(code, result.status, body)
            self.assertNotIn(COOKIE, body)
            self.assertTrue(self.rpc.seen <= ALLOWED)
            return json.loads(body)
        finally:
            client.close()

    def test_chain(self):
        self.assertEqual(101, self.get("/api/status")["height"])
        self.assertEqual(list(range(101, 91, -1)), [b["height"] for b in self.get("/api/blocks")["blocks"]])
        self.assertEqual(91, self.get("/api/blocks?before=92")["blocks"][0]["height"])
        self.assertEqual(0, self.get("/api/block/" + GENESIS)["height"])
        self.assertEqual([TX], self.get("/api/block/100")["tx"])
        self.assertEqual("0.00000001", self.get("/api/tx/" + TX)["outputs"][0]["value"])
        self.assertEqual(GENESIS, self.get("/api/tx/" + "b"*64 + "?block=" + GENESIS)["blockhash"])

    def test_errors(self):
        self.get("/api/block/102", 404)
        self.get("/api/block/-1", 400)
        self.get("/api/tx/unknown", 400)
        self.get("/api/tx/" + "c"*64, 404)
        self.get("/api/sendtoaddress", 404)
        self.get("/../.cookie", 404)
        self.get("/api/status", 403, {"Host": "bad.example"})
        self.web.node.genesis = "0" * 64
        self.get("/api/status", 409)
        self.web.node.cookie.write_bytes(b"unrecognized")
        self.get("/api/status", 503)
        self.web.node.cookie.unlink()
        self.get("/api/status", 503)

    def test_loopback_only(self):
        with self.assertRaises(ValueError):
            Explorer(self.web.node, "0.0.0.0", 0)


if __name__ == "__main__":
    unittest.main()
