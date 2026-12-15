#!/usr/bin/env python3
"""
Back Saver - posture nudge prototype (one Raspberry Pi 5)

Sensor   : LSM6DS3 motion sensor (Lab 4) worn between the shoulder blades on a long Qwiic cable
Display  : Mini PiTFT shows a side-view torso that tilts with you, the angle, and session stats
Voice    : "Sit up straight." when you've been slouching too long, "Good job" when you sit back up
v2 extras: Modulino Vibro (forearm buzz) + SSD1306 OLED (forearm display), both optional and auto-detected.
           With the buzzer: slouch 3 s -> buzz, 15 s -> voice, sit up -> double buzz.
           Without it: voice after 3 s, exactly like v1.
Buttons  : PiTFT A = re-calibrate (sit straight first), PiTFT B = pause / resume
Log      : logs/backsaver_<date>.csv, summary printed on Ctrl+C

Run:     python backsaver.py
No IMU:  python backsaver.py --sim      (w / s = tilt more / less, c = calibrate, space = pause)
On boot: python backsaver.py --untethered --start-delay 20   (spoken countdown, used by backsaver.service)
"""

import argparse
import csv
import math
import select
import signal
import struct
import subprocess
import sys
import threading
import time
import wave
import zlib
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- settings (tune in testing)
THRESH_DEG = 13.0       # tilt from your calibrated upright that counts as slouching (was 15, a bit more sensitive)
HYSTERESIS_DEG = 2.0    # must come back below THRESH - this to count as upright again (below 11)
GRACE_S = 3.0           # slouch this long before the first nudge (demo value; ~30-60 s for real use)
RENUDGE_S = 20.0        # repeat the spoken "Sit up straight" this often while still slouching
BUZZ_EVERY_S = 10.0     # v2: repeat the buzz this often while still slouching
VOICE_DELAY_S = 15.0    # v2: slouching this long -> voice. Only with a buzzer; without one the voice comes at GRACE_S (v1)
MOVING_DEG = 60.0       # bigger tilt = reaching or standing up, not counted as slouching
CALIBRATE_S = 3.0       # countdown before taking the upright reference
SMOOTH = 0.15           # low-pass filter on the accelerometer (0..1, lower = smoother)
SAMPLE_S = 0.04         # 25 readings per second
LOG_EVERY_S = 1.0

# v2 forearm hardware (Qwiic chain: PiTFT -> IMU -> Modulino Vibro -> OLED)
VIBRO_ADDR = 0x38       # Arduino Modulino Vibro (the libraries store 0x70 = 8-bit form of 0x38)
BUZZ_POWER = 100        # Vibro strength, full power (Arduino lib calls 25 gentle, 50 "MAXIMUM"; we drive it harder)
BUZZ_MS = 300
OLED_ADDR = 0x3C        # ELEGOO 0.96" SSD1306 128x64, yellow band = top 16 rows
OLED_FLIP = True        # OLED sits upside down on the wrist strap: turn the picture 180°
BUTTON_ADDR = 0x6F      # SparkFun Qwiic Button on the cable: press = re-calibrate
OLED_EVERY_S = 0.3      # redraw at most ~3x a second (a full frame is ~100 ms on the 100 kHz bus)

# spoken prompts (Piper voice from Lab 5; falls back to espeak-ng, then to the tones)
VOICE = {"calibrated": "Start.",
         "nudge": "Sit up straight.",
         "recovered": "You're sitting up straight. Good job."}
PIPER = Path.home() / "Interactive-Lab-Hub/Lab 5/.venv/bin/piper"
PIPER_MODEL = Path.home() / "Interactive-Lab-Hub/Lab 5/voices/en_US-lessac-medium.onnx"

GREEN, AMBER, RED, GRAY = (40, 190, 80), (255, 165, 0), (230, 30, 30), (110, 110, 110)


