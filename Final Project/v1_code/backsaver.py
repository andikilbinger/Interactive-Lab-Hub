#!/usr/bin/env python3
"""
Back Saver - posture nudge prototype (one Raspberry Pi 5)

Sensor   : LSM6DS3 motion sensor (Lab 4) worn between the shoulder blades on a long Qwiic cable
Display  : Mini PiTFT shows a side-view torso that tilts with you, the angle, and session stats
Sound    : soft chime when you've been slouching too long, a short "nice" tone when you sit back up
Buttons  : PiTFT A = re-calibrate (sit straight first), PiTFT B = pause / resume
Log      : logs/backsaver_<date>.csv, summary printed on Ctrl+C

Run:     python backsaver.py
No IMU:  python backsaver.py --sim      (w / s = tilt more / less, c = calibrate, space = pause)
"""

import argparse
import csv
import math
import select
import struct
import subprocess
import sys
import time
import wave
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- settings (tune in testing)
THRESH_DEG = 15.0       # tilt from your calibrated upright that counts as slouching
HYSTERESIS_DEG = 4.0    # must come back below THRESH - this to count as upright again
GRACE_S = 10.0          # slouch this long before the first nudge (demo value; ~30-60 s for real use)
RENUDGE_S = 20.0        # repeat the nudge this often while still slouching
MOVING_DEG = 50.0       # bigger tilt = reaching or standing up, not counted as slouching
CALIBRATE_S = 3.0       # countdown before taking the upright reference
SMOOTH = 0.15           # low-pass filter on the accelerometer (0..1, lower = smoother)
SAMPLE_S = 0.04         # 25 readings per second
LOG_EVERY_S = 1.0

GREEN, AMBER, RED, GRAY = (40, 190, 80), (255, 165, 0), (230, 30, 30), (110, 110, 110)


# ================================================================ posture logic (no hardware, testable)
class PostureMonitor:
    """States: calibrating -> good / drifting (over threshold, grace running) / slouch (nudged) / moving / paused."""

    def __init__(self, now):
        self.state = "calibrating"
        self.t_cal_start = now
        self.cal_samples = []
        self.ref = None
        self.t_over = None        # when the current slouch started
        self.t_last_nudge = None
        self.t_first_nudge = None
        self.angle = 0.0
        self.paused = False
        self.t_last = now
        self.time_in = {"good": 0.0, "drifting": 0.0, "slouch": 0.0}
        self.nudges = 0
        self.responses = []       # seconds from first nudge to sitting back up
        self.longest_slouch = 0.0

    # -- calibration
    def recalibrate(self, now):
        self.state, self.t_cal_start, self.cal_samples = "calibrating", now, []
        self.t_over = self.t_first_nudge = None

    def calibrate_countdown(self, now):
        return max(0, math.ceil(CALIBRATE_S - (now - self.t_cal_start)))

    def toggle_pause(self, now):
        self.paused = not self.paused
        if self.paused:
            self.t_over = self.t_first_nudge = None
        return "paused" if self.paused else "resumed"

    def tilt(self, g):
        dot = sum(a * b for a, b in zip(g, self.ref))
        n = math.sqrt(sum(a * a for a in g)) * math.sqrt(sum(b * b for b in self.ref))
        return math.degrees(math.acos(max(-1.0, min(1.0, dot / n)))) if n else 0.0

    def update(self, g, now):
        """g = smoothed gravity vector (x, y, z). Returns a list of event names."""
        events = []
        dt, self.t_last = now - self.t_last, now

        if self.state == "calibrating":
            if now - self.t_cal_start >= CALIBRATE_S - 1.0:   # average the last second of the countdown
                self.cal_samples.append(g)
            if now - self.t_cal_start >= CALIBRATE_S and self.cal_samples:
                k = len(self.cal_samples)
                self.ref = tuple(sum(s[i] for s in self.cal_samples) / k for i in range(3))
                self.state = "good"
                events.append("calibrated")
            return events

        self.angle = self.tilt(g)
        if self.paused:
            self.state = "paused"
            return events

        prev = self.state
        if self.angle >= MOVING_DEG:
            self.state = "moving"
            self.t_over = self.t_first_nudge = None
        elif self.angle >= THRESH_DEG or (prev in ("drifting", "slouch") and self.angle > THRESH_DEG - HYSTERESIS_DEG):
            if self.t_over is None:
                self.t_over = now
            over_for = now - self.t_over
            if over_for >= GRACE_S:
                if self.t_last_nudge is None or self.t_first_nudge is None or now - self.t_last_nudge >= RENUDGE_S:
                    self.nudges += 1
                    self.t_last_nudge = now
                    if self.t_first_nudge is None:
                        self.t_first_nudge = now
                    events.append("nudge")
                self.state = "slouch"
            else:
                self.state = "drifting"
        else:
            if prev in ("drifting", "slouch") and self.t_over is not None:
                length = now - self.t_over
                self.longest_slouch = max(self.longest_slouch, length)
                if self.t_first_nudge is not None:
                    self.responses.append(now - self.t_first_nudge)
                    events.append("recovered")
            self.state = "good"
            self.t_over = self.t_first_nudge = None

        if prev in self.time_in:
            self.time_in[prev] += dt
        return events

    def upright_pct(self):
        total = sum(self.time_in.values())
        return 100.0 * self.time_in["good"] / total if total else 100.0

    def over_for(self, now):
        return 0 if self.t_over is None else int(now - self.t_over)


