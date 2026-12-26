#!/usr/bin/env bash
# Linux lab only. Ports are bound to loopback. Nothing is sent to a carrier.
set -euo pipefail
umask 077
export LIVEKIT_API_KEY="test$(openssl rand -hex 6)"
export LIVEKIT_API_SECRET="$(openssl rand -hex 32)"
export LIVEKIT_URL=ws://127.0.0.1:17880
export HF_HUB_OFFLINE=1 DO_NOT_TRACK=1 OTEL_SDK_DISABLED=true
name="werkdialog-lab-$$"
logdir="$(mktemp -d)"
cleanup() {
  result=$?
  if [ "$result" != 0 ]; then
    tail -n 50 "$logdir/worker.log" 2>/dev/null || true
    docker logs --tail 20 "$name-sip" 2>&1 || true
    docker logs --tail 20 "$name-rtc" 2>&1 || true
  fi
  if [ -n "${worker:-}" ]; then kill "$worker" 2>/dev/null || true; fi
  for role in sip rtc redis; do docker rm -f "$name-$role" >/dev/null 2>&1 || true; done
  rm -f "$logdir"/{worker.log,sip.yaml,live.yaml}
  rmdir "$logdir" || true
}
trap cleanup EXIT
cat > "$logdir/live.yaml" <<EOF
port: 17880
bind_addresses: ["127.0.0.1"]
rtc:
  tcp_port: 17881
  port_range_start: 17900
  port_range_end: 17950
  use_external_ip: false
  enable_loopback_candidate: true
redis:
  address: 127.0.0.1:16379
keys:
  $LIVEKIT_API_KEY: $LIVEKIT_API_SECRET
EOF
cat > "$logdir/sip.yaml" <<EOF
api_key: $LIVEKIT_API_KEY
api_secret: $LIVEKIT_API_SECRET
ws_url: $LIVEKIT_URL
sip_port: 15060
listen_ip: 127.0.0.1
rtp_port: 16000-16100
use_external_ip: false
nat_1_to_1_ip: 127.0.0.1
redis:
  address: 127.0.0.1:16379
EOF
docker run --network host --name "$name-redis" -d redis:8-alpine redis-server --bind 127.0.0.1 --port 16379 --save "" --appendonly no
docker run --network host --name "$name-rtc" -d --user 0:0 -v "$logdir/live.yaml:/local.yaml:ro" livekit/livekit-server:v1.14.1 --config /local.yaml
docker run --network host --name "$name-sip" -d --user 0:0 -v "$logdir/sip.yaml:/local.yaml:ro" livekit/sip@sha256:ef2433f46269281faba544e7d32a1ac48e0384781a0ae413ab12fd4b5504e423 --config /local.yaml
curl --retry 10 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:17880/ >/dev/null
python -m werkdialog.voice.trunk
python -m werkdialog.voice.worker >"$logdir/worker.log" 2>&1 &
worker=$!
for i in {1..100}; do
  if grep -q 'registered worker' "$logdir/worker.log"; then break; fi
  kill -0 "$worker"
  sleep .5
done
grep -q 'registered worker' "$logdir/worker.log"
python -m scripts.lab_call