# ================================================================ posture logic (no hardware, testable)
class PostureMonitor:
    """States: calibrating -> good / drifting (over threshold, grace running) / slouch (nudged) / moving / paused."""

    def __init__(self, now, voice_delay=GRACE_S):
        self.voice_delay = voice_delay   # VOICE_DELAY_S with a buzzer, GRACE_S without (= v1)
        self.state = "calibrating"
        self.t_cal_start = now
        self.cal_samples = []
        self.ref = None
        self.t_over = None        # when the current slouch started
        self.t_last_nudge = None
        self.t_first_nudge = None
        self.t_last_voice = None
        self.voiced = False       # did the voice speak during the current slouch?
        self.last_voiced = False  # ... during the slouch that just ended
        self.angle = 0.0
        self.paused = False
        self.t_last = now
        self.time_in = {"good": 0.0, "drifting": 0.0, "slouch": 0.0}
        self.nudges = 0           # buzzes (v2) / first nudges
        self.voices = 0           # spoken "Sit up straight"
        self.responses = []       # seconds from first nudge to sitting back up
        self.longest_slouch = 0.0

    def _end_slouch(self):
        self.t_over = self.t_first_nudge = self.t_last_voice = None
        self.voiced = False

    # -- calibration
    def recalibrate(self, now):
        self.state, self.t_cal_start, self.cal_samples = "calibrating", now, []
        self._end_slouch()

    def calibrate_countdown(self, now):
        return max(0, math.ceil(CALIBRATE_S - (now - self.t_cal_start)))

    def toggle_pause(self, now):
        self.paused = not self.paused
        if self.paused:
            self._end_slouch()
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
            self._end_slouch()
        elif self.angle >= THRESH_DEG or (prev in ("drifting", "slouch") and self.angle > THRESH_DEG - HYSTERESIS_DEG):
            if self.t_over is None:
                self.t_over = now
            over_for = now - self.t_over
            if over_for >= GRACE_S:
                # step 1: silent buzz, repeated every BUZZ_EVERY_S
                if self.t_first_nudge is None or now - self.t_last_nudge >= BUZZ_EVERY_S:
                    self.nudges += 1
                    self.t_last_nudge = now
                    if self.t_first_nudge is None:
                        self.t_first_nudge = now
                    events.append("buzz")
                # step 2: still slouching -> voice, repeated every RENUDGE_S
                if over_for >= self.voice_delay and (self.t_last_voice is None or now - self.t_last_voice >= RENUDGE_S):
                    self.voices += 1
                    self.t_last_voice = now
                    self.voiced = True
                    events.append("voice")
                self.state = "slouch"
            else:
                self.state = "drifting"
        else:
            if prev in ("drifting", "slouch") and self.t_over is not None:
                length = now - self.t_over
                self.longest_slouch = max(self.longest_slouch, length)
                if self.t_first_nudge is not None:
                    self.responses.append(now - self.t_first_nudge)
                    self.last_voiced = self.voiced
                    events.append("recovered")
            self.state = "good"
            self._end_slouch()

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


def make_voice(folder, paths):
    """Swap the tones for spoken prompts. Cached by text, so only the first start is slow."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in VOICE.items():
        out = folder / f"voice_{name}_{zlib.crc32(text.encode()):08x}.wav"
        if not out.exists():
            try:
                if PIPER.exists() and PIPER_MODEL.exists():
                    subprocess.run([str(PIPER), "--model", str(PIPER_MODEL), "--output_file", str(out)],
                                   input=text, text=True, check=True, timeout=60,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.run(["espeak-ng", "-s", "150", "-w", str(out), text], check=True, timeout=30)
            except (OSError, subprocess.SubprocessError):
                out.unlink(missing_ok=True)
        if out.exists() and out.stat().st_size > 1000:
            paths[name] = out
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
        try:
            d.text(xy, text, font=font, fill=fill, anchor=anchor)
        except (ValueError, TypeError):
            # old Pillow or the built-in bitmap font: no anchors, so centre "mm" text by hand
            x, y = xy
            if anchor == "mm":
                l, t, r, b = d.textbbox((0, 0), text, font=font) if hasattr(d, "textbbox") else (0, 0, *d.textsize(text, font=font))
                x, y = x - (r - l) / 2, y - (b - t) / 2
            d.text((x, y), text, font=font, fill=fill)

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
        hx, hy, length = 44, 108, 64
        a = math.radians(min(angle, 60))
        sx, sy = hx + length * math.sin(a), hy - length * math.cos(a)
        cx, cy = hx + (length + 14) * math.sin(a), hy - (length + 14) * math.cos(a)
        d.line((hx, hy - length - 26, hx, hy), fill=(55, 55, 55), width=1)      # upright reference
        d.line((hx, hy, hx + 30, hy), fill=GRAY, width=5)                       # thigh
        d.line((hx + 30, hy, hx + 30, hy + 22), fill=GRAY, width=5)             # lower leg
        d.line((hx, hy, sx, sy), fill=color, width=7)                           # torso
        d.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), outline=color, width=4)  # head

        label = {"good": "good", "drifting": f"slouching {over_for}s", "slouch": "SIT UP",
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

    def off(self):
        """Blank the screen and turn the backlight off, so it doesn't freeze on the last frame."""
        try:
            self.disp.image(self.renderer.Image.new("RGB", (Renderer.W, Renderer.H)), 90)
            self.backlight.value = False
        except Exception:
            pass

    def a_pressed(self):
        return not self.button_a.value

    def b_pressed(self):
        return not self.button_b.value


