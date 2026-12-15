#!/usr/bin/env bash
# Start Back Saver on the Pi:   ./run.sh
# Extra flags go straight to the script, e.g.  ./run.sh --no-sound   or   ./run.sh --sim
cd "$(dirname "$0")" || exit 1

# The Lab 4 venv has the sensor + display libraries; fall back to the old ~/venv if it's gone.
for v in "$HOME/Interactive-Lab-Hub/Lab 4/.venv" "$HOME/venv"; do
  if [ -f "$v/bin/activate" ]; then source "$v/bin/activate"; break; fi
done

# piscreen.service draws the IP on the PiTFT at boot. Pause it so the two programs
# don't fight over the screen and buttons, and give the screen back when we quit.
# If the boot service (install_service.sh) is running instead, pause that: two copies would fight
# over the sensor. Only one of the two can be running (backsaver.service conflicts with piscreen).
restore=""
if systemctl is-active --quiet backsaver.service; then
  sudo systemctl stop backsaver.service
  restore="backsaver.service"
elif systemctl is-active --quiet piscreen.service; then
  sudo systemctl stop piscreen.service
  restore="piscreen.service"
fi
[ -n "$restore" ] && trap "sudo systemctl start $restore" EXIT

# The Pi's locale is plain en_US (latin-1); force UTF-8 so the ° sign prints right in the Mac terminal.
export PYTHONIOENCODING=utf-8

python backsaver.py "$@"
