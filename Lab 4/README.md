# Ph-UI!!!

Members: Rohil Saraf (rohilsaraf97), Andreas Kilbinger (andikilbinger)  
Project name: Tea Bag Dunker

The photos, the code and the write-up from Part D on are copied from [Rohil's repo](https://github.com/rohilsaraf97/Interactive-Lab-Hub/tree/Fall2026/Lab%204). The sensor and servo notes in Parts A to C are from my own Pi, and the photos there show Rohil's setup.

---

# Part 1

## Part A. Capacitive Sensing

I plugged the MPR121 capacitive sensor into the Qwiic port on the Mini PiTFT. The Pi found it at address `0x5a`. Then I ran `cap_test.py` and touched the pads. It picked up touches on pads 6, 7, 8, 9 and 10, so the sensor works.

<img src="media/touch.jpeg" width="400"> <img src="media/touch_output.jpeg" width="400">

One thing I learned: when I plugged the sensor in while the Pi was running, the Pi rebooted. After that I always shut the Pi down before plugging in new boards.

## Part B. More Sensors

I tested every sensor one at a time with the example scripts.

**Light / proximity / gesture sensor (APDS-9960, `0x39`)**
- `proximity_test.py`: reads about 0 when nothing is close. It goes up to around 236 when my hand is right above it. It only reacts when you are really close (a few cm).
- `gesture_test.py`: my first try didn't detect anything. On the second try I swiped closer, about 2 to 5 cm above the sensor, and it picked up left and right swipes. I didn't get up and down to work in the time I tested.
- `color_test.py`: about 530 to 660 lux in the room. When I covered it, it went down to about 0. The lux number sometimes went a bit negative when it was covered, which seems to be a quirk of the library.

<img src="media/color_gesture_proximity.jpeg" width="260"> <img src="media/proximity_output.jpeg" width="260"> <img src="media/gesture_output.jpeg" width="260"> <img src="media/color_output.jpeg" width="260">

**Rotary encoder (`0x36`)**
- `encoder_test.py`: the position goes up and down when I turn the knob both ways, and pressing the knob shows "Button pressed" / "Button released".
- I also lit up the NeoPixel on the encoder and made it go red, green and blue.

<img src="media/rotary.jpeg" width="400"> <img src="media/rotary_output.jpeg" width="400">

**Joystick (`0x20`)**
- `joystick_test.py`: X and Y both go from 0 to about 1023 and sit at about 510 in the middle. The button reads 0 when pressed.

<img src="media/joystick.jpeg" width="400"> <img src="media/joystick_output.jpeg" width="400">

**Distance sensor (VCNL4040, `0x60`)**
- `qwiic_distance.py`: 0 when nothing is in front of it. It goes up to about 30 to 130 when my hand comes close. It only works well from about 1 to 10 cm. Right up against the sensor it went to 254 and then jumped back down to 2, so very close readings are not reliable.

<img src="media/distance.jpeg" width="400"> <img src="media/distance_output.jpeg" width="400">

## Part C. Servo Actuation

This part did not go smoothly.

The first time I connected the servo to my SparkFun Servo pHAT, it smelled burnt, so I unplugged it. The Pi and the Mini PiTFT were fine after that.

Then I tried to find what was broken:
- The Pi still found my pHAT on I2C at `0x40`.
- I read the chip's settings and it was sending a normal servo signal (50 Hz) on channel 0.
- The servo still didn't move on channel 0, 4 or 15.
- I held the servo in place with the code and tried to turn the arm by hand. It felt the same with the signal on and off, so the motor wasn't getting power.
- I tried the same servo on a friend's pHAT and it moved fine.

So the servo is ok and my pHAT is broken. My guess is the power part of the board (the USB-C side) burned out when it smelled. The chip still talks to the Pi, but no power gets to the servos.

On Rohil's Pi the Servo pHAT worked. `pi_servo_hat_test.py` made the servo sweep back and forth:

<img src="media/servo.jpeg" width="400">

[Video of the servo sweeping](media/servo.mp4)

---

## Part D. Physical Interaction Design: Feast Automata

### Our idea: Tea Bag Dunker

If you forget the tea bag in the cup, the tea gets way too strong. So we built a little machine that dunks the tea bag for you and takes it out when it's done.

How it works:

1. You put your mug on the marked spot. A distance sensor under the base notices the mug, and the light on the knob flashes.
2. You turn the rotary encoder to pick how strong you want the tea. The light shows the strength (light yellow = weak, dark brown = strong).
3. You press the knob to start. The servo lowers the tea bag into the mug.
4. While it steeps, the servo dunks the bag up and down every few seconds. The light slowly goes from green to orange to brown so you can see how much time is left.
5. When time is up, the arm lifts the bag out and holds it over the mug so it can drip. The light blinks.
6. If you pick up the mug in the middle, the sensor notices and the arm lifts the bag right away.

### 5 sketches

We drew 5 different ways to arrange the sensor, servo and electronics.

**Sketch 1: Crane.** A post next to the mug with the servo on top. A long arm reaches over the mug and the bag hangs from the end. The distance sensor sits in the base under the mug.

<img src="media/sketch1.png" width="400">

**Sketch 2: Arch.** A bridge over the mug with the servo in the middle. The bag goes straight up and down on a string the servo winds up.

<img src="media/sketch2.png" width="400">

**Sketch 3: Seesaw.** A lever on a pivot. The servo pushes the short end up, so the long end with the bag goes down.

<img src="media/sketch3.png" width="400">

**Sketch 4: Mug clip.** A small box that clips onto the rim of any mug, with the servo and knob inside. No base needed.

<img src="media/sketch4.png" width="400">

**Sketch 5: Tea butler.** A cardboard butler standing next to the mug. The servo is his shoulder, so his arm dunks the bag. The knob is a dial on his chest, and the Pi is hidden inside his body.

<img src="media/sketch5.png" width="400">

### What questions do the sketches raise?

- Can a small servo lift a wet tea bag, and does the arm swing far enough to pull it fully out of the tea?
- Where does the distance sensor need to sit to reliably tell when a mug is there? Does it work through cardboard, or does it need a hole?
- How do we keep the Pi and the boards away from the hot water and steam?
- Will the cardboard stay stiff, or bend when the arm moves or gets wet?
- Will it tip over? This is a big question for the mug clip, where everything sits on the rim.
- Can someone tell how strong the tea will be just from the color of the light?

### What do we need to prototype to answer them?

- Build the post and arm, hang a real wet tea bag from it, and move it by hand to see how high it needs to go.
- Try the distance sensor under a mug and see whether it can reliably detect it.
- Check how much steam reaches the back of the post.
- Push and shake the frame to see if it bends or tips.
- Let someone try it without explaining the light colors.

### Which design we picked and why

We picked **Sketch 1, the crane**.

- It's the simplest to build. The servo swings the arm directly, with no strings, spools or pivots.
- The distance sensor fits naturally in the base under the mug, and the knob goes on the front where people reach first.
- The Pi sits behind the post, away from the steam.
- The base is big and flat, so it won't tip over like the mug clip might.

### Rough prototype

The rough prototype is a cardboard base (about 20 × 30 cm) with a folded triangle-tube post. The servo sits in a slot near the top of the post, and a double-layer cardboard arm is glued to the servo horn. A notch at the end of the arm holds the tea bag string. The distance sensor is taped under a hole in the base where the mug goes, the knob pokes up through the front of the base, and the Pi sits behind the post.

<img src="media/part_d_1.jpeg" width="400"> <img src="media/part_d_2.jpeg" width="400">

[▶ Video: rough prototype, dunking by hand](https://youtube.com/shorts/EggXWdScXNs?feature=share)

What we learned from building it:

- **Arm length:** We first cut the arm at 18 cm, but the post is only about 12 cm from the center of the mug, so we trimmed it until the notch sat right above the middle of the mug.
- **Stiffness:** We glued two layers of cardboard together for the arm and folded the post into a triangle tube so neither bends when the arm swings with a wet tea bag.
- **Sensor placement:** The distance sensor needs a hole in the base right under the mug. Through the hole it clearly sees the mug (see readings in Part E).
- **Cables:** The standard Qwiic cables were too short to reach from the Pi behind the post to the knob and the sensor at the front. We used a breadboard under the base as a hub where all the Qwiic cables meet
- **Drips:** When the mug is lifted away, the wet bag can drip onto the sensor hole. So the arm holds the bag over the mug to drip before you take it. Also cover the platform with plastic.

---

# Part 2

## Part E. Build & Integrate: Sensing + Actuation

### What we built

The Tea Bag Dunker uses **two inputs** and **two outputs**:

|        | Part                                      | What it does                                             |
| ------ | ----------------------------------------- | -------------------------------------------------------- |
| Input  | Distance sensor (VCNL4040) under the base | Detects when a mug is placed or lifted                   |
| Input  | Rotary encoder on the front of the base   | Turn to pick tea strength, press to start                |
| Output | Servo on top of the post                  | Lowers, dunks and lifts the tea bag                      |
| Output | NeoPixel on the encoder                   | Shows strength, steeping progress, and when tea is ready |

**Code:** [`tea_dunker.py`](tea_dunker.py)

```
python tea_dunker.py
```

| Strength    | Steep time | Dunk every | Light color  |
| ----------- | ---------- | ---------- | ------------ |
| Very weak   | 2 min      | 8 s        | Light yellow |
| Weak        | 3 min      | 6 s        | Yellow       |
| Medium      | 4 min      | 4 s        | Orange       |
| Strong      | 5 min      | 2.5 s      | Brown        |
| Very strong | 6 min      | 1.5 s      | Dark brown   |

Stronger tea also gets faster servo movement, so a strong cup looks noticeably more energetic than a weak one. The servo always moves in small 2-degree steps instead of jumping straight to an angle, so the wet bag doesn't get flung around.

### Interaction diagram

```mermaid
flowchart TD
    A[Mug placed on base] -->|distance sensor reading > 1000| B[Light flashes white]
    B --> C[Turn knob: pick strength<br/>light shows yellow to dark brown]
    C -->|press knob| D[Servo lowers bag into mug]
    D --> E[Dunk every few seconds<br/>light fades green to orange to brown]
    E -->|timer ends| F[Servo lifts bag out<br/>light blinks brown]
    E -->|mug lifted or knob pressed| G[Stop early: servo lifts bag]
    F -->|mug lifted| A
    G --> A
```

### Wiring

- The Servo pHAT sits on top of the Mini PiTFT on the Pi. The servo plugs into channel 0.
- A breadboard under the base acts as a Qwiic extender: the Pi, and the distance sensor each connect to it with a Qwiic-to-pin cable, and then the encoder connects to the distance sensor via Qwiic cable chaining.

### Working prototype

[▶ Video: full tea cycle](https://youtube.com/shorts/SZrzjsSaJDw?feature=share)

<img src="media/final_1.jpeg" width="400"> <img src="media/final_2.jpeg" width="400">

### Iterations

1. **Mug threshold.** With the sensor first taped loosely under the hole, the "no mug" reading drifted from about 860 to about 760, while a mug read about 1460. We taped the sensor down more firmly, and after that the empty reading stayed steady at about 480 to 500 while a mug read about 1400 to 1500. We set `MUG_THRESHOLD = 1000`, halfway between, so small wiggles don't trigger it.
2. **Servo angles.** We tuned the angles on the real build: `UP_ANGLE = 0` lifts the bag clear of the rim, `DOWN_ANGLE = 60` puts it in the tea. We increased each dunk (`DIP`) from 20 to 30 degrees so the bag moves enough in the water to be clearly visible.
3. **Knob direction.** At first, turning the knob right made the tea _weaker_, which felt backwards. We flipped the encoder direction so right = stronger, like turning up a volume knob.
4. **Labels.** It wasn't obvious where to put the mug or what the light colors meant, so we added printed labels: a "place mug here" circle (with a window cut out for the sensor), a weak-to-strong dial around the knob, a how-to card on the post, and a legend for the light colors.

### Reflection

**How does the sensor shape the physical response?** The distance sensor makes the mug itself the on/off switch. Because the machine only works when a mug is there, it can't dunk a bag into nothing, and lifting the mug is a natural, instant way to stop it. The knob adds a deliberate choice (how strong) on top of that automatic detection.

**How does the physical arrangement change the interaction?** Putting the sensor right under the mug spot made detection very reliable, since there's a big jump in readings. But it also meant the sensor sits right where the tea bag drips. Putting the knob at the front makes it the first thing you touch, and keeping the Pi behind the post keeps it away from steam.

**What thresholds, timing or movement make it feel clear or playful?** The threshold had to sit well between the empty and mug readings, or it would flicker on and off. Slow, gentle dunks for weak tea and fast, jerky dunks for strong tea make the strength feel physical, not just a number. The white "hello" flash when the mug is placed tells you it noticed you.

**What changes when you adjust sensor placement or servo motion?** A loosely taped sensor drifted by about 100, which was enough to make the threshold unreliable. Taping it firmly fixed it. Small changes to the servo angles made the difference between the bag clearing the rim or dragging over it.

**What was fun, surprising or challenging?** Surprising: the sensor reads about 500 even with no mug, because it sees the cardboard around the hole. Challenging: cable length. The Qwiic cables didn't reach across the base, so we had to use a breadboard as a hub. Fun: watching the light slowly fade toward brown while the bag dunks makes waiting for tea feel like something is happening.

---

## Part F. Final Documentation

### Looks like

<img src="media/final.jpeg" width="400"> <img src="media/final_3.jpeg" width="400">

The Tea Bag Dunker is a small cardboard crane that sits on a kitchen counter or desk next to your mug. The base is about 20 × 30 cm and the post is about 20 cm tall, roughly the size of a desk lamp. It's made of cardboard, tape and hot glue, so it's light, but the wide base keeps it from tipping when the arm moves. The mug spot is marked with a printed circle, the knob has a weak-to-strong dial around it, and a how-to card on the post explains the steps. The electronics are hidden under the base and behind the post, away from the hot water.

### Works like

[▶ Video: full tea cycle](https://youtube.com/shorts/SZrzjsSaJDw?feature=share)

<img src="media/final_4.jpeg" width="400">

The distance sensor under the base detects the mug (reading above 1000). The rotary encoder picks one of 5 strengths (2 to 6 minutes). The Raspberry Pi runs [`tea_dunker.py`](tea_dunker.py), which tells the Servo pHAT to lower the bag, dunk it every few seconds, and lift it out when the timer ends. The NeoPixel on the encoder shows each stage: white flash = mug found, yellow to brown = strength, green to orange to brown = time left, blinking = done. Lifting the mug at any time stops it and lifts the bag.

### Acts like

[▶ Video: a participant using it](https://youtube.com/shorts/KtWW4rYMzgM?feature=share)

We gave a participant a mug and a tea bag and only said "make some tea," without explaining how it works.

- **What they understood right away:** That they had to place the cup of hotwater under the crane
- **What confused them:** how to start the brewing process, not immediately obvious that you can press the encoder button, also strength selection, even with instructions was difficuly to understand
- **What they thought the light colors meant:** Strength was perceived correctly, however, the wait time and the finish signals were confusing.
- **What we would change based on this:** Clearer instrcuctions for using the encoder, maybe a screen to help the user with every step or a speaker. Also a color sensor for automatic strength detection. Also a mechanism for adding/removing the tea bag or a signal for that
