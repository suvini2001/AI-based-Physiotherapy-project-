#!/usr/bin/env bash
# scripts/netem_run.sh — N7 on a REAL lossy link, made by Linux tc netem.
#
# The emulator in experiments/e3_live_monitoring.py models a lost packet as a
# retransmission delay. Here the kernel really drops, delays and rate-limits
# packets, and TCP recovers by itself. Only the clinician's side is shaped,
# as in the emulated runs: the clinician's proxy listens on a fixed port and
# netem is applied to that port alone, so nothing else on the machine is
# affected. The shaping is always removed on exit.
#
# Needs: Linux (or WSL2 with a kernel that has sch_netem), sudo, iproute2 (tc).
#
#   bash scripts/netem_run.sh                    # the three links below, 5 runs of 60 s each
#   REPEATS=3 DURATION=30 bash scripts/netem_run.sh 3g-loss2
#
# Results: results_network/n7_netem.md / .csv / .json, per-frame logs in
# results_network/raw/n7_netem/.
set -euo pipefail

PORT="${PORT:-47123}"
REPEATS="${REPEATS:-5}"
DURATION="${DURATION:-60}"
DEV=lo
PY="${PYTHON:-python3}"
cd "$(dirname "$0")/.."

# name        one-way delay  jitter  downlink rate  loss (towards the clinician)
#             (ms)           (ms)    (kbit/s)       (%)
declare -A LINKS=(
  [4g-loss1]="35 10 8000 1"
  [3g-loss2]="150 40 750 2"
  [2g-loss5]="500 150 16 5"
)
CHOSEN=("$@")
[ ${#CHOSEN[@]} -eq 0 ] && CHOSEN=(4g-loss1 3g-loss2 2g-loss5)

command -v tc >/dev/null || { echo "tc not found: sudo apt install iproute2"; exit 1; }
OLD_MTU=$(cat /sys/class/net/$DEV/mtu)

cleanup() {
  sudo tc qdisc del dev $DEV root 2>/dev/null || true
  sudo ip link set dev $DEV mtu "$OLD_MTU" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

shape() {   # delay jitter kbps loss
  cleanup
  # Loopback normally carries 64 KB packets; a real link carries ~1500 bytes,
  # which matters for how much one lost packet costs.
  sudo ip link set dev $DEV mtu 1500
  # Three bands: 1:1 server -> clinician, 1:2 clinician -> server, 1:3 everything else (unshaped).
  sudo tc qdisc add dev $DEV root handle 1: prio bands 3 priomap 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2
  if ! sudo tc qdisc add dev $DEV parent 1:1 handle 10: netem delay "${1}ms" "${2}ms" distribution normal \
        rate "${3}kbit" loss "${4}%" limit 1000; then
    echo "This kernel has no netem (sch_netem). On WSL2 use a Linux VM or a live USB instead." >&2
    exit 1
  fi
  sudo tc qdisc add dev $DEV parent 1:2 handle 20: netem delay "${1}ms" "${2}ms" distribution normal limit 1000
  sudo tc filter add dev $DEV parent 1: protocol ip prio 1 u32 match ip sport "$PORT" 0xffff flowid 1:1
  sudo tc filter add dev $DEV parent 1: protocol ip prio 2 u32 match ip dport "$PORT" 0xffff flowid 1:2
}

for name in "${CHOSEN[@]}"; do
  [ -n "${LINKS[$name]:-}" ] || { echo "unknown link $name (choose: ${!LINKS[*]})"; exit 1; }
  read -r delay jitter kbps loss <<<"${LINKS[$name]}"
  echo "== netem-$name: ${delay} ms ± ${jitter} ms, ${kbps} kbit/s, ${loss}% loss, $REPEATS x ${DURATION} s"
  shape "$delay" "$jitter" "$kbps" "$loss"
  sudo tc -s qdisc show dev $DEV | sed -n '1,12p'
  "$PY" experiments/e3_live_monitoring.py --profiles none --proxy-port "$PORT" \
      --name "netem-$name" --netem-delay_ms "$delay" --netem-jitter_ms "$jitter" \
      --netem-kbps "$kbps" --netem-loss "$loss" \
      --repeats "$REPEATS" --duration "$DURATION" --prefix n7_netem \
      --title "N7 on links shaped by Linux tc netem (real packet loss)"
  echo "-- packets dropped by netem on this link:"
  sudo tc -s qdisc show dev $DEV parent 1:1 | grep -E "dropped|Sent" || true
done
echo "Done. Results: results_network/n7_netem.md"