# ================================================================ v2 forearm: buzzer + OLED (both optional)
class Vibro:
    """Arduino Modulino Vibro, ported from arduino-modulino-mpy (vibro.py).

    The board has its own little MCU. Every command is one raw 12-byte I2C write, no register byte:
    <frequency Hz u32 LE><duration ms u32 LE><power u32 LE>. 12 zero bytes = off.
    The board times the buzz itself, so buzz() returns right away.
    """

    def __init__(self, addr=VIBRO_ADDR):
        from smbus2 import SMBus, i2c_msg
        self.bus, self.i2c_msg, self.addr = SMBus(1), i2c_msg, addr
        self.lock = threading.Lock()
        self.off()   # raises OSError if nothing answers at this address

    def _send(self, data):
        with self.lock:
            self.bus.i2c_rdwr(self.i2c_msg.write(self.addr, data))

    def buzz(self, ms=BUZZ_MS, power=BUZZ_POWER, freq=1000):
        self._send(struct.pack("<III", freq, int(ms), int(power)))

    def off(self):
        self._send(bytes(12))

    def pattern(self, pulses, on_error=None):
        """pulses = [(ms, power), ...] with a short gap between. Runs in the background."""
        def run():
            try:
                for ms, power in pulses:
                    self.buzz(ms, power)
                    time.sleep((ms + 150) / 1000)
            except OSError as e:
                if on_error:
                    on_error(e)
        threading.Thread(target=run, daemon=True).start()

    def close(self):
        try:
            self.off()
            self.bus.close()
        except Exception:
            pass