# ================================================================ sounds
def make_sounds(folder):
    """Short soft tones; 0.15 s of silence first so Bluetooth speakers wake up in time."""
    folder.mkdir(parents=True, exist_ok=True)
    rate = 22050
    notes = {"nudge": [(659, 0.16), (523, 0.24)],      # gentle falling two-tone
             "recovered": [(523, 0.10), (784, 0.16)],  # rising "nice"
             "calibrated": [(880, 0.10)]}
    paths = {}
    for name, seq in notes.items():
        frames = bytearray(struct.pack("<h", 0) * int(rate * 0.15))
        for freq, dur in seq:
            n = int(rate * dur)
            for i in range(n):
                env = min(1.0, i / (0.01 * rate), (n - i) / (0.03 * rate))
                frames += struct.pack("<h", int(0.4 * env * math.sin(2 * math.pi * freq * i / rate) * 32767))
        p = folder / f"{name}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        paths[name] = p
    return paths


def play(paths, name, enabled=True):
    if enabled and name in paths:
        try:
            subprocess.Popen(["aplay", "-q", str(paths[name])],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            pass


# ================================================================ screen
class Renderer:
    W, H = 240, 135

    def __init__(self, Image, ImageDraw, ImageFont):
        self.Image, self.ImageDraw = Image, ImageDraw

        def font(size, bold=True):
            name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
            for d in ("/usr/share/fonts/truetype/dejavu/", ""):
                try:
                    return ImageFont.truetype(d + name, size)
                except OSError:
                    pass
            return ImageFont.load_default()

        self.big, self.mid, self.small = font(44), font(24), font(14, bold=False)

    def _text(self, d, xy, text, font, fill, anchor="la"):
        d.text(xy, text, font=font, fill=fill, anchor=anchor)

    def render(self, state, angle=0.0, over_for=0, upright=100.0, nudges=0, countdown=0):
        img = self.Image.new("RGB", (self.W, self.H), (0, 0, 0))
        d = self.ImageDraw.Draw(img)

        if state == "calibrating":
            self._text(d, (120, 34), "Sit up straight", self.mid, (230, 230, 230), "mm")
            self._text(d, (120, 82), str(countdown), self.big, GREEN, "mm")
            self._text(d, (120, 118), "measuring your upright", self.small, GRAY, "mm")
            return img

        color = {"good": GREEN, "drifting": AMBER, "slouch": RED}.get(state, GRAY)
        if state == "slouch":
            d.rectangle((0, 0, self.W, self.H), fill=(70, 0, 0))

        # side-view figure: hip pivot, torso leaning forward by the measured angle
        hx, hy, length = 52, 112, 70
        a = math.radians(min(angle, 80))
        sx, sy = hx + length * math.sin(a), hy - length * math.cos(a)
        d.line((hx - 26, hy, hx, hy), fill=GRAY, width=4)                       # thigh / seat
        d.line((hx - 26, hy, hx - 26, hy + 20), fill=GRAY, width=4)             # lower leg
        d.line((hx, hy - length - 18, hx, hy + 4), fill=(45, 45, 45), width=1)  # upright reference
        d.line((hx, hy, sx, sy), fill=color, width=7)                           # torso
        d.ellipse((sx + 2 * math.sin(a) - 11, sy - 22 * math.cos(a) - 11,
                   sx + 2 * math.sin(a) + 11, sy - 22 * math.cos(a) + 11), outline=color, width=4)

        label = {"good": "good", "drifting": f"drifting {over_for}s", "slouch": "SIT UP",
                 "moving": "moving", "paused": "paused"}.get(state, state)
        self._text(d, (112, 10), f"{angle:.0f}°", self.big, color)
        self._text(d, (114, 66), label, self.mid if state == "slouch" else self.small,
                   (255, 255, 255) if state == "slouch" else color)
        self._text(d, (114, 100), f"upright {upright:.0f}%", self.small, (190, 190, 190))
        self._text(d, (114, 118), f"nudges {nudges}", self.small, (190, 190, 190))
        return img


class Display:
    """Mini PiTFT, set up exactly like Lab 2 (CS D5, DC D25, backlight D22, rotation 90)."""

    def __init__(self):
        import board
        import digitalio
        import adafruit_rgb_display.st7789 as st7789
        from PIL import Image, ImageDraw, ImageFont

        self.disp = st7789.ST7789(board.SPI(), cs=digitalio.DigitalInOut(board.D5),
                                  dc=digitalio.DigitalInOut(board.D25), rst=None,
                                  baudrate=64000000, width=135, height=240, x_offset=53, y_offset=40)
        self.backlight = digitalio.DigitalInOut(board.D22)
        self.backlight.switch_to_output()
        self.backlight.value = True
        self.renderer = Renderer(Image, ImageDraw, ImageFont)
        self.button_a = digitalio.DigitalInOut(board.D23)
        self.button_b = digitalio.DigitalInOut(board.D24)
        self.button_a.switch_to_input(pull=digitalio.Pull.UP)
        self.button_b.switch_to_input(pull=digitalio.Pull.UP)
        self._last = None

    def draw(self, **kw):
        key = tuple(sorted(kw.items()))
        if key != self._last:
            self._last = key
            self.disp.image(self.renderer.render(**kw), 90)

    def a_pressed(self):
        return not self.button_a.value

    def b_pressed(self):
        return not self.button_b.value


# ================================================================ inputs
def open_imu():
    import board
    i2c = board.I2C()
    try:
        from adafruit_lsm6ds.lsm6ds3 import LSM6DS3 as IMU          # what Lab 4 used
    except ImportError:
        from adafruit_lsm6ds.lsm6ds3trc import LSM6DS3TRC as IMU
    for addr in (0x6A, 0x6B):
        try:
            return IMU(i2c, address=addr)
        except (ValueError, OSError, RuntimeError):
            pass
    raise RuntimeError("LSM6DS3 not found at 0x6A or 0x6B (check with i2cdetect -y 1)")


class SimIMU:
    """Keyboard-driven stand-in: tilts the gravity vector forward by self.angle degrees."""

    def __init__(self):
        self.angle = 0.0

    @property
    def acceleration(self):
        a = math.radians(self.angle)
        return (9.81 * math.sin(a), 0.0, 9.81 * math.cos(a))


class Keys:
    def __init__(self):
        import termios
        import tty
        self.termios, self.fd = termios, sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)

    def read(self):
        out = []
        while select.select([sys.stdin], [], [], 0)[0]:
            out.append(sys.stdin.read(1).lower())
        return out

    def restore(self):
        self.termios.tcsetattr(self.fd, self.termios.TCSADRAIN, self.old)


