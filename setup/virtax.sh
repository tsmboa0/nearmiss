#!/bin/bash
# Installs virtax on this computer, as a cluster of a single server, with its Python library beside it.
#
#   setup/virtax.sh && . ~/virtax/env.sh
#
# It needs Ubuntu 26.04 on x86-64 with /dev/kvm, 8 GB of memory, 50 GB of free disk and sudo without a password. It adds a
# kernel module, network rules and services to the system, so use a server that you can spare. GitHub's free machines will do.
set -euo pipefail
export VIRTAX_VERSION=${VIRTAX_VERSION:-0.1.29}         # what Nearmiss was tested with
RELEASES=https://storage.googleapis.com/virtax-releases
say(){ echo "[$(date +%H:%M:%S)] $*"; }

[ -c /dev/kvm ] || { echo "there is no /dev/kvm here: virtax needs a computer that can run virtual machines"; exit 1; }
read -r CARD IP < <(ip -4 route get 1.1.1.1 | sed -n 's/.* dev \([^ ]*\).* src \([^ ]*\).*/\1 \2/p')
mkdir -p ~/virtax && chmod 700 ~/virtax && cd ~/virtax          # .virtax-state in here holds the cluster's keys

say "letting the installer reach this computer over SSH"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server python3-venv > apt.log 2>&1 || { tail -20 apt.log; exit 1; }
sudo systemctl enable -q --now ssh
mkdir -p ~/.ssh && chmod 700 ~/.ssh
[ -f key ] || ssh-keygen -q -t ed25519 -N '' -C 'virtax installer' -f key
grep -qF "$(cat key.pub)" ~/.ssh/authorized_keys 2>/dev/null || cat key.pub >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
grep -q '^Host virtax-here$' ~/.ssh/config 2>/dev/null || cat >> ~/.ssh/config <<END
Host virtax-here
  HostName $IP
  User $USER
  IdentityFile $PWD/key
  IdentitiesOnly yes
  StrictHostKeyChecking accept-new
END
ssh -o BatchMode=yes virtax-here sudo -n true

say "getting virtax $VIRTAX_VERSION"
[ -x virtax-install ] || curl -fsSL $RELEASES/install-virtax-install.sh | sh
[ -x ~/.local/bin/vx ] || curl -fsSL $RELEASES/install-vx.sh | sh
[ -x venv/bin/python ] || python3 -m venv venv
venv/bin/pip install -q --disable-pip-version-check "virtax==$VIRTAX_VERSION" numpy pytest

if [ ! -f cluster.toml ]; then
	./virtax-install init --example single-node > /dev/null
	# virtax keeps 20 GiB of the disk free besides its pool. Its programs and the kernel's headers take up to 6 more.
	POOL=$(($(df -BG --output=avail / | tail -1 | tr -dc 0-9) - 26))
	[ "$POOL" -ge 20 ] || { echo "the disk is too full: virtax needs 46 GiB of it"; rm cluster.toml; exit 1; }
	[ "$POOL" -le 64 ] || POOL=64
	python3 - "$IP" "$CARD" "$POOL" "$VIRTAX_VERSION" <<'END'
import sys
ip, card, pool, version = sys.argv[1:]
text = open('cluster.toml').read()
for old, new, times in [('version = "latest"', f'version = "{version}"', 1), ('ssh = "ubuntu@192.0.2.10"', 'ssh = "virtax-here"', 1),
                        ('\nat = "192.0.2.10"', f'\nat = "{ip}"', 1), ('blocks = ["192.0.2.10/32"]', f'blocks = ["{ip}/32"]', 2),
                        ('addresses = ["192.0.2.10"]', f'addresses = ["{ip}"]', 1), ('outside = "eth0"', f'outside = "{card}"', 1),
                        ('size = "64GiB"', f'size = "{pool}GiB"', 1)]:
    assert text.count(old) == times, f'{old!r} is in the example {text.count(old)} times, not {times}'
    text = text.replace(old, new)
open('cluster.toml', 'w').write(text)
END
fi

say "installing it"
./virtax-install up cluster.toml
cat > env.sh <<END
export PATH=$PWD/venv/bin:$HOME/.local/bin:\$PATH VIRTAX_API=$IP
export VIRTAX_API_KEY="\$(cat $PWD/.virtax-state/api-key)"
END
. ./env.sh
say "virtax answers:"
vx node list
