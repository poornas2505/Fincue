#!/bin/bash
# Create a local certificate so other computers can open BeeWise with HTTPS.
# The private key stays on this machine. Only the CA certificate is copied out.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CERT_DIR="$ROOT/.beewise-runtime/certs"
LAN_IP="$(ip -4 -br addr show scope global 2>/dev/null | awk '{print $3}' | cut -d/ -f1 | head -1)"

if [ -z "$LAN_IP" ]; then
    echo "No network address found for the HTTPS certificate." >&2
    exit 1
fi

mkdir -p "$CERT_DIR"

if [ -f "$CERT_DIR/server.crt" ] && openssl x509 -in "$CERT_DIR/server.crt" -noout -ext subjectAltName 2>/dev/null | grep -q "IP Address:${LAN_IP}"; then
    cp "$CERT_DIR/ca.crt" "$HOME/beewise-lan-ca.crt"
    exit 0
fi

openssl req -x509 -newkey rsa:2048 -sha256 -days 3650 -nodes \
    -keyout "$CERT_DIR/ca.key" \
    -out "$CERT_DIR/ca.crt" \
    -subj "/CN=BeeWise Home" >/dev/null 2>&1

cat > "$CERT_DIR/san.cnf" << EOF
basicConstraints=CA:FALSE
subjectAltName=IP:${LAN_IP},IP:127.0.0.1,DNS:localhost
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
EOF

openssl req -newkey rsa:2048 -sha256 -nodes \
    -keyout "$CERT_DIR/server.key" \
    -out "$CERT_DIR/server.csr" \
    -subj "/CN=${LAN_IP}" >/dev/null 2>&1

openssl x509 -req \
    -in "$CERT_DIR/server.csr" \
    -CA "$CERT_DIR/ca.crt" \
    -CAkey "$CERT_DIR/ca.key" \
    -CAcreateserial \
    -out "$CERT_DIR/server.crt" \
    -days 825 -sha256 \
    -extfile "$CERT_DIR/san.cnf" >/dev/null 2>&1

chmod 600 "$CERT_DIR/ca.key" "$CERT_DIR/server.key"
cp "$CERT_DIR/ca.crt" "$HOME/beewise-lan-ca.crt"
echo "HTTPS certificate ready for ${LAN_IP}"
