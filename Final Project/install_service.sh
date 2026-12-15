#!/usr/bin/env bash
# Make Back Saver start at boot (untethered, on the power bank) instead of the IP screen.
#
#   bash install_service.sh            # install, enable at boot, start now
#   bash install_service.sh --remove   # undo: back to the IP screen and ./run.sh by hand
set -euo pipefail
cd "$(dirname "$0")"

if [ "${1:-}" = "--remove" ]; then
  sudo systemctl disable --now backsaver.service || true
  sudo rm -f /etc/systemd/system/backsaver.service
  sudo systemctl daemon-reload
  sudo systemctl enable --now piscreen.service
  echo "Back Saver service removed, IP screen is back."
  exit 0
fi

# keep pi's audio session (PipeWire) running at boot even without a login, so the service can talk
sudo loginctl enable-linger pi
sudo systemctl disable --now piscreen.service || true
sudo cp backsaver.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable backsaver.service
sudo systemctl restart backsaver.service
sleep 3
systemctl --no-pager status backsaver.service | head -5
echo
echo "Back Saver now starts at every boot (20 s wait, then 'Sit up straight' ... 'Start')."
echo "  live log:   journalctl -u backsaver -f"
echo "  stop/start: sudo systemctl stop backsaver / sudo systemctl start backsaver"
echo "  by hand:    stop the service first, then ./run.sh"
