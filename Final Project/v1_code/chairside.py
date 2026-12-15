#!/usr/bin/env python3
"""
Chairside Signal - functional prototype (one Raspberry Pi 5)

Patient handheld : Qwiic Button (red LED, default address 0x6F)
                   1 squeeze = PAUSE, squeeze and hold = PAIN, 2 quick squeezes = OK
                   LED pulses slowly as a breathing pacer between signals
Dentist side     : Mini PiTFT turns amber / red / green with a chime
                   Pedal = second Qwiic Button (green LED, 0x6E) or PiTFT button A
                   PiTFT button B toggles the breathing pacer
Back to patient  : handheld LED blinks fast + "got it" tone when the dentist confirms
Log              : every event goes to logs/session_<date>.csv (and to MQTT if --mqtt)

Run:   python chairside.py
Keys:  python chairside.py --keys   (p = pause, h = pain, o = ok, a = ack, b = pacer)
       Works with or without the buttons attached, so it doubles as a Wizard-of-Oz fallback.
"""

import argparse
import csv
import json
import math
import os
import select
import struct
import subprocess
import sys
import time
import wave
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- timing (tune in testing)
HOLD_S = 0.8            # press longer than this = PAIN (fires while still held)
DOUBLE_GAP_S = 0.35     # max gap between two squeezes to count as OK
DEBOUNCE_S = 0.03
ESCALATE_S = 5.0        # no confirmation after this -> screen flashes, chime repeats
REPEAT_CHIME_S = 3.0
BLINK_S = 0.4
SEEN_SHOW_S = 1.5
OK_SHOW_S = 2.0
POLL_S = 0.01

# Handheld LED (Qwiic Button pulses on its own once configured)
LED_MAX = 200
PACER_CYCLE_MS = 8000   # one slow rise and fall, roughly 4 s in / 4 s out
PACER_OFF_MS = 1000     # short rest between breaths
CONFIRM_CYCLE_MS = 250  # fast blink = "the dentist saw it"
CONFIRM_OFF_MS = 60

PAUSE, PAIN, OK = "PAUSE", "PAIN", "OK"
COLORS = {PAUSE: (255, 165, 0), PAIN: (230, 30, 30), OK: (40, 190, 80)}
SUBTITLE = {PAUSE: "patient needs a break", PAIN: "patient feels pain", OK: "patient is OK"}


# ================================================================ squeeze classifier
class SqueezeClassifier:
    """Turns a stream of (pressed, time) samples into PAUSE / PAIN / OK events."""

    def __init__(self, hold_s=HOLD_S, gap_s=DOUBLE_GAP_S, debounce_s=DEBOUNCE_S):
        self.hold_s, self.gap_s, self.debounce_s = hold_s, gap_s, debounce_s
        self.pressed = False
        self.t_change = -1e9
        self.t_down = None
        self.hold_fired = False
        self.second_press = False
        self.pending_tap_t = None  # release time of a first short squeeze

    def update(self, raw_pressed, now):
        events = []
        if raw_pressed != self.pressed and now - self.t_change >= self.debounce_s:
            self.pressed, self.t_change = raw_pressed, now
            if raw_pressed:
                self.t_down, self.hold_fired = now, False
                self.second_press = (self.pending_tap_t is not None
                                     and now - self.pending_tap_t <= self.gap_s)
                self.pending_tap_t = None
            elif not self.hold_fired:
                if self.second_press:
                    events.append(OK)
                    self.second_press = False
                else:
                    self.pending_tap_t = now
        if self.pressed and not self.hold_fired and now - self.t_down >= self.hold_s:
            self.hold_fired, self.second_press = True, False
            events.append(PAIN)
        if not self.pressed and self.pending_tap_t is not None and now - self.pending_tap_t > self.gap_s:
            self.pending_tap_t = None
            events.append(PAUSE)
        return events


class EdgeButton:
    """Rising-edge detector with debounce, for the pedal and PiTFT buttons."""

    def __init__(self, min_interval_s=0.25):
        self.last, self.t_last_edge, self.min_interval_s = False, -1e9, min_interval_s

    def update(self, pressed, now):
        edge = pressed and not self.last and now - self.t_last_edge >= self.min_interval_s
        if edge:
            self.t_last_edge = now
        self.last = pressed
        return edge