class Edge:
    def __init__(self):
        self.last, self.t = False, -1e9

    def update(self, pressed, now):
        hit = pressed and not self.last and now - self.t > 0.3
        if hit:
            self.t = now
        self.last = pressed
        return hit


# ================================================================ main
def main():
    ap = argparse.ArgumentParser(description="Back Saver posture prototype")
    ap.add_argument("--sim", action="store_true", help="no sensor: w/s tilt, c calibrate, space pause")
    ap.add_argument("--keys", action="store_true", help="keyboard shortcuts with the real sensor")
    ap.add_argument("--no-sound", action="store_true")
    ap.add_argument("--no-display", action="store_true")
    args = ap.parse_args()

    imu = SimIMU() if args.sim else None
    if not imu:
        try:
            imu = open_imu()
            print("motion sensor: OK")
        except Exception as e:
            sys.exit(f"motion sensor: NOT FOUND - {e}\nRun with --sim to test without it.")

    display = None
    if not args.no_display:
        try:
            display = Display()
            print("display: OK")
        except Exception as e:
            print("display: NOT AVAILABLE -", e)

    here = Path(__file__).resolve().parent
    (here / "logs").mkdir(exist_ok=True)
    log_path = here / "logs" / f"backsaver_{datetime.now():%Y%m%d_%H%M%S}.csv"
    f = open(log_path, "w", newline="")
    w = csv.writer(f)
    w.writerow(["time", "t_s", "type", "angle_deg", "state", "detail"])
    t0 = time.monotonic()

    def log(now, kind, mon, detail=""):
        w.writerow([datetime.now().isoformat(timespec="milliseconds"), f"{now - t0:.2f}", kind,
                    f"{mon.angle:.1f}", mon.state, detail])
        f.flush()
        if kind != "sample":
            print(f"[{now - t0:7.1f}s] {kind:<11} {mon.angle:5.1f}°  {detail}", flush=True)

    sounds = make_sounds(Path("/tmp/backsaver_sounds"))
    keys = Keys() if (args.sim or args.keys) else None
    a_edge, b_edge = Edge(), Edge()
    mon = PostureMonitor(time.monotonic())
    g, last_log, i2c_errors = None, 0.0, 0
    print("\nSit up straight - calibrating in 3 s. PiTFT A = re-calibrate, B = pause. Ctrl+C to stop.\n")

    try:
        while True:
            now = time.monotonic()
            try:
                raw = imu.acceleration
                g = raw if g is None else tuple(SMOOTH * r + (1 - SMOOTH) * p for r, p in zip(raw, g))
            except OSError:
                i2c_errors += 1
                if i2c_errors % 50 == 1:
                    print("I2C read error - check the Qwiic cable")

            if display and a_edge.update(display.a_pressed(), now):
                mon.recalibrate(now)
                log(now, "recalibrate", mon)
            if display and b_edge.update(display.b_pressed(), now):
                log(now, mon.toggle_pause(now), mon)
            if keys:
                for k in keys.read():
                    if k == "w" and args.sim:
                        imu.angle = min(80, imu.angle + 3)
                    elif k == "s" and args.sim:
                        imu.angle = max(0, imu.angle - 3)
                    elif k == "c":
                        mon.recalibrate(now)
                        log(now, "recalibrate", mon)
                    elif k == " ":
                        log(now, mon.toggle_pause(now), mon)

            if g is not None:
                for ev in mon.update(g, now):
                    detail = ""
                    if ev == "nudge":
                        detail = f"slouching {now - mon.t_over:.0f}s"
                    elif ev == "recovered":
                        detail = f"sat up {mon.responses[-1]:.1f}s after nudge"
                    log(now, ev, mon, detail)
                    play(sounds, ev, not args.no_sound)

            if now - last_log >= LOG_EVERY_S and mon.state != "calibrating":
                last_log = now
                log(now, "sample", mon)

            if display:
                try:
                    display.draw(state=mon.state, angle=round(mon.angle), over_for=mon.over_for(now),
                                 upright=round(mon.upright_pct()), nudges=mon.nudges,
                                 countdown=mon.calibrate_countdown(now))
                except Exception as e:
                    print("display error:", e)
            time.sleep(SAMPLE_S)
    except KeyboardInterrupt:
        pass
    finally:
        if keys:
            keys.restore()
        f.close()
        total = sum(mon.time_in.values())
        print("\n--- session summary ---")
        print(f"monitored {total / 60:.1f} min, upright {mon.upright_pct():.0f}% of the time")
        print(f"nudges {mon.nudges}, longest slouch {mon.longest_slouch:.0f} s")
        if mon.responses:
            print(f"sat back up on average {sum(mon.responses) / len(mon.responses):.1f} s after a nudge")
        print(f"log saved to {log_path}")


if __name__ == "__main__":
    main()
