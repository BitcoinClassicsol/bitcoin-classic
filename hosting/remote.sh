#!/usr/bin/env bash
# Run by deploy.py over SSH as an unprivileged Ubuntu user.
set -euo pipefail
umask 077
action=$1
address=$2
release=$3
jobs=$4
unit=bitcoinclassic-devnet.service
etc=/etc/bitcoinclassic-devnet
bin=/opt/bitcoinclassic-devnet
data=/var/lib/bitcoinclassic-devnet
staging="$HOME/.cache/bitcoinclassic-devnet/$release"
fail() { printf '%s\n' "$*" >&2; exit 1; }

if [[ "$action" == preflight ]]; then
    . /etc/os-release
    [[ "$ID:$VERSION_ID:$(uname -m)" == ubuntu:24.04:x86_64 ]] || fail "Use Ubuntu 24.04 x86_64"
    [[ $EUID != 0 && -d /run/systemd/system ]] || fail "Use an unprivileged SSH account on a systemd VM"
    sudo -n true || fail "Passwordless sudo needed"
    ip -o -4 addr | awk '{print $4}' | cut -d / -f1 | grep -Fxq "$address" || fail "IP is not assigned here"
    # No automatic upgrade, takeover or reuse of an unrelated service or datadir.
    if sudo -n test -f "$etc/release"; then
        [[ "$(sudo -n cat "$etc/release")" == "$release" ]] || fail "Deployment differs. Inspect the existing service before changing it."
        echo installed
    else
        for path in "$etc" "$bin" "$data" /etc/systemd/system/"$unit"; do
            if sudo -n test -e "$path" || sudo -n test -L "$path"; then fail "Path already exists: $path"; fi
        done
        if getent passwd bcdevnet >/dev/null || getent group bcdevnet >/dev/null || systemctl cat "$unit" >/dev/null 2>&1; then
            fail "Service or account already exists"
        fi
        if [[ -n "$(ss -Hltn 'sport = :29442 or sport = :29443')" ]]; then fail "A required port is already in use"; fi
        echo fresh
    fi
    exit 0
fi
if [[ "$action" == build ]]; then
    cd "$staging"
    sudo -n apt-get -q update </dev/null >&2
    sudo -n env DEBIAN_FRONTEND=noninteractive apt-get -y -q install --no-install-recommends \
        build-essential cmake ninja-build pkg-config libboost-dev libevent-dev libsqlite3-dev python3 </dev/null >&2
    JOBS="$jobs" bash classic/build.sh </dev/null >&2
    test -x build/bin/bitcoinclassicd && test -x build/bin/bitcoinclassic-cli || fail "Missing fork binaries"
    exit 0
fi
if [[ "$action" == install ]]; then
    cd "$staging"
    # Fail on conflicting installation. Only these dedicated paths are managed.
    sudo -n mkdir "$etc" "$bin"
    sudo -n chmod 0755 "$etc" "$bin"
    sudo -n useradd --system --user-group --home-dir "$data" --no-create-home --shell /usr/sbin/nologin bcdevnet
    sudo -n install -m 0755 build/bin/bitcoinclassicd build/bin/bitcoinclassic-cli "$bin/"
    sudo -n install -m 0644 bitcoinclassic.conf "$etc/bitcoinclassic.conf"
    sudo -n install -m 0644 "$unit" "/etc/systemd/system/$unit"
    sudo -n systemctl daemon-reload
    printf '%s\n' "$release" | sudo -n tee "$etc/release" >/dev/null
elif [[ "$action" != resume ]]; then
    fail "Unknown deployment action"
fi
sudo -n systemctl enable --now "$unit"