# ================================================================ session state machine
class Session:
    """idle -> waiting (signal shown) -> seen (confirmed) -> idle.  OK is a short flash."""

    def __init__(self, out, log, now):
        self.out, self.log = out, log
        self.state, self.signal = "idle", None
        self.t_signal = self.t_last_chime = self.until = None
        self.escalated = False
        self.pacer = True
        self.out.idle(self.pacer)

    def on_patient(self, sig, now):
        if sig == OK:
            if self.state == "waiting":
                self.log.event(now, "resolved_by_patient", self.signal, now - self.t_signal)
            self.log.event(now, "signal", OK)
            self.state, self.signal, self.until = "ok", OK, now + OK_SHOW_S
            self.out.show(OK, kind="ok")
            self.out.sound("ok")
            self.out.handheld("confirm")
            return

        if self.state == "waiting":
            if sig == PAIN and self.signal == PAUSE:
                self.log.event(now, "upgraded", PAIN, now - self.t_signal)
                self.signal = PAIN
            else:
                self.log.event(now, "repeat", sig, now - self.t_signal)
            self.t_last_chime = now
            self.out.sound(self.signal)
            return

        self.state, self.signal = "waiting", sig
        self.t_signal = self.t_last_chime = now
        self.escalated = False
        self.log.event(now, "signal", sig)
        self.out.show(sig, kind="signal", blink_on=True, elapsed=0)
        self.out.sound(sig)
        self.out.handheld("sent")

    def on_ack(self, now):
        if self.state != "waiting":
            return
        self.log.event(now, "ack", self.signal, now - self.t_signal)
        self.state, self.until = "seen", now + SEEN_SHOW_S
        self.out.show(self.signal, kind="seen")
        self.out.sound("confirm")
        self.out.handheld("confirm")

    def toggle_pacer(self, now):
        self.pacer = not self.pacer
        self.log.event(now, "pacer_on" if self.pacer else "pacer_off")
        if self.state == "idle":
            self.out.idle(self.pacer)

    def tick(self, now):
        if self.state == "waiting":
            elapsed = now - self.t_signal
            if elapsed >= ESCALATE_S and not self.escalated:
                self.escalated = True
                self.log.event(now, "escalate", self.signal, elapsed)
            blink_on = True if not self.escalated else int(now / BLINK_S) % 2 == 0
            self.out.show(self.signal, kind="signal", blink_on=blink_on, elapsed=int(elapsed))
            if self.escalated and now - self.t_last_chime >= REPEAT_CHIME_S:
                self.t_last_chime = now
                self.out.sound(self.signal)
        elif self.state in ("seen", "ok") and now >= self.until:
            self.state, self.signal = "idle", None
            self.out.idle(self.pacer)


# ================================================================ log (CSV + terminal + MQTT)
class Log:
    def __init__(self, folder, mqtt=None):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"session_{datetime.now():%Y%m%d_%H%M%S}.csv"
        self.f = open(self.path, "w", newline="")
        self.w = csv.writer(self.f)
        self.w.writerow(["time", "t_s", "event", "signal", "seconds_since_signal"])
        self.t0 = time.monotonic()
        self.mqtt = mqtt
        self.acks = []
        self.counts = {PAUSE: 0, PAIN: 0, OK: 0}

    def event(self, now, name, signal="", seconds=None):
        t_rel = now - self.t0
        secs = "" if seconds is None else f"{seconds:.2f}"
        self.w.writerow([datetime.now().isoformat(timespec="milliseconds"), f"{t_rel:.2f}", name, signal, secs])
        self.f.flush()
        extra = f"  ({secs} s after signal)" if secs else ""
        print(f"[{t_rel:7.2f}s] {name:<20} {signal}{extra}", flush=True)
        if name == "signal":
            self.counts[signal] += 1
        if name == "ack":
            self.acks.append(seconds)
        if self.mqtt:
            self.mqtt.publish({"t": round(t_rel, 2), "event": name, "signal": signal,
                               "seconds_since_signal": None if seconds is None else round(seconds, 2)})

    def summary(self):
        print("\n--- session summary ---")
        print("signals:", ", ".join(f"{k} {v}" for k, v in self.counts.items()))
        if self.acks:
            print(f"confirmed: {len(self.acks)}, mean time to confirm {sum(self.acks) / len(self.acks):.2f} s, "
                  f"slowest {max(self.acks):.2f} s")
        print(f"log saved to {self.path}")
        self.f.close()


class Mqtt:
    def __init__(self, hostport, chair):
        import paho.mqtt.client as mqtt  # pip install paho-mqtt
        host, _, port = hostport.partition(":")
        try:
            self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)  # paho 2.x
        except AttributeError:
            self.c = mqtt.Client()  # paho 1.x
        self.c.connect(host, int(port or 1883))
        self.c.loop_start()
        self.topic = f"chairside/{chair}/events"
        print(f"MQTT: publishing to {self.topic} on {host}")

    def publish(self, payload):
        self.c.publish(self.topic, json.dumps(payload))


