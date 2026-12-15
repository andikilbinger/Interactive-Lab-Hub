#!/usr/bin/env python3
"""
Check the v2 Qwiic chain one part at a time:  python test_outputs.py
  1. scan the I2C bus (expect 0x38 Vibro, 0x3c OLED, 0x6a IMU)
  2. buzz the Modulino Vibro 300 ms at low / medium / high power
  3. show the OLED screens for a few seconds each
Options: --skip-vibro, --skip-oled, --powers 25 45 75
"""
import argparse
import time

import backsaver as bs

KNOWN = {0x38: "Modulino Vibro", 0x3C: "OLED SSD1306", 0x6A: "IMU LSM6DS3", 0x6B: "IMU (alt address)"}


def scan():
    from smbus2 import SMBus
    found = []
    with SMBus(1) as bus:
        for addr in range(0x08, 0x78):
            try:
                bus.read_byte(addr)
                found.append(addr)
            except OSError:
                pass
    for a in found:
        print(f"  0x{a:02x}  {KNOWN.get(a, '?')}")
    for a, name in KNOWN.items():
        if a not in found and a != 0x6B:
            print(f"  0x{a:02x}  {name}: MISSING")
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-vibro", action="store_true")
    ap.add_argument("--skip-oled", action="store_true")
    ap.add_argument("--powers", type=int, nargs="+", default=[25, 45, 75])
    args = ap.parse_args()

    print("I2C bus 1:")
    scan()

    if not args.skip_vibro:
        print("\nModulino Vibro:")
        try:
            v = bs.Vibro()
            for p in args.powers:
                print(f"  buzz 300 ms at power {p}", flush=True)
                v.buzz(300, p)
                time.sleep(1.2)
            print("  double-buzz (sitting back up)", flush=True)
            v.pattern([(120, bs.BUZZ_POWER), (120, bs.BUZZ_POWER)])
            time.sleep(1.0)
            v.close()
        except Exception as e:
            print("  FAILED:", e)

    if not args.skip_oled:
        print("\nOLED:")
        try:
            o = bs.Oled()
            for kw in (dict(state="calibrating", countdown=3), dict(state="good", angle=3, upright=92),
                       dict(state="drifting", angle=17, upright=88, over_for=2),
                       dict(state="slouch", angle=24, upright=80, over_for=6)):
                print("  showing", kw["state"], flush=True)
                o.dev.image(o.render(**kw))
                o.dev.show()
                time.sleep(2)
            o.off()
        except Exception as e:
            print("  FAILED:", e)


if __name__ == "__main__":
    main()
