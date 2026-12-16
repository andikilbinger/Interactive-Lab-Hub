# Final Project: Back Saver

**Andreas Kilbinger** (NetID awk84, GitHub [andikilbinger](https://github.com/andikilbinger)) · solo project · Interactive Device Design, Fall 2026

Back Saver is a wearable that reminds dentists to keep their upper body upright during procedures. A back brace carries a motion sensor high between the shoulder blades, a Raspberry Pi 5 and a power bank. One Qwiic cable runs from there to a wrist strap with a vibration motor and an OLED screen, with a green button on the cable. When you stay slouched for 3 seconds, your wrist buzzes and the screen says "SIT UP", silently, so nobody else in the treatment room is disturbed. When you sit back up, it double-buzzes. The green button recalibrates the "straight back" baseline for a new posture or a new wearer.

![Back Saver v2: back brace with Pi, sensor and power cable; green button on the cable; wrist unit with OLED and vibration motor](media/v2_overview.jpg)

*The full v2 system: back brace carrying the Pi with the motion sensor, the green recalibration button on the cable, and the wrist unit with the OLED and vibration motor.*

**Videos demonstrating testing** (two classmates wearing the finished v2): [test 1](media/test_classmate_1.mp4) · [test 2](media/test_classmate_2.mp4), more in [section 4](#4-testing).

> **Collaboration and help:** I worked on this project alone. Code patterns came from my earlier labs (Lab 2 screen code, Lab 4 Qwiic Button and IMU tests, Lab 5 Piper voice). I used Claude (claude.ai and Claude Code) to brainstorm project directions, plan the build, write and debug code, and help draft this documentation. Claude Code also ran tests on the Pi over SSH and helped with hardware bring-up and tuning.

---

## Contents

1. [Project plan](#1-project-plan)
2. [The device and how to use it](#2-the-device-and-how-to-use-it)
3. [Design process](#3-design-process)
4. [Testing](#4-testing)
5. [Build it yourself](#5-build-it-yourself)
6. [Limitations and next steps](#6-limitations-and-next-steps)
7. [Personal reflections](#7-personal-reflections)

---

## 1. Project plan

*Updated from my Nov 11 plan, which described a different idea, Chairside Signal. Why I switched is explained in [section 3](#3-design-process).*

### Big idea

Many dentists end up with back pain. To see properly into a patient's mouth, you hold your upper body in awkward positions and angles, often for a long time. I and many of my classmates experienced this ourselves while practicing. Back Saver is a wearable that notices when you round your back and reminds you, during the procedure itself, to sit up straight.

### Timeline (what actually happened)

| Date | Step | What happened |
| --- | --- | --- |
| Mon Nov 9 | Concept | Concept plan presentations; Chairside Signal chosen |
| Wed Nov 11 | Project plan | Submitted plan, parts list and fallback for Chairside Signal |
| Mon Nov 30 | Pivot and v1 | Switched to Back Saver; wrote the first `backsaver.py`, then built and tuned v1 on the real hardware that night |
| Tue Dec 1 | Functional check-off | Demonstrated v1 to the teaching team on Zoom |
| Thu Dec 3 | v2 design | Planned the wearable version from the check-off feedback; ordered parts |
| Mon Dec 7 | v2 build, final presentation | Built v2 the same day; presented in class |
| Wed Dec 9 | User tests on video | 2 classmates wore the finished v2 |
| Mon Dec 14 | Documentation | This repository |

### Parts

| Part | Role | Source |
| --- | --- | --- |
| Raspberry Pi 5 (in a clear case on the brace) | Runs `backsaver.py` | Course kit |
| Adafruit LSM6DS3TR-C 6-DoF IMU (#4503) | Measures the tilt of the upper back | Course kit |
| SparkFun Qwiic Button, green | New wearer / recalibrate | Course kit |
| Arduino Modulino Vibro (ABX00130) | Vibration on the wrist, plugs into Qwiic | Amazon, $11.36 |
| ELEGOO 0.96" OLED, SSD1306, 128x64, I2C | Screen on the wrist | Amazon, $9.99 for 3 |
| Hiteuoms Qwiic cable kit (incl. 2x 50 cm, 2x Qwiic-to-female-Dupont) | Cable from back to wrist, OLED adapter | Amazon, $9.98 |
| Schiara posture corrector (back brace) | Carries sensor, Pi and power bank | Amazon, $18.99 |
| Anker 10,000 mAh power bank, USB-C 5V/3A | Powers the Pi untethered | Amazon, $25.99 |
| Anker USB-C to USB-C cable | Power bank to Pi | Amazon, $9.99 for 2 |
| VELCRO elastic straps | Wrist strap and cable routing | Amazon, $8.17 for 4 |
| USB speaker | Voice prompts in v1; optional in v2 | Course kit |
| Adafruit Mini PiTFT 1.14" | Status screen on the Pi: the main screen in v1, a second display on the back in v2 | Course kit |

Nothing is soldered. Every part plugs in, so the device can be rebuilt or taken apart again.

### Fall-back plan

Every output is optional in the code. If one is missing or fails, it's logged and the rest keeps running:

- **Vibration fails:** the OLED still shows the warning, and with a speaker plugged in the device falls back to the v1 voice behavior.
- **OLED fails:** status goes to the terminal over SSH, which can be shown on a laptop.
- **Wearable fails:** the wired v1 setup (Pi on the desk, IMU on a strap) still runs with `./run.sh`.
- **Sensor or cable fails during a demo:** `python backsaver.py --sim` drives the same logic from the keyboard (w/s = tilt, c = calibrate, space = pause).

---

## 2. The device and how to use it

| Back unit | Pi close-up | Wrist unit |
| --- | --- | --- |
| ![Pi strapped to the brace](media/v2_back_unit.jpg) | ![Pi with the IMU and Mini PiTFT](media/v2_pi_closeup.jpg) | ![OLED and vibration motor on the wrist strap](media/v2_wrist_unit.jpg) |
| The Pi sits in a clear case on the brace, held with a Velcro strap; the orange cable is power | The LSM6DS3TR-C IMU is mounted on the Pi case next to the Mini PiTFT, which shows the status on the back ("good", 9°, upright 100%, nudges 0) | The OLED (picture flipped 180° for this mount) and the vibration motor on the Velcro wrist strap |

**How to use it:**

1. Plug the power bank into the Pi. A systemd service starts Back Saver on boot and waits 20 seconds, so you have time to put it on.
2. Put on the brace so the sensor and Pi sit high on your back, between the shoulder blades, and strap the vibration motor and OLED to your wrist.
3. Sit in your **normal working posture** (not extra stiff) during the 3-second calibration. That posture becomes "your upright."
4. Work normally. The OLED shows a status word in its yellow band (OK / SLOUCHING Ns / SIT UP / MOVING / SIT UPRIGHT), a small side-view figure that leans with your real angle, the angle number, and your "upright %".
5. If you stay tilted more than 13° for 3 seconds, your wrist buzzes and the OLED shows "SIT UP". While you stay slouched, it buzzes again every 10 seconds.
6. When you sit back up (below 11°), it double-buzzes.
7. **Press the green button to recalibrate** when you change your working position, or when someone else puts the device on. It buzzes once, shows a 3-2-1 "SIT UPRIGHT / to calibrate" countdown, saves a new straight-back baseline and resets the stats. The previous wearer's stats stay in the log.

Bending down, standing up or taking the brace off (a tilt over 60°) counts as "MOVING" and doesn't trigger an alarm.

**Optional voice escalation:** with a USB speaker plugged in, the code adds a voice prompt "Sit up straight." after 15 seconds of slouching (repeated every 20 s) and says "Good job" when you sit up after it spoke. The final wearable runs without the speaker; see [why](#34-version-2-wearable-final-presentation-dec-7).

**What it senses.** The IMU measures the direction of gravity at 25 Hz, with a low-pass filter. Back Saver compares the current direction with the one saved during calibration; the angle between them is how far your upper body is tilted. This works whichever way the sensor is mounted. Every second and every event go into a CSV log, and on exit the program prints a summary: minutes monitored, % of time upright, number of nudges, longest slouch, and how fast you sat up after a nudge.

---

## 3. Design process

<!-- TODO (optional): add scans or photos of your own sketches as media/sketches.jpg -->

### 3.1 First concept: Chairside Signal

The first concept was a communication tool between patient and dentist. During treatment the patient can't talk, so the usual signal is raising a hand. Chairside Signal replaced that with a squeezable handheld:

- **Patient side:** 1 squeeze = pause, squeeze and hold = pain, 2 quick squeezes = "I'm OK." Between signals the handheld's LED pulsed slowly to pace breathing.
- **Dentist side:** a light and screen near the operating light turned amber, red or green with a chime. The dentist confirmed hands-free with a foot pedal (a second Qwiic Button), and the patient got a confirmation back.
- **Code:** [`chairside.py`](v1_code/chairside.py) implemented the squeeze patterns, the dentist display and the log.

**Why I dropped it.** While building it, I realized I was solving a problem that isn't really there. In most treatments, the patient raising a hand works well enough. That fits the background research: patient signal devices have existed as patents for decades (for example a squeeze handgrip with alarm buttons from 1989), and none of them replaced the raised hand.

### 3.2 The pivot: Back Saver

I switched to a problem I and my classmates actually have: back pain from working bent over patients. The idea started as "Neck Saver," a sensor on a headband or loupes measuring neck flexion, and widened to the whole upper back, because that is where the slouch shows most clearly.

Options I considered for sensing posture:

| Option | Why not (or why) |
| --- | --- |
| Side-view camera (MediaPipe Pose) | Needs a fixed camera and a clear side view; struggles with clutter |
| Pressure pads in the chair backrest | Only works if you lean on the backrest, which dentists don't |
| **IMU on the upper back** | **Chosen:** works anywhere, nothing to set up around the chair |

### 3.3 Version 1: wired prototype (functional check-off, Dec 1)

[![Version 1 on the chest strap](media/v1_front_view_thumb.jpg)](media/v1_front_view.mp4)

In v1, the Pi and the IMU sat on my heart-rate chest strap, powered by a USB-C cable, with a USB speaker clipped next to them. The Mini PiTFT showed a side-view stick figure tilting with me, the angle, the status and the share of time upright, and turned red with "SIT UP" when I slouched.

v1 videos: [front view](media/v1_front_view.mp4) · [PiTFT "SIT UP" screen](media/v1_pitft_sit_up.mp4)

Getting onto the Pi from home was the first hurdle: the USB cable to the laptop only supplies power, so I used an Ethernet cable first and then moved the Pi to my home Wi-Fi.

**What I changed while testing it on myself:**

- **Tones became voice prompts** ("Start.", "Sit up straight.", "You're sitting up straight. Good job."), made with the Piper voice from Lab 5. While wearing it I couldn't see the screen behind me, and a beep alone didn't say what to do.
- **Calibrating in my normal working posture** instead of sitting extra stiff made a big difference: normal sitting then read 0 to 5°, a real slouch 22 to 36°, leaving a wide gap for the threshold. Breathing moves the reading by less than 0.5°.

| Setting | Start | Final | Why |
| --- | --- | --- | --- |
| Slouch threshold | 15° | 13° | Sits in the gap between normal sitting and slouching |
| Hysteresis | 4° | 2° | Upright again below 11°, so the recovery is confirmed promptly |
| Wait before the nudge | 10 s | 5 s, then 3 s | The silent warning stage felt like the device was broken |

**Known limitation found here:** the sensor measures how far the upper body tilts, not how much the spine bends. Leaning forward with a straight back (a hip hinge, which is good posture) also triggers it.

### 3.4 Version 2: wearable (final presentation, Dec 7)

After the check-off, I redesigned it to be fully worn on the body, with silent feedback where the wearer can notice it.


| Change | Why |
| --- | --- |
| Heart-rate chest strap → back brace | A more secure fit, and the Pi and sensor sit higher on the back, where slouching shows, so the measurement is more accurate. It also carries the power bank |
| Wall power → power bank, autostart on boot | No laptop or desk needed; it starts by itself |
| Screen on the Pi → OLED on the wrist | On the back, the wearer can't see a screen |
| Speaker removed; voice → vibration on the wrist | In a medical or dental procedure, a speaker talking out loud would distract the patient and the team. A buzz is private. Voice stays in the code only as an optional escalation |
| Green button: new wearer / recalibrate | When you change posture or someone else wears it, a new straight-back baseline prevents false alarms. It also let visitors at the showcase try it one after another |
| "MOVING" limit 50° → 60° | Raised after testing |
| Main screen moved from the Pi to the wrist | The wearer can't see the Pi on their back. The Mini PiTFT stays on the Pi as a second display, but the wearer reads the wrist OLED |
| No soldering | All Qwiic plug-in parts, so they can be reused or returned |

Smaller decisions along the way:

- **Haptics:** I first planned a DRV2605L driver with a coin motor, but both need soldering. The Arduino Modulino Vibro has the driver and motor on one board with Qwiic sockets, so it plugs straight into the chain.
- **How to wear it:** I compared the chest strap, medical tape on the back, a magnetic clip under the collarbone and a back brace. The brace won because it holds the sensor securely and also carries the Pi and the power bank.
- **OLED orientation:** the picture is flipped 180° because of how the screen sits on the strap.
- **Wireless** (an ESP32 with the sensor and a battery) was considered but deferred: it couldn't be built and tested in the time left.

---

## 4. Testing

### Testing on myself (v1)

Last tuning run: 4 slouches, 4 nudges at exactly 3 s, "Good job" about 1.7 s after sitting up, no false alarms. Taking the strap off (about 100°) was correctly ignored as movement.

Before the showcase, I tested v2 after a full reboot on the power bank: all parts were found and the power was fine.

### Testing with other people

Besides me, four people wore Back Saver:

- **During development:** 2 classmates wore it for testing. What I saw in their sessions led to the changes listed below.
- **After the final presentation (filmed Wed Dec 9):** 2 classmates wore the finished v2. The [videos](#video) show how it works and that it works on other people, not just on me.

<!-- Optional TODO: add one or two things the testers said -->

What changed because of user testing during development:

- **The heart-rate strap was replaced by a back brace.** The strap didn't hold the sensor securely enough. The brace fits more firmly and lets the Pi and accelerometer sit higher on the back, which gives a more accurate measurement of actual slouching.
- **The speaker was dropped.** Voice commands about posture would distract everyone in a medical or dental procedure, so feedback became silent: vibration and the screen on the wrist.
- **Recalibration got its own button.** Different wearers and changing working positions need a new straight-back baseline, otherwise the device reports false slouches.

### Video

Filmed on Dec 9, with two classmates wearing the finished v2 (click a picture to open the video):

| Test 1 | Test 2 |
| --- | --- |
| [![User test 1](media/test_classmate_1_thumb.jpg)](media/test_classmate_1.mp4) | [![User test 2](media/test_classmate_2_thumb.jpg)](media/test_classmate_2.mp4) |

---

## 5. Build it yourself

### Wiring

Everything except power is one I2C chain, connected with Qwiic cables:

```
Power bank ──USB-C──> Raspberry Pi 5 + Mini PiTFT
                         │ Qwiic port on the PiTFT
                    IMU LSM6DS3TR-C      (on the Pi case, high between the shoulder blades)
                         │ 50 cm Qwiic cable over the shoulder and down the arm
                    Green Qwiic Button   (on the cable)
                    Modulino Vibro       (wrist)
                         │ 15 cm Qwiic-to-female-Dupont
                    OLED SSD1306         (wrist)
```

| Device | I2C address |
| --- | --- |
| IMU (LSM6DS3TR-C) | 0x6A |
| OLED (SSD1306) | 0x3C |
| Modulino Vibro | 0x38 |
| Green Qwiic Button | 0x6F |

OLED wiring from the Qwiic-to-Dupont adapter: black → GND, red → VCC, yellow → SCL, blue → SDA.

Check the bus with `i2cdetect -y 1`; every address above should appear.

### Software setup (fresh Raspberry Pi OS)

1. Enable I2C (and SPI for the optional PiTFT): `sudo raspi-config` → Interface Options. Install `i2cdetect` with `sudo apt install i2c-tools`; it isn't on a fresh image.
2. Connect the Pi to your network. The USB-C port on a laptop only supplies power; use Ethernet or Wi-Fi to reach it with `ssh pi@raspberrypi.local`. A VPN on your laptop can block the connection, which makes the Pi look crashed.
3. Clone this repo and go to `Final Project/`.
4. Create a virtual environment and install the packages: `python -m venv --system-site-packages ~/venv && source ~/venv/bin/activate && pip install -r requirements.txt`. `run.sh` uses the Lab 4 venv (`~/Interactive-Lab-Hub/Lab 4/.venv`) if it exists, otherwise `~/venv`. `backsaver.service` expects the repo at `/home/pi/Interactive-Lab-Hub` and the Lab 4 venv; edit its `WorkingDirectory` and `ExecStart` lines if yours are elsewhere.
5. Optional, for voice: plug in a USB speaker. The code uses the Piper voice from Lab 5 (`~/Interactive-Lab-Hub/Lab 5/.venv/bin/piper` with `Lab 5/voices/en_US-lessac-medium.onnx`), falls back to `espeak-ng`, and otherwise plays tones. The spoken prompts are cached in `~/.cache/backsaver`.
6. Check the bus and the outputs with `python test_outputs.py`: it lists the I2C devices, buzzes the Vibro at three strengths and shows the OLED screens.
7. Run it once by hand with `./run.sh`.
8. Install the boot service with `./install_service.sh`, which sets up `backsaver.service`. From then on it starts whenever the Pi boots on the power bank. It also turns off the Lab 2 IP-screen service (`piscreen.service`) if you have it, because both use the PiTFT; `./install_service.sh --remove` undoes this.

### Files

| File | What it is |
| --- | --- |
| `backsaver.py` | Main program: calibration, posture logic, buzz / OLED / button / optional voice, log |
| `run.sh` | Starts Back Saver with the right environment |
| `test_outputs.py` | Lists the I2C devices, then tests the vibration and the OLED on their own |
| `backsaver.service` | systemd service that starts Back Saver on boot |
| `install_service.sh` | Installs and enables the service |
| `requirements.txt` | Python packages |
| `v1_code/backsaver.py` | Version 1 (PiTFT + speaker), as shown at the functional check-off |
| `v1_code/chairside.py` | Code from the first concept, Chairside Signal |
| `media/` | Photos and videos |
| `logs/` | CSV logs, created when it runs (not in the repo) |

### Settings

| Setting | Value |
| --- | --- |
| Slouch threshold | 13° (2° hysteresis, upright again below 11°) |
| First buzz after | 3 s of slouching |
| Buzz repeats every | 10 s while slouching |
| Voice after (speaker only) | 15 s, repeating every 20 s |
| "MOVING" (no alarm) | above 60° |
| Calibration | 3 s, averaging the last second |
| Boot delay before calibration | 20 s |
| Sensor reading | 25 Hz with a low-pass filter |
| Buzz strength | 100 |

---

## 6. Limitations and next steps

- **Hip hinge triggers it.** One sensor can't tell rounding your back from leaning forward with a straight back. Fix: a second IMU at the lower back (the difference between the two angles is how much the spine itself bends), or a string sensor along the spine.
- **Wrong baseline at boot.** If the Pi boots before the brace is on, the baseline is wrong (for example it shows "MOVING" while sitting upright). Pressing the green button fixes it.
- **Buzz strength.** The motor's real maximum power value isn't documented: Arduino's library calls 50 "maximum," and I drive it at 100. Whether 100 feels stronger than 75 wasn't confirmed.
- **Thresholds are tuned on one person.** 13° and 3 s come from my own posture and need testing on more people.
- **Still wired.** The cable from the back to the wrist can snag. Next: a wireless wrist unit or sensor on an ESP32 with its own battery.
- **Size and weight.** A Pi 5 and a power bank on the back are bulky for a full workday; a microcontroller would make it far lighter.
- **Clinical testing.** Testing with dentists or dental students during real or simulated procedures (for example on a phantom head) is the real proof.
- **Hygiene.** A clinic version needs a wipeable housing.

---

## 7. Personal reflections

**What have you learned or wish you knew at the start of the project?**

I learned to check that the problem is real before building. My first idea, Chairside Signal, turned out unnecessary because the current system in place of just raising the hand works pretty well, so I switched to back pain from awkward working positions, which I know firsthand from dentistry. I also learned that how a wearable sits on the body matters as much as the sensing: moving from a chest strap to a back brace made the readings much better. Testing on classmates early changed the design more than my own planning did. I wish I had started testing sooner and checked that my parts fit together before ordering.

**If you had $1000 to distribute to your team members, how would you distribute it? Why?**

Since I worked solo I think I would just buy some more cool stuff for this and other Pi projects :D