class Oled:
    """ELEGOO 0.96" SSD1306 128x64. Yellow band (rows 0-15) = status word, blue part = big angle."""
    W, H, BAND = 128, 64, 16

    def __init__(self, addr=OLED_ADDR):
        import board
        import adafruit_ssd1306
        from PIL import Image, ImageDraw, ImageFont
        self.Image, self.ImageDraw = Image, ImageDraw
        self.dev = adafruit_ssd1306.SSD1306_I2C(self.W, self.H, board.I2C(), addr=addr)

        def font(size, bold=True):
            name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
            try:
                return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/" + name, size)
            except OSError:
                return ImageFont.load_default()
        self.f_band, self.f_big, self.f_small = font(13), font(34), font(11, bold=False)
        self._last, self._t = None, -1e9

    def render(self, state, angle=0, upright=100, countdown=0, over_for=0):
        img = self.Image.new("1", (self.W, self.H), 0)
        d = self.ImageDraw.Draw(img)
        # Layout as the wearer sees it. Flipped, the yellow glass band ends up at the bottom, so the
        # status word goes there, and the finished picture is turned 180°.
        band_y = self.H - self.BAND if OLED_FLIP else 0
        mid_y = 30 if OLED_FLIP else 40          # big number, in the blue part
        word = {"calibrating": "SIT UPRIGHT", "good": "OK", "drifting": f"SLOUCHING {over_for}s",
                "slouch": "SIT UP", "moving": "MOVING", "paused": "PAUSED"}.get(state, state.upper())
        if state == "slouch":   # solid yellow band, black text: hard to miss
            d.rectangle((0, band_y, self.W - 1, band_y + self.BAND - 1), fill=1)
        d.text((self.W // 2, band_y + self.BAND // 2), word, font=self.f_band,
               fill=0 if state == "slouch" else 1, anchor="mm")
        if state == "calibrating":
            d.text((self.W // 2, mid_y), str(countdown), font=self.f_big, fill=1, anchor="mm")
            if OLED_FLIP:
                d.text((self.W // 2, 0), "to calibrate", font=self.f_small, fill=1, anchor="mt")
            else:
                d.text((self.W // 2, 63), "to calibrate", font=self.f_small, fill=1, anchor="md")
        else:
            # side-view figure like the PiTFT: hip pivot, torso leaning forward by the measured angle
            top = 0 if OLED_FLIP else self.BAND          # top of the blue part, as the wearer sees it
            hx, hy, length = 12, top + 44, 25
            a = math.radians(min(angle, 60))
            sx, sy = hx + length * math.sin(a), hy - length * math.cos(a)
            cx, cy = hx + (length + 7) * math.sin(a), hy - (length + 7) * math.cos(a)
            for y in range(top + 4, hy, 4):                             # dotted upright reference
                d.point((hx, y), fill=1)
            d.line((hx, hy, hx + 16, hy), fill=1, width=3)              # thigh
            d.line((hx, hy, sx, sy), fill=1, width=4)                   # torso
            d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), outline=1, width=2)   # head
            d.text((50, mid_y), f"{angle}°", font=self.f_big, fill=1, anchor="lm")
            if OLED_FLIP:
                d.text((self.W - 2, 0), f"upright {upright}%", font=self.f_small, fill=1, anchor="rt")
            else:
                d.text((self.W - 2, 63), f"upright {upright}%", font=self.f_small, fill=1, anchor="rd")
        return img.rotate(180) if OLED_FLIP else img

    def draw(self, now, **kw):
        """Redraw only when something changed; a state change goes out at once, number changes max 2x/s."""
        key = tuple(sorted(kw.items()))
        if key == self._last:
            return
        state_changed = self._last is None or dict(self._last).get("state") != kw.get("state")
        if not state_changed and now - self._t < OLED_EVERY_S:
            return
        self._last, self._t = key, now
        self.dev.image(self.render(**kw))
        self.dev.show()

    def off(self):
        try:
            self.dev.fill(0)
            self.dev.show()
            self.dev.poweroff()
        except Exception:
            pass


# ================================================================ inputs
def open_imu():
    import board
    import importlib
    i2c = board.I2C()
    # Kit board is an LSM6DS3TR-C. Each library class checks the chip ID, so try them all
    # (LSM6DS3 is what Lab 4 used; LSM6DS33 covers older boards sold under the same number).
    classes = []
    for mod, cls in (("lsm6ds3", "LSM6DS3"), ("lsm6ds3trc", "LSM6DS3TRC"), ("lsm6ds33", "LSM6DS33")):
        try:
            classes.append(getattr(importlib.import_module("adafruit_lsm6ds." + mod), cls))
        except (ImportError, AttributeError):
            pass
    if not classes:
        raise RuntimeError("adafruit-circuitpython-lsm6ds is not installed in this Python")
    for addr in (0x6A, 0x6B):
        for IMU in classes:
            try:
                return IMU(i2c, address=addr)
            except (ValueError, OSError, RuntimeError):
                pass
    raise RuntimeError("LSM6DS3 not found at 0x6A or 0x6B (check with i2cdetect -y 1)")


class QwiicButton:
    """SparkFun Qwiic Button. Register 0x03 is the status byte; bit 1 = 'has been clicked',
    latched by the button until we clear it, so a quick tap between two polls isn't missed."""
    ID, STATUS = 0x00, 0x03

    def __init__(self, addr=BUTTON_ADDR):
        from smbus2 import SMBus
        self.bus, self.addr = SMBus(1), addr
        if self.bus.read_byte_data(addr, self.ID) != 0x5D:
            raise OSError("something else answers at this address")
        self.bus.write_byte_data(addr, self.STATUS, 0)    # forget clicks from before we started

    def clicked(self):
        if self.bus.read_byte_data(self.addr, self.STATUS) & 0x02:
            self.bus.write_byte_data(self.addr, self.STATUS, 0)
            return True
        return False

    def close(self):
        try:
            self.bus.close()
        except Exception:
            pass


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
    ap.add_argument("--no-display", action="store_true", help="no PiTFT")
    ap.add_argument("--no-haptics", action="store_true", help="ignore the Modulino Vibro (= v1 behaviour)")
    ap.add_argument("--no-oled", action="store_true", help="ignore the forearm OLED")
    ap.add_argument("--no-button", action="store_true", help="ignore the Qwiic Button (re-calibrate)")
    ap.add_argument("--untethered", action="store_true",
                    help="no screen in reach (boot service): spoken 'Sit up straight' before each calibration")
    ap.add_argument("--start-delay", type=float, default=0.0, help="seconds to wait before calibrating (time to put it on)")
    args = ap.parse_args()

    # a dropped SSH session (SIGHUP) or `kill` (SIGTERM) should still save the log and print the summary
    def _stop(signum, frame):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _stop)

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

    # v2 forearm parts: use them if they answer, otherwise carry on without
    vibro = oled = None
    if not (args.no_haptics or args.sim):
        try:
            vibro = Vibro()
            print(f"buzzer (Modulino Vibro 0x{VIBRO_ADDR:02X}): OK")
        except Exception as e:
            print(f"buzzer: NOT FOUND - {e} -> voice after {GRACE_S:.0f} s like v1")
    if not (args.no_oled or args.sim):
        try:
            oled = Oled()
            print(f"forearm OLED (0x{OLED_ADDR:02X}): OK")
        except Exception as e:
            print("forearm OLED: NOT FOUND -", e)
    button = None
    if not (args.no_button or args.sim):
        try:
            button = QwiicButton()
            print(f"re-calibrate button (0x{BUTTON_ADDR:02X}): OK")
        except Exception as e:
            print("re-calibrate button: NOT FOUND -", e)

    here = Path(__file__).resolve().parent
    (here / "logs").mkdir(exist_ok=True)
    log_path = here / "logs" / f"backsaver_{datetime.now():%Y%m%d_%H%M%S}.csv"
    f = open(log_path, "w", newline="")
    w = csv.writer(f)
    w.writerow(["time", "t_s", "type", "angle_deg", "state", "detail"])
    t0 = time.monotonic()

    def log(now, kind, mon, detail=""):
        w.writerow([datetime.now().isoformat(timespec="milliseconds"), f"{now - t0:.2f}", kind,
                    f"{mon.angle:.1f}" if mon else "", mon.state if mon else "", detail])
        f.flush()
        if kind != "sample":
            angle = f"{mon.angle:5.1f}°" if mon else "      "
            print(f"[{now - t0:7.1f}s] {kind:<11} {angle}  {detail}", flush=True)

    sounds = make_sounds(Path("/tmp/backsaver_sounds"))
    if not args.no_sound:
        print("preparing voice prompts...", flush=True)
        make_voice(Path.home() / ".cache" / "backsaver", sounds)
    for name, dev in (("buzzer", vibro), ("oled", oled), ("button", button), ("pitft", display)):
        log(time.monotonic(), "device", None, f"{name} {'ok' if dev else 'off'}")

    def say(name, wait=False):
        if args.no_sound or name not in sounds:
            return
        if wait:
            subprocess.run(["aplay", "-q", str(sounds[name])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            play(sounds, name)

    mon = None

    def drop_vibro(e):
        """Buzzer stopped answering: log it, switch it off and fall back to the v1 voice timing."""
        nonlocal vibro
        if vibro:
            log(time.monotonic(), "device", mon, f"buzzer error, now off: {e}")
            vibro.close()
            vibro = None
            if mon:
                mon.voice_delay = GRACE_S

    def buzz(ms=BUZZ_MS, power=BUZZ_POWER):
        if vibro:
            try:
                vibro.buzz(ms, power)
            except OSError as e:
                drop_vibro(e)

    def calibrate(now):
        """Untethered, the first countdown after boot is spoken: 'Sit up straight.' ... 'Start.'
        (later re-calibrations show it on the wrist OLED instead)."""
        if args.untethered and mon is None:
            say("nudge", wait=True)
            now = time.monotonic()
        if mon is None:
            return PostureMonitor(now, VOICE_DELAY_S if vibro else GRACE_S)
        mon.recalibrate(now)
        log(now, "recalibrate", mon)
        return mon

    if args.start_delay > 0:
        print(f"waiting {args.start_delay:.0f} s before calibrating...", flush=True)
        time.sleep(args.start_delay)

    keys = Keys() if (args.sim or args.keys) else None
    a_edge, b_edge = Edge(), Edge()
    print("\nSit up straight - calibrating in 3 s. Qwiic button or PiTFT A = re-calibrate, B = pause. Ctrl+C to stop.\n")
    mon = calibrate(time.monotonic())
    g, last_log, i2c_errors = None, 0.0, 0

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
                calibrate(now)
            if button:
                try:
                    if button.clicked():        # new wearer: fresh baseline AND fresh stats
                        log(now, "button", mon, f"new wearer; previous: {sum(mon.time_in.values()) / 60:.1f} min, "
                            f"{mon.upright_pct():.0f}% upright, {mon.nudges} buzzes, {mon.voices} voice")
                        buzz()                  # "got it"; the last second of the 3 s countdown is measured
                        mon = PostureMonitor(now, mon.voice_delay)
                except OSError as e:
                    log(now, "device", mon, f"button error, now off: {e}")
                    button.close()
                    button = None
            if display and b_edge.update(display.b_pressed(), now):
                log(now, mon.toggle_pause(now), mon)
            if keys:
                for k in keys.read():
                    if k == "w" and args.sim:
                        imu.angle = min(80, imu.angle + 3)
                    elif k == "s" and args.sim:
                        imu.angle = max(0, imu.angle - 3)
                    elif k == "c":
                        calibrate(now)
                    elif k == " ":
                        log(now, mon.toggle_pause(now), mon)

            if g is not None:
                for ev in mon.update(g, now):
                    if ev == "calibrated":
                        log(now, ev, mon)
                        say("calibrated")
                        buzz(120, 25)                      # small tick on the arm: "I'm watching"
                    elif ev == "buzz":
                        if vibro:                          # no buzzer -> nothing here, the voice event does it (v1)
                            buzz()
                            log(now, "buzz", mon, f"slouching {now - mon.t_over:.0f}s")
                    elif ev == "voice":
                        log(now, "voice", mon, f"slouching {now - mon.t_over:.0f}s")
                        say("nudge")
                    elif ev == "recovered":
                        parts = [f"sat up {mon.responses[-1]:.1f}s after first nudge"]
                        if vibro:
                            vibro.pattern([(120, BUZZ_POWER), (120, BUZZ_POWER)], on_error=drop_vibro)
                            parts.append("double-buzz")
                        if mon.last_voiced:                # "Good job" only if the voice had spoken
                            say("recovered")
                            parts.append("good job")
                        log(now, "recovered", mon, ", ".join(parts))

            if now - last_log >= LOG_EVERY_S and mon.state != "calibrating":
                last_log = now
                log(now, "sample", mon)

            view = dict(state=mon.state, angle=round(mon.angle), over_for=mon.over_for(now),
                        upright=round(mon.upright_pct()), countdown=mon.calibrate_countdown(now))
            if display:
                try:
                    display.draw(nudges=mon.nudges, **view)
                except Exception as e:
                    print("display error:", e)
            if oled:
                try:
                    oled.draw(now, **view)
                except Exception as e:
                    log(now, "device", mon, f"oled error, now off: {e}")
                    oled = None
            time.sleep(SAMPLE_S)
    except KeyboardInterrupt:
        pass
    finally:
        if keys:
            keys.restore()
        if display:
            display.off()
        if oled:
            oled.off()
        if vibro:
            vibro.close()
        if button:
            button.close()
        f.close()
        total = sum(mon.time_in.values()) if mon else 0
        print("\n--- session summary ---")
        if mon:
            print(f"monitored {total / 60:.1f} min, upright {mon.upright_pct():.0f}% of the time")
            if mon.voice_delay > GRACE_S:   # ran with the buzzer
                print(f"buzzes {mon.nudges}, voice prompts {mon.voices}, longest slouch {mon.longest_slouch:.0f} s")
            else:
                print(f"nudges {mon.voices}, longest slouch {mon.longest_slouch:.0f} s")
            if mon.responses:
                print(f"sat back up on average {sum(mon.responses) / len(mon.responses):.1f} s after a nudge")
        print(f"log saved to {log_path}", flush=True)


if __name__ == "__main__":
    main()
