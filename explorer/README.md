# Bitcoin Classic block explorer

Use this read-only viewer with a local `classicdev` node. Transactions are denominated in **tBC**, the developer network's test coins. The viewer shows actual RPC data and never connects to a block data service.

## Start

From the repository root, pass the directory containing the running node's `.cookie` file. Replace the directory in the command with your node's data directory.

```sh
python3 explorer/server.py --datadir /path/to/node-data
```

Open [127.0.0.1:8080](http://127.0.0.1:8080). Set `--rpcport` if the node uses a port other than 29442. Set `--port` for a different web port. The default `--host` is 127.0.0.1 and only loopback addresses are accepted. Press Ctrl+C to stop the viewer. The Python server uses the standard library and needs read access to the cookie.

The overview checks the chain tip, peers and mempool every ten seconds while visible. Open a height for the block contents, then select a transaction to inspect its inputs and outputs. To search historical transactions directly by ID, enable `-txindex=1` on the node and allow time for the index to sync. Transactions within available blocks can be opened from those blocks without a transaction index. Reload a detail page to update confirmations.

## Local HTTP API

| GET route | Returns |
| --- | --- |
| `/api/status` | Tip height and hash, genesis hash, peer count, mempool size and sync flag |
| `/api/blocks` | Ten most recent block headers, newest first |
| `/api/blocks?before=100` | Up to ten headers below height 100 |
| `/api/block/0` | Block data and transaction IDs by height or block hash |
| `/api/tx/<txid>` | Transaction inputs, outputs and confirmation data |
| `/api/tx/<txid>?block=<hash>` | Transaction from a specific block |

The server compares block zero with `classic/network.json` for each API request. A mismatch returns HTTP 409. A missing node or unreadable cookie returns HTTP 503. Only fixed read operations are exposed. Keep the viewer, node RPC and authentication cookie private. The viewer has no user authentication of its own.

## Tests

```sh
python3 -B explorer/test_explorer.py
```

The tests use a temporary cookie and a local mock node. They check reverse-order RPC batches, paging, transaction lookup, genesis handling, host restrictions and error responses.
