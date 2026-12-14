#!/bin/bash
set -e

SB_DIR=/opt/singbox
SB_VER=1.14.9
ARCH=amd64
mkdir -p $SB_DIR
cd $SB_DIR

if [ ! -x $SB_DIR/sing-box ]; then
  echo ">> downloading sing-box ${SB_VER}"
  curl -sL -o sb.tar.gz "https://github.com/SagerNet/sing-box/releases/download/v${SB_VER}/sing-box-${SB_VER}-linux-${ARCH}.tar.gz"
  tar xzf sb.tar.gz
  cp "sing-box-${SB_VER}-linux-${ARCH}/sing-box" $SB_DIR/sing-box
  chmod +x $SB_DIR/sing-box
fi

$SB_DIR/sing-box version | head -2

UUID=$($SB_DIR/sing-box generate uuid)
KP=$($SB_DIR/sing-box generate reality-keypair)
PRIV=$(echo "$KP" | awk '/PrivateKey/ {print $2}')
PUB=$(echo "$KP" | awk '/PublicKey/ {print $2}')
SHORTID=6bf1a2c3d4e5f607
SNI=www.microsoft.com

cat > $SB_DIR/config.json <<EOF
{
  "log": { "level": "warn", "timestamp": true },
  "inbounds": [
    {
      "type": "vless",
      "tag": "vless-in",
      "listen": "::",
      "listen_port": 443,
      "users": [
        { "uuid": "$UUID", "flow": "xtls-rprx-vision" }
      ],
      "tls": {
        "enabled": true,
        "server_name": "$SNI",
        "reality": {
          "enabled": true,
          "handshake": { "server": "$SNI", "server_port": 443 },
          "private_key": "$PRIV",
          "short_id": [ "$SHORTID" ]
        }
      }
    }
  ],
  "outbounds": [
    { "type": "direct", "tag": "direct" }
  ]
}
EOF

$SB_DIR/sing-box check -c $SB_DIR/config.json && echo "CONFIG_OK"

cat > /etc/systemd/system/singbox.service <<EOF
[Unit]
Description=sing-box proxy
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=$SB_DIR/sing-box run -c $SB_DIR/config.json
Restart=always
RestartSec=3
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now singbox >/dev/null 2>&1
sleep 2
echo ">> service: $(systemctl is-active singbox)"
ss -tlnp | grep ':443' || echo ">> 443 not listening"

printf '%s\n' "UUID=$UUID" "PUBKEY=$PUB" "SHORTID=$SHORTID" "SNI=$SNI" > $SB_DIR/params.txt
cat $SB_DIR/params.txt
