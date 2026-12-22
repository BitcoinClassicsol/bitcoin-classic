# Two private Bitcoin Classic nodes

This installer runs two persistent **classicdev** services. It does not order servers or modify cloud firewalls. Coins on these hosts are for testing only. The network has no automatic miner. The optional first-block test creates one block when both nodes are still at genesis.

## Prepare the hosts

1. Use two separate Ubuntu 24.04 x86-64 VMs on one private subnet. For a first build, allow around 4 GiB RAM, 2 vCPUs and 15 GiB free disk per VM. Use a larger VM or swap if compilation runs out of memory. Enable outbound access to Ubuntu package mirrors.
2. From your workstation, reach each private IPv4 address over the same LAN, a VPN or an SSH jump host configured in OpenSSH. Both hosts need a non-root login with passwordless sudo. Use the same username on each. Add **only your public SSH key** to that login on the servers. Keep private keys on your workstation. Connect to each host once and verify its SSH fingerprint against its console before trusting it.
3. Limit inbound SSH to your management machine or jump host. Allow inbound TCP 29443 on the first VM only from the second VM’s private IP. Deny public access to both nodes. Keep TCP 29442 closed on both. The second VM makes the sole peer connection.

## Run from a clean checkout

Use Python 3 and OpenSSH on your workstation. Substitute your VM addresses for the examples. Supply `--user alice` if your SSH user differs from `ubuntu`.

```sh
python3 hosting/deploy.py 10.23.4.11 10.23.4.12 --dry-run
python3 hosting/deploy.py 10.23.4.11 10.23.4.12 --apply --mine-first
python3 hosting/deploy.py 10.23.4.11 10.23.4.12 --check
```

- The default plan runs offline. The installer rejects public IPs, the root login and repeated addresses.
- `--apply` checks both hosts, uploads the build inputs and node configuration over SSH, installs build dependencies, then compiles the fork in parallel on the two VMs. Each build uses one compiler job by default. Increase `--jobs` only if memory allows. The services start after both builds succeed.
- The installer checks block zero against [network.json](../classic/network.json), verifies the direction and IP of each peer connection and compares both chain tips. With `--mine-first`, it creates a development wallet on the first VM, generates a block and checks the second VM's block hash at height 1. Omit that flag to leave fresh hosts at block zero. `--check` verifies running nodes without installing or mining.
- An identical installation can resume. The installer refuses to overwrite another installation or change a running deployment to a different build or network. If interrupted during installation, inspect the paths below on both machines. A failed second installation can leave the first service running.

## Operations

Run these commands **on a VM**. RPC uses the service account’s local authentication cookie.

```sh
sudo systemctl status bitcoinclassic-devnet
sudo journalctl -u bitcoinclassic-devnet -n 60 --no-pager
sudo -u bcdevnet /opt/bitcoinclassic-devnet/bitcoinclassic-cli \
    -datadir=/var/lib/bitcoinclassic-devnet \
    -conf=/etc/bitcoinclassic-devnet/bitcoinclassic.conf getblockchaininfo
```

To stop a node and prevent it from starting after reboot, use `sudo systemctl disable --now bitcoinclassic-devnet` on that VM. The chain data and test wallet remain in `/var/lib/bitcoinclassic-devnet`. The unit lives under `/etc/systemd/system`, the configuration and release marker under `/etc/bitcoinclassic-devnet`, and build inputs under the SSH user’s `~/.cache/bitcoinclassic-devnet`. Keep test wallets and cookies out of Git. Run `python3 hosting/test_deploy.py` for offline tests of the deployment plan and verification logic.