# ================================================================ outputs: display, handheld LED, sound
def make_sounds(folder):
    """Writes short chime WAVs. 0.15 s of silence first so Bluetooth speakers wake up in time."""
    folder.mkdir(parents=True, exist_ok=True)
    rate = 22050
    notes = {
        PAUSE: [(784, 0.18), (659, 0.22)],                                  # soft falling two-tone
        PAIN: [(1047, 0.09), (0, 0.06), (1047, 0.09), (0, 0.06), (1047, 0.12)],  # three quick beeps
        "confirm": [(523, 0.12), (784, 0.18)],                              # rising "got it"
        "ok": [(880, 0.12)],
    }
    paths = {}
    for name, seq in notes.items():
        frames = bytearray(struct.pack("<h", 0) * int(rate * 0.15))
        for freq, dur in seq:
            n = int(rate * dur)
            for i in range(n):
                env = min(1.0, i / (0.01 * rate), (n - i) / (0.03 * rate))
                v = 0.0 if freq == 0 else 0.45 * env * math.sin(2 * math.pi * freq * i / rate)
                frames += struct.pack("<h", int(v * 32767))
        p = folder / f"{name.lower()}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        paths[name] = p
    return paths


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
        bl = digitalio.DigitalInOut(board.D22)
        bl.switch_to_output()
        bl.value = True
        self.backlight = bl
        self.renderer = Renderer(Image, ImageDraw, ImageFont)
        self.button_a = digitalio.DigitalInOut(board.D23)
        self.button_b = digitalio.DigitalInOut(board.D24)
        self.button_a.switch_to_input(pull=digitalio.Pull.UP)
        self.button_b.switch_to_input(pull=digitalio.Pull.UP)

    def draw(self, **kw):
        self.disp.image(self.renderer.render(**kw), 90)

    def a_pressed(self):
        return not self.button_a.value

    def b_pressed(self):
        return not self.button_b.value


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

        self.big, self.mid, self.small = font(54), font(30), font(15, bold=False)

    def _center(self, d, text, font, y, fill):
        x0, y0, x1, y1 = d.textbbox((0, 0), text, font=font)
        d.text(((self.W - (x1 - x0)) / 2 - x0, y - (y1 - y0) / 2 - y0), text, font=font, fill=fill)

    def render(self, kind, sig=None, blink_on=True, elapsed=0, pacer=True):
        img = self.Image.new("RGB", (self.W, self.H), (0, 0, 0))
        d = self.ImageDraw.Draw(img)
        if kind == "idle":
            self._center(d, "Chairside Signal", self.small, 50, (150, 150, 150))
            self._center(d, "ready" + ("  ·  pacer on" if pacer else "  ·  pacer off"),
                         self.small, 78, (90, 90, 90))
        elif kind == "signal":
            color = COLORS[sig]
            bg, fg = (color, (0, 0, 0)) if blink_on else ((0, 0, 0), color)
            d.rectangle((0, 0, self.W, self.H), fill=bg)
            self._center(d, sig, self.big, 52, fg)
            self._center(d, f"{SUBTITLE[sig]}  ·  {elapsed} s", self.small, 105, fg)
        elif kind == "seen":
            color = COLORS[sig]
            d.rectangle((0, 0, self.W, 10), fill=color)
            self._center(d, "SEEN ✓", self.mid, 58, color)
            self._center(d, "patient notified", self.small, 100, (170, 170, 170))
        elif kind == "ok":
            d.rectangle((0, 0, self.W, self.H), fill=COLORS[OK])
            self._center(d, "OK", self.big, 52, (0, 0, 0))
            self._center(d, SUBTITLE[OK], self.small, 105, (0, 0, 0))
        return img


class Outputs:
    def __init__(self, display, handheld, sounds, sound_on=True):
        self.display, self.handheld_btn, self.sounds, self.sound_on = display, handheld, sounds, sound_on
        self._last_frame = self._last_led = None
        self._warned_audio = False

    def idle(self, pacer):
        self._frame(kind="idle", pacer=pacer)
        self.handheld("pacer" if pacer else "off")

    def show(self, sig, kind, blink_on=True, elapsed=0):
        self._frame(kind=kind, sig=sig, blink_on=blink_on, elapsed=elapsed)

    def _frame(self, **kw):
        key = tuple(sorted(kw.items()))
        if key == self._last_frame or not self.display:
            return
        self._last_frame = key
        try:
            self.display.draw(**kw)
        except Exception as e:  # keep running even if the screen hiccups
            print("display error:", e)

    def handheld(self, pattern):
        if pattern == self._last_led or not self.handheld_btn:
            return
        self._last_led = pattern
        b = self.handheld_btn
        try:
            if pattern == "pacer":
                b.LED_config(LED_MAX, PACER_CYCLE_MS, PACER_OFF_MS, 1)
            elif pattern == "sent":
                b.LED_on(LED_MAX)
            elif pattern == "confirm":
                b.LED_config(LED_MAX, CONFIRM_CYCLE_MS, CONFIRM_OFF_MS, 20)
            else:
                b.LED_off()
        except OSError as e:
            print("handheld LED error:", e)

    def sound(self, name):
        if not self.sound_on or name not in self.sounds:
            return
        try:
            subprocess.Popen(["aplay", "-q", str(self.sounds[name])],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            if not self._warned_audio:
                print("aplay not found - running without sound")
                self._warned_audio = True


# ================================================================ keyboard (Wizard-of-Oz fallback)
class Keys:
    def __init__(self):
        import termios
        import tty
        self.termios = termios
        self.fd = sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)

    def read(self):
        out = []
        while select.select([sys.stdin], [], [], 0)[0]:
            out.append(sys.stdin.read(1).lower())
        return out

    def restore(self):
        self.termios.tcsetattr(self.fd, self.termios.TCSADRAIN, self.old)


