# Observant Systems: Overnight Sensation

**Team:** Andreas Kilbinger and Rohil Saraf  
**Members:** Andreas Kilbinger (awk84, andikilbinger), [Rohil Saraf](https://github.com/rohilsaraf97) (rs2685, rohilsaraf97)  
**Project name:** Dish Shame

**Who did what:** Rohil and I split the work evenly. We worked on the code and what it should do together, and did the storyboard and the testing together. I ran the tests at home with the Pi.

**Collaboration and help:** The starter code (`yolo_to_qwen.py`, `overnight.py`, `morning.py` and the other Part 1 scripts) is from the class repo. I used Claude (an AI assistant) to help me write the Dish Shame code (`dish_*.py`, `setup_pi.sh`, `start_night.sh`, `install_service.sh`), to debug the Pi setup, and to help write up this README. The screen code is based on Lab 2's `screen_clock.py`, the button on Lab 4's `qwiic_1_button.py`, and the voice on Piper from Lab 3.

---

# Part 1

## Part A. Set up your Pi for on-device AI

I installed everything with one script ([setup_pi.sh](setup_pi.sh)): the Python environment, the YOLO26 nano model (exported to NCNN), Ollama with the two Qwen models, and a Piper voice for Part 2. Before that I tried everything on my Mac first. YOLO found 4 people and 1 bus in the test picture.

`ollama list` on the Pi:

```
NAME            ID              SIZE      MODIFIED
qwen3:0.6b      7df6b6e09427    522 MB    6 weeks ago
qwen3.5:0.8b    de63045f2975    1.3 GB    6 weeks ago
```

## Part B. See: recognize people in real time with YOLO

<!-- TODO (you): screenshot or short video of yolo_person.py through VNC -> media/yolo_person.png -->

Three situations where it did not see me, or saw someone who wasn't there. I didn't save my `yolo_person.py` tests, so these come from the real night at home (the night log and the photos the Pi saved, see Part H):

1. **Only hands in the picture:** YOLO never saw a person during the whole run, even though someone put a spoon in the sink at 20:17 and cleared it at 20:57. The camera looks straight down into the sink, so it only sees a hand for a moment, and that's not enough for "person". (In a short test before, when someone stood at the counter, it did say "person at the counter".)
2. **Light off:** at 18:50 and 18:53 the photos are almost black, and YOLO said "no dishes" even though the mug was still in the sink.
3. **Two mugs on a plate:** from 20:13 to 20:57 the count kept jumping between 1 and 2 cups, because the mugs overlap. The plate under them was never found at all ("plate" isn't one of the things YOLO knows).

Only the first one is about people; the other two are about dishes, which is what my project cares about.

## Part C. See more: hands and pose with MediaPipe

<!-- TODO (you): screenshot or short video of hand_pose.py through VNC -> media/hand_pose.png -->

How I could use pose tracking in my system: for Dish Shame, hand tracking could tell the difference between someone *putting a cup down* and someone just walking past the counter. A hand that opens right above the counter and a new cup showing up at the same spot is a much stronger sign than "a cup appeared". I could also use the "Quiet Coyote" gesture as the bedtime hand-off instead of the button.

## Part D. Reason: run Qwen on the Pi with Ollama

Asked on the Pi with `ask_qwen.py` (times are after the model was already loaded):

| # | Question | Model | Time | Answer |
|---|---|---|---|---|
| 1 | Tell me a bit about the history of Roosevelt Island. | qwen3.5:0.8b | 8.7 s | "Roosevelt Island was originally built as a military fortification during World War II to protect the harbor, but it was later converted into residential land in 1945. Since then, it has served as a historic site for the New York City Museum of Art and is now home to the Roosevelt Island Community Center." |
| 2 | How many cups are in this list: cup, bowl, cup, spoon, cup? | qwen3.5:0.8b | 1.6 s | "There are four cups listed in the list." (it's 3) |
| 3 | Write one short, friendly joke about dirty dishes left in a shared kitchen. | qwen3.5:0.8b | 3.9 s | "Why don't dirty dishes ever get lost? Because they're too full to be forgotten! 😄" |
| 1 | (same as 1) | qwen3:0.6b | 4.7 s | "Roosevelt Island is a small, remote island located in the Pacific Ocean, off the coast of California. It was originally a military base during World War II..." |

Both models made up the history (the smaller one even moved the island to California), and the bigger one couldn't count 3 cups. The joke is fine. That's exactly how I ended up using it in Part 2: Python counts the dishes, and Qwen only writes the joke.

When I first tried the Roosevelt Island question on my laptop, Qwen made almost everything up. It said the island was built for a "Governor George A. Devereaux" in 1904 and became an apartment complex with 60 people. None of that is true. It was Blackwell's Island, then Welfare Island, it got its name in 1973 and Cornell Tech opened there in 2017. It sounded very sure of itself anyway. This changed how I built Part 2 (see Part I).

## Part E. Connect: from YOLO readings to Qwen reasoning

The webcam wasn't plugged in anymore when I did this part, so instead of watching live I gave `yolo_to_qwen.py --log` the 44 real readings from my night at the sink (Part H) and asked: "When did dishes show up in the sink, and was the sink empty at the end?"

```
18:46:23 1 cup
18:46:39 no dishes
18:46:55 2 cups
...
20:57:23 2 cups, 1 spoon
20:57:54 no dishes
asking Qwen...

Qwen (13.2 s):
Dishes appeared in the sink starting around 18:46 when a line noted "no dishes" and then changed to "2 cups". The sink was empty at the end of the recorded time, as all subsequent entries only mention cups or spoons without any dish-related activity.
```

The end result is right (the sink was empty at the end), but the reason makes no sense: cups and spoons *are* dishes.

---

# Part 2: Dish Shame

## Part F. Storyboard

**The idea:** a little device that watches the kitchen sink overnight. At bedtime you press a button to say "the sink is empty now". During the night it counts the dishes that show up. In the morning it tells you what appeared and when, and if dishes were left, it shames you (red screen, "SHAME +3"). It only counts things. It never says who did it. (In the code and on the screen it says "counter", because it works the same for a counter.)

![storyboard](media/storyboard.png)

Before bed / while asleep / when awake:
1. **Before bed:** empty the sink, press the button. It checks the sink and says goodnight.
2. **While asleep:** every 15 seconds it looks at the sink and counts cups, bowls, glasses, bottles and cutlery. It writes down every change.
3. **When awake:** press the button. The screen shows the report and a speaker reads it out loud.

### Feedback

- One classmate said they would find it useful and funny, because they share a place with roommates and nobody ever cleans up.
- Someone else said it might lead to arguments between the roommates. This fits with the choice that it only counts dishes and never says who left them.

### The five questions (Bellotti et al.)

- **Address** (how do I tell it that I mean it?): the button. One press at bedtime, one in the morning.
- **Attention** (how do I know it's listening?): the button light is bright when it waits, dim when it's watching at night. Every minute the screen shows a quick photo of what it sees.
- **Action** (what does it do?): it only counts dishes and logs changes. Nothing else.
- **Alignment** (does it do what I wanted?): the bedtime check tells you right away if it already sees dishes ("Not clean! I see 1 cup").
- **Accident** (how do I fix mistakes?): press the button again at bedtime to re-check. In the morning the facts come from the log, not from the language model, so it can't make up dishes.

## Part G. The interaction before bed

The whole thing is one button. When the Pi is on, the screen says **"Goodnight? Clean the counter, then press the button."** (with the IP at the bottom so I can still find the Pi).

When you press it, it takes 5 photos and counts the dishes. If the counter isn't clean it says so ("Not clean! I see 2 cups") and you can clean up and press again, or wait 20 seconds and it starts anyway. Then it says "Goodnight. I'm keeping an eye on the counter.", the button light goes dim and the screen turns off. That's the hand-off, about 30 seconds.

What the screen showed at bedtime, in order:

| 1. Waiting | 2. After pressing | 3. Night starts |
|---|---|---|
| ![goodnight](media/bedtime_1_goodnight.jpg) | ![checking](media/bedtime_2_checking.jpg) | ![watching](media/bedtime_3_watching.jpg) |

The first screen says "IP no network". At home the Pi has no Wi-Fi, which is fine because everything runs offline. But I noticed the IP only gets checked once when the program starts, so on campus it could also say "no network" if the Wi-Fi connects a few seconds later. I changed it so the IP on that screen updates every few seconds.

## Part H. The observant system at night

How it works ([dish_shame.py](dish_shame.py)):
- **Detector:** every 15 seconds the webcam takes 3 photos and YOLO looks at them ([dish_detect.py](dish_detect.py)).
- **Interpreter:** it only keeps cups, bowls, wine glasses, bottles, forks, knives, spoons, and whether a person is at the counter. It takes the middle value of the 3 photos, so one bad frame doesn't add a fake cup.
- **Log:** a line only goes into the night log when something changes, plus an "I'm alive" line every 10 minutes.
- **Proof on the screen:** when the dishes change, the screen lights up for 10 seconds with the photo YOLO just looked at, with boxes around the dishes and a caption like "01:13 +1 cup (1 dish)". Every minute it also shows a quick 5-second "check" photo, so I could see it was still working.

Everything runs on the Pi with no internet. It starts by itself when the Pi turns on (a systemd service), so I could just plug it in at home.

The real run at home: bedtime at 18:46, morning button at 20:58, so 2 h 12 min (times are the Pi's clock, which was off, see "What worked and what didn't"). It logged 44 changes plus 12 "I'm alive" lines. A few lines from the [night log](night/night_20261101-1846.jsonl):

```
{"t": "2026-11-01T18:46:08", "event": "bedtime", "dishes": {}, "person": false}
{"t": "2026-11-01T18:46:23", "dishes": {"cup": 1}, "person": false, "reading": "1 cup"}
{"t": "2026-11-01T18:46:55", "dishes": {"cup": 2}, "person": false, "reading": "2 cups"}
...
{"t": "2026-11-01T20:17:32", "dishes": {"cup": 2, "spoon": 1}, "person": false, "reading": "2 cups, 1 spoon"}
{"t": "2026-11-01T20:18:03", "dishes": {"cup": 1, "spoon": 1}, "person": false, "reading": "1 cup, 1 spoon"}
{"t": "2026-11-01T20:18:19", "dishes": {"cup": 2, "spoon": 1}, "person": false, "reading": "2 cups, 1 spoon"}
...
{"t": "2026-11-01T20:57:54", "dishes": {}, "person": false, "reading": "no dishes"}
{"t": "2026-11-01T20:58:00", "event": "morning", "dishes": {}, "person": false}
{"t": "2026-11-01T20:58:00", "event": "report", "text": "The counter stayed clean all night. Nice.", "source": "template"}
```

The cup count changed 42 times, mostly between 1 and 2 cups, even though the photos from 20:17 to 20:57 all look the same.

Proof photos the Pi saved during the night (with YOLO's boxes):

| 20:17: dishes in the sink | 18:53: light off, "no dishes" | 20:57: sink cleared |
|---|---|---|
| ![dishes found](media/night_dishes.jpg) | ![dark photo](media/night_dark.jpg) | ![sink cleared](media/night_cleared.jpg) |

What the sink looks like empty (what I want at bedtime) and with dishes in it (what I want it to catch):

| Empty | With dishes |
|---|---|
| ![sink empty](media/sink_empty.jpg) | ![sink with dishes](media/sink_dishes.jpg) |

The setup at home: the Pi sits in a bowl on the shelf above the sink (away from the water), and the webcam is clipped to the edge of the shelf, looking down into the sink.

| From the front | From above |
|---|---|
| ![setup](media/setup.jpg) | ![setup from above](media/setup_top.jpg) |

## Part I. The interaction when awake

Press the button again in the morning. The screen says "Good morning", then shows either **"SHAME +3"** in red or **"All clean!"** in green, and the speaker reads the report out loud ([dish_report.py](dish_report.py)).

**What I learned about Qwen:** my first version let Qwen write the whole report from the log. In a test it said "no one was at the counter" when the log clearly had a person, and it made up "you two". So now:
- **Python writes the facts sentence**, e.g. "3 cups, 1 bowl showed up on the counter overnight, mostly around 1 am." That way the numbers are always right.
- **Qwen only adds one short joke** on top. If the joke has any numbers, times or names in it, I throw it away and just use the facts. In my tests about 1 in 3 jokes broke this rule (for example "three cups" or "midnight").
- **If nothing happened, Qwen isn't asked at all.** It just says "The counter stayed clean all night. Nice." That way it's honest about a quiet night.

The real morning report was **"The counter stayed clean all night. Nice."** Nothing new was in the sink when I pressed the button, so Qwen wasn't asked and it used the fixed sentence (`"source": "template"` in the log).

The screen the next morning:

<img src="media/morning.jpg" width="400" alt="morning report: All clean!">

**Was the sink really clean?** At the end, yes: the last reading before the morning press was "no dishes", and the photo from that moment shows an empty sink. But "stayed clean all night" isn't really true. Mugs and a spoon were in the sink for most of the run and were taken out a minute before I pressed the button. The report only compares the morning with bedtime, so dishes that come and go don't show up.

### What worked and what didn't

- **Worked:** it ran on its own for over 2 hours, logged every change, saved a proof photo for each one, and the morning screen matched the real state of the sink. On a clean morning it didn't ask Qwen, so it couldn't make anything up.
- **Didn't work:** the cup count jumped between 1 and 2 because the mugs overlapped, the plate was never seen, and a dark kitchen looked like an empty sink.
- **Missed:** it never saw a person, because the camera only sees hands. And the report misses dishes that came and went during the night.
- One problem: the Pi has no clock battery. When I unplugged it to take it home there was no internet, so the Pi started with the time from when I unplugged it. The dish counts are right, but the times in the report are off by however long it was unplugged.

---

## Final documentation

**Video:** I don't have a video of the whole system, only photos: the bedtime screens are in Part G, the night photos in Part H and the morning screen in Part I.

- **Looks like:** the Pi with its little screen in a bowl on the shelf above the sink, the webcam clipped to the shelf edge looking down, and the button next to it. At night the screen is dark and only flashes a photo once a minute.
- **Works like:** webcam → YOLO → interpreter (dish counts) → night log → Python facts + Qwen joke → screen + voice.
- **Acts like:** press at bedtime, forget about it, press in the morning and get shamed (or praised).

### Code

| File | What it does |
|---|---|
| [dish_shame.py](dish_shame.py) | the whole night: bedtime, watching, morning |
| [dish_detect.py](dish_detect.py) | YOLO + counting the dishes |
| [dish_report.py](dish_report.py) | the morning report (Python facts + Qwen joke) |
| [dish_hw.py](dish_hw.py) | screen, button, servo flag, voice |
| [setup_pi.sh](setup_pi.sh) | installs everything on the Pi |
| [install_service.sh](install_service.sh) | makes it start when the Pi turns on |
