# Contributing to Bitcoin Classic

Start with the [local setup](README.md#run-it-locally). Open an issue for the change you want to make and send a pull request from a branch on your own fork. Include the problem, your changes and the exact commands you ran.

Edit the files in the checkout, then run `python3 prepare.py` and build inside `build-source`. This disposable directory is regenerated on every preparation. To change an upstream file that exists only in the archive, copy it into the checkout using the same relative path under `src/` and submit the edited copy.

## Useful first projects

- Add a functional test for reconnecting a peer that missed several blocks.
- Test how the explorer displays competing blocks after a short chain reorganization.
- Port an upstream address or transaction test to the Classic network.
- Test the Windows launcher and report your Windows version and any reproducible failure.

## Review checklist

1. Run the four commands in [Verify the fork](README.md#verify-the-fork) and include the results. A C++ change also needs a fresh build.
2. Keep code changes separate from formatting and generated data. Never commit cookies, private keys, local chain state or real wallet files.
3. Flag changes to consensus, block serialization, address formats or peer discovery. Describe how existing nodes would behave and include a test for the old and new behavior.
4. For changes to local HTTP handlers, preserve loopback binding and the allowlist of read-only operations. Never expose arbitrary RPC to a web page.

Report sensitive findings privately as described in [SECURITY.md](SECURITY.md).
