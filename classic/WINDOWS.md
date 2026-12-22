# Windows x64 console build

The Windows kit runs the same development network as the Linux build.
The daemon, RPC client and wallet tool are unsigned console applications.
Use disposable test wallets. Keep the local chain data separate from Bitcoin.

## Build from Linux

Run the following in the source root on Debian 13 x86_64. For a WSL build,
keep the source and build files on the Linux filesystem.

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake ninja-build curl ca-certificates \
  python3 g++-mingw-w64-x86-64-posix binutils-mingw-w64-x86-64 libboost1.83-dev
python3 classic/genesis.py --check
JOBS=2 bash classic/windows-build.sh
```

The script uses the MinGW-w64 POSIX compiler, stages only Boost headers
and metadata, and verifies SQLite 3.50.4 against the SHA-256 in the upstream
dependency recipe. C++ optimization is disabled for this development build.
Output goes to `build-win64/bin/` by default. The script prints the imported
DLLs and computes SHA-256 for each executable. File hashes can vary with the
toolchain and build metadata.

## Test on Windows

From the source root, use PowerShell and Python 3.10 or newer to test your
build. The command creates temporary wallets, connects two local peers, sends
one test unit and checks the explorer before shutting down.

```powershell
py -3 .\classic\start.py --bin .\build-win64\bin --self-test
```

For an extracted Windows kit with a bundled Python runtime, use the supplied
launcher. To test with a system Python, run the same command with
`--bin .\bin`. The test requires no Bitcoin, external peer, private key or
wallet import.

Keep the notices supplied with the Windows kit when redistributing binaries.