# ================================================================ main
def open_button(address):
    import qwiic_button
    b = qwiic_button.QwiicButton(address)
    return b if b.begin() else None


def main():
    ap = argparse.ArgumentParser(description="Chairside Signal prototype")
    ap.add_argument("--handheld-addr", type=lambda s: int(s, 0), default=0x6F)
    ap.add_argument("--pedal-addr", type=lambda s: int(s, 0), default=0x6E)
    ap.add_argument("--keys", action="store_true", help="keyboard control (p/h/o/a/b)")
    ap.add_argument("--no-sound", action="store_true")
    ap.add_argument("--no-display", action="store_true")
    ap.add_argument("--mqtt", metavar="HOST[:PORT]", help="also publish events to an MQTT broker")
    ap.add_argument("--chair", default="chair1")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    handheld = pedal = display = None
    try:
        handheld = open_button(args.handheld_addr)
        pedal = open_button(args.pedal_addr)
    except Exception as e:
        print("Qwiic library/I2C problem:", e)
    print(f"handheld button {hex(args.handheld_addr)}: {'OK' if handheld else 'NOT FOUND'}")
    print(f"pedal button    {hex(args.pedal_addr)}: {'OK' if pedal else 'not found - use PiTFT button A'}")
    if not handheld and not args.keys:
        sys.exit("No handheld button. Check the cable (i2cdetect -y 1) or run with --keys.")

    if not args.no_display:
        try:
            display = Display()
            print("display: OK")
        except Exception as e:
            print("display: NOT AVAILABLE -", e)

    mqtt = None
    if args.mqtt:
        try:
            mqtt = Mqtt(args.mqtt, args.chair)
        except Exception as e:
            print("MQTT: not connected -", e)

    log = Log(here / "logs", mqtt)
    out = Outputs(display, handheld, make_sounds(Path("/tmp/chairside_sounds")), not args.no_sound)
    clf = SqueezeClassifier()
    pedal_edge, a_edge, b_edge = EdgeButton(), EdgeButton(), EdgeButton()
    keys = Keys() if args.keys else None
    session = Session(out, log, time.monotonic())
    print("\nReady. 1 squeeze = PAUSE, hold = PAIN, 2 squeezes = OK. Pedal or PiTFT A confirms. Ctrl+C to stop.\n")

    i2c_errors = 0
    try:
        while True:
            now = time.monotonic()
            try:
                if handheld:
                    for ev in clf.update(handheld.is_button_pressed(), now):
                        session.on_patient(ev, now)
                if pedal and pedal_edge.update(pedal.is_button_pressed(), now):
                    session.on_ack(now)
            except OSError:
                i2c_errors += 1
                if i2c_errors % 100 == 1:
                    print("I2C read error - check the Qwiic cables")
            if display:
                if a_edge.update(display.a_pressed(), now):
                    session.on_ack(now)
                if b_edge.update(display.b_pressed(), now):
                    session.toggle_pacer(now)
            if keys:
                for k in keys.read():
                    if k in "pho":
                        session.on_patient({"p": PAUSE, "h": PAIN, "o": OK}[k], now)
                    elif k == "a":
                        session.on_ack(now)
                    elif k == "b":
                        session.toggle_pacer(now)
            session.tick(now)
            time.sleep(POLL_S)
    except KeyboardInterrupt:
        pass
    finally:
        if keys:
            keys.restore()
        if handheld:
            try:
                handheld.LED_off()
            except OSError:
                pass
        if display:
            try:
                display.draw(kind="idle", pacer=False)
            except Exception:
                pass
        log.summary()


if __name__ == "__main__":
    main()
