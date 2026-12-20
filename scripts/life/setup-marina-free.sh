#!/usr/bin/env bash
# Set up Marina's free-time user on her VM (marina-desk, VM 103 on lab2).
# Run as root ON THE VM, once (2026-12-20: done through marina's sudo, which
# this script then removes):
#   scp free-run setup-marina-free.sh bridge-key.pub marina@marina-desk.local:/tmp/
#   ssh marina@marina-desk.local sudo bash /tmp/setup-marina-free.sh /tmp/bridge-key.pub
#
# - user marina-free, home mode 700 (the `marina` user Hermes logs in as
#   can't read it), no sudo, no password
# - the same screen (display :0) through a copy of marina's X cookie
# - SSH only with the bridge's key, and only through /usr/local/bin/free-run
# - outbound traffic limited to DNS and web (80/443)
set -euo pipefail
KEY=${1:?path to the bridge public key}

id marina-free >/dev/null 2>&1 || useradd -m -s /bin/bash -c "Marina free time" marina-free
passwd -l marina-free >/dev/null
chmod 700 /home/marina-free
install -d -o marina-free -g marina-free -m 700 /home/marina-free/play

install -o root -g root -m 755 "$(dirname "$0")/free-run" /usr/local/bin/free-run
dnf -y install xprintidle maim xdotool >/dev/null 2>&1 || true

# The X cookie: marina's, copied for marina-free and refreshed at login.
cat > /usr/local/bin/marina-free-xauth <<'XA'
#!/bin/sh
install -o marina-free -g marina-free -m 600 /home/marina/.Xauthority /home/marina-free/.Xauthority
XA
chmod 755 /usr/local/bin/marina-free-xauth
/usr/local/bin/marina-free-xauth || true
cat > /etc/systemd/system/marina-free-xauth.path <<'P'
[Path]
PathChanged=/home/marina/.Xauthority
[Install]
WantedBy=multi-user.target
P
cat > /etc/systemd/system/marina-free-xauth.service <<'S'
[Service]
Type=oneshot
ExecStart=/usr/local/bin/marina-free-xauth
S
systemctl daemon-reload
systemctl enable --now marina-free-xauth.path

# SSH: root-owned key file, forced command.
install -o root -g root -m 644 "$KEY" /etc/ssh/marina-free.keys
cat > /etc/ssh/sshd_config.d/60-marina-free.conf <<'C'
Match User marina-free
    AuthorizedKeysFile /etc/ssh/marina-free.keys
    ForceCommand /usr/local/bin/free-run
    PasswordAuthentication no
    AllowTcpForwarding no
    X11Forwarding no
    PermitTTY no
C
sshd -t && systemctl reload sshd

# Firewall: marina-free may resolve names and browse the public web, nothing
# else: no SSH or mail, and no web servers on the home network (lab, HA, Mac).
UID_FREE=$(id -u marina-free)
nft list table inet marina_free >/dev/null 2>&1 && nft delete table inet marina_free
nft -f - <<N
table inet marina_free {
  chain out {
    type filter hook output priority 0; policy accept;
    meta skuid $UID_FREE oif lo accept
    meta skuid $UID_FREE udp dport 53 accept
    meta skuid $UID_FREE ip daddr { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 100.64.0.0/10 } tcp dport { 80, 443 } drop
    meta skuid $UID_FREE tcp dport { 53, 80, 443 } accept
    meta skuid $UID_FREE drop
  }
}
N
install -d /etc/nftables
nft list table inet marina_free > /etc/nftables/marina-free.nft
# Its own unit, so it doesn't fight firewalld over the whole ruleset.
cat > /etc/systemd/system/marina-free-nft.service <<'U'
[Unit]
Description=Outbound limits for Marina's free-time user
After=network-pre.target firewalld.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStartPre=-/usr/sbin/nft delete table inet marina_free
ExecStart=/usr/sbin/nft -f /etc/nftables/marina-free.nft
[Install]
WantedBy=multi-user.target
U
systemctl daemon-reload
systemctl enable marina-free-nft.service

# Hermes logs in to this VM as `marina`. With passwordless sudo it could
# read marina-free's home, so that goes (admin from now on: `qm guest exec
# 103` from lab2, or `sudo` with a password).
if [ "${KEEP_MARINA_SUDO:-0}" != 1 ] && [ -f /etc/sudoers.d/90-cloud-init-users ]; then
  cp -p /etc/sudoers.d/90-cloud-init-users /root/90-cloud-init-users.bak-before-life
  sed -i 's/^marina ALL=(ALL) NOPASSWD:ALL/# marina ALL=(ALL) NOPASSWD:ALL  (removed for Marina'"'"'s free time, docs\/LIFE.md)/' \
    /etc/sudoers.d/90-cloud-init-users
  visudo -c >/dev/null
fi
echo "marina-free is ready. Test from ct110: ssh -i <key> marina-free@marina-desk idle"
