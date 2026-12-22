"""Offline tests. Run python3 hosting/test_deploy.py in the repository root."""
import contextlib
import io
import json
from pathlib import Path
import tarfile
import unittest
from unittest.mock import patch

import deploy

IPS = ("10.23.4.11", "10.23.4.12")
TARGETS = ["ubuntu@" + ip for ip in IPS]


class TwoNodes(unittest.TestCase):
    def test_dry_run(self):
        with patch.object(deploy, "ssh") as ssh, contextlib.redirect_stdout(io.StringIO()) as out:
            deploy.main([*IPS])
        ssh.assert_not_called()
        self.assertIn("bind=10.23.4.11:29443", out.getvalue())
        self.assertIn("connect=10.23.4.11:29443", out.getvalue())
        for value in ("rpcbind=127.0.0.1", "rpcallowip=127.0.0.1", "dnsseed=0", "txindex=1", "fixedseeds=0"):
            self.assertEqual(out.getvalue().count(value), 2)
        self.assertNotIn("rpcpassword", out.getvalue())

    def test_reject_invalid_plan(self):
        for pair in (("8.8.8.8", IPS[1]), ("127.0.0.1", IPS[1]), (IPS[1], IPS[1]),
                     (*IPS, "--mine-first"), (*IPS, "--user=root"), (*IPS, "--user=invalid;name")):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                deploy.main(pair)

    def test_fail_before_wallet_on_wrong_genesis(self):
        with patch.object(deploy, "rpc", return_value="b"*64) as rpc, self.assertRaises(RuntimeError):
            deploy.verify(TARGETS, "a"*64, True)
        rpc.assert_called_once_with(TARGETS[0], "getblockhash", "0")

    def test_mine_once_with_peer_validation(self):
        height = 0
        def fake(target, *args):
            nonlocal height
            node = TARGETS.index(target)
            if args[0] == "getpeerinfo":
                return json.dumps([{"addr": IPS[1-node] + ":29443", "version": 1, "inbound": node == 0}])
            if args[0] == "getblockchaininfo":
                return json.dumps({"blocks": height, "bestblockhash": str(height)})
            if args[0] == "generatetoaddress":
                self.assertEqual((node, args[1:]), (0, ("1", "dev-address")))
                height += 1
                return '["1"]'
            if args[0] == "getblockhash":
                return args[1]
            return {"listwallets": "[]", "listwalletdir": '{"wallets":[]}', "createwallet": "{}",
                    "-rpcwallet=devnet-block-one": "dev-address"}[args[0]]
        with patch.object(deploy, "rpc", side_effect=fake), contextlib.redirect_stdout(io.StringIO()):
            deploy.verify(TARGETS, "0", False)
            self.assertEqual(height, 0)
            deploy.verify(TARGETS, "0", True)
            deploy.verify(TARGETS, "0", True)
            self.assertEqual(height, 1)

    def test_staging_artifacts(self):
        first_id, data = deploy.bundle(*IPS, True)
        self.assertNotEqual(first_id, deploy.bundle(*reversed(IPS), False)[0])
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            names = tar.getnames()
            for name in ("classic/build.sh", "classic/network.json", "classic/genesis.py",
                         "src/kernel/chainparams.cpp", "bitcoinclassic.conf", deploy.UNIT):
                self.assertIn(name, names)
            for name in names:
                self.assertNotIn(".git", Path(name).parts)
                self.assertNotIn(Path(name).name, (".cookie", ".env", "wallet.dat"))
            unit = tar.extractfile(deploy.UNIT).read().decode()
            self.assertIn("IPAddressAllow=localhost 10.23.4.12/32", unit)
            self.assertIn("IPAddressDeny=any", unit)
            self.assertIn("User=bcdevnet", unit)


if __name__ == "__main__":
    unittest.main()
