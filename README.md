<p align="center"><img src="explorer/coin.svg" width="88" alt="BC"></p>

# Bitcoin Classic

**An independent Bitcoin Core fork for running a two-node development network.** Start at a new genesis block, create two test wallets, send a payment and inspect it in the included block explorer.

> This is a private development network. Its coins (tBC) have no monetary value. Use fresh test wallets only. No public mainnet, token migration, cross-chain bridge or holder allocation is active.

[Browse the C++ changes](core-changes.diff) · [Download the full source](bitcoin-classic-devnet.tar.gz) · [Download the offline explorer](https://github.com/BitcoinClassicsol/bitcoin-classic/raw/refs/heads/main/Bitcoin-Classic-Explorer.html)

The source archive contains the complete development fork. To keep the project changes easy to review, the repository also exposes the edited source files, launcher, explorer and host tools. The preparation step checks the archive’s SHA-256 and copies those files over the bundled originals in a generated `build-source` directory. Edit files in the repository root and rerun preparation to include your changes. The generated directory is replaced on each run.

## Run it locally

On Ubuntu 24.04 or Debian 13 with Git installed, run the following commands. The initial C++ build takes several minutes. For a small machine, set `JOBS=1`.

```bash
git clone https://github.com/BitcoinClassicsol/bitcoin-classic.git
cd bitcoin-classic
sudo apt-get update
sudo apt-get install -y build-essential cmake ninja-build pkg-config libboost-dev libevent-dev libsqlite3-dev python3
python3 prepare.py
cd build-source
JOBS=2 bash classic/build.sh
python3 classic/start.py
```

The launcher starts two separate processes on your computer. Each node has its own data directory, RPC cookie and wallet. The first run produces 101 development blocks to mature the first block reward. It then sends 1 tBC to the receiver, confirms the transfer in block 102 and opens the [local explorer](http://127.0.0.1:8080/). Select block 102 and its second transaction to see the payment.

Leave the terminal open for one new test block per minute. Press **Ctrl+C** to shut down. Run the last command again to resume. For manual block production after initialization, add `--manual`. On a headless machine, add `--no-browser`. Change the web port with `--port 8181`.

- [Windows build and verification](classic/WINDOWS.md)
- [Explorer and developer API](explorer/README.md)
- [Deploy two private Linux hosts](hosting/README.md)
- [Contribute to the fork](CONTRIBUTING.md)

## Verify the fork

Run these checks from the prepared `build-source` directory. For a direct archive download, use its extracted root instead. The same working directory applies to the Windows and private hosting guides.

```bash
python3 classic/genesis.py --check
python3 -B explorer/test_explorer.py
python3 -B hosting/test_deploy.py
python3 classic/start.py --self-test
```

Run the last command with the regular lab stopped. It starts a disposable pair of nodes, checks the exact genesis header, tests Bitcoin address rejection, confirms a signed transfer, verifies both chains and looks up the payment in the explorer. It removes only its temporary lab when done. Fresh wallets make later block hashes and transaction IDs different on each run.

To query the running lab from a second terminal on Linux, run these commands.

```bash
build/bin/bitcoinclassic-cli -datadir="$HOME/.bitcoinclassic-lab/producer" getblockchaininfo
build/bin/bitcoinclassic-cli -datadir="$HOME/.bitcoinclassic-lab/receiver" -rpcport=29452 getbalance
curl http://127.0.0.1:8080/api/block/102
```

## Network parameters

| Setting | Classic devnet 1 |
| --- | --- |
| Network ID | `classicdev` |
| Genesis block | `004abf2e118a65d6aaca427ba76dcb3e4011241ec96e7a0af86e5d948ab15cbb` |
| Block zero | Zero value, unspendable marker, no beneficiary key |
| Proof of work | SHA-256d, fixed low target difficulty for isolated testing |
| Initial subsidy | 50 tBC, halving every 210,000 blocks |
| Coinbase maturity | 100 blocks |
| Nominal spacing | 60 seconds, paced by the launcher after startup |
| Address prefix | `bcdev1` for SegWit and Taproot |
| P2P / RPC | 29443 / 29442 on the first node, RPC 29452 on the second |
| P2P message start | `c4bcd7a1` |
| Discovery | Explicit peers, no Bitcoin seeds or imported chain state |

The timer is a convenience for local testing. Fixed difficulty allows blocks to be produced rapidly and makes this network unsuitable for economic use. Peer discovery and consensus parameters for any future public network require separate design and review. Never import a Bitcoin wallet, private key or seed phrase. No existing Bitcoin or Solana balances carry over.

See [network.json](classic/network.json), [the genesis generator](classic/genesis.py) and [chain parameters](src/kernel/chainparams.cpp) for the implementation.

## Project status

Two processes on one Linux host completed the test payment and independently validated the same 102-block tip. The wallets and tip survived a restart. The [sample test result](classic/example-result.json) records a separate clean run. A single host tests peer behavior but does not provide geographic or operator independence. Deployment scripts for separate hosts are included. No hosted nodes are advertised.

The next steps are independent operator tests, reconnection and reorganization tests, review of production network rules and public testnet planning. No launch date or final monetary policy has been set.

## Origin and license

This independent project derives from [Bitcoin Core 32.1](https://github.com/bitcoin/bitcoin/tree/v32.1), under the [MIT license](COPYING). There is no affiliation with Bitcoin Core or prior projects sharing the Bitcoin Classic name. The upstream source archive SHA-256 is `a5f2f61e32cf7f790641c9ec306a3c88ca7b5a556946956b1f35ffd7e27813f9`.

Use the instructions above for this fork. Upstream documentation and test fixtures retained for reference describe Bitcoin Core. Tests that assume Bitcoin network constants have not all been ported.
