"""The film's original soundtrack and sound design, synthesised from the same cue list the pictures use.

    ../.venv/bin/python scripts/soundtrack.py      -> public/soundtrack.wav

120 BPM, one bar every two seconds. Nothing is sampled or downloaded, so there is nothing to license.
"""
import json
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
T = json.loads((HERE / "src/timeline.json").read_text())
FPS, CUE, SCENES = T["fps"], T["cues"], T["scenes"]
SR = 44100
LENGTH = T["total"] / FPS
N = int(LENGTH * SR)
rng = np.random.default_rng(26)
at = lambda frame: frame / FPS


class Bus:
    def __init__(self):
        self.x = np.zeros((N, 2))

    def add(self, sound, start, gain=1.0, pan=0.0):
        i = int(start * SR)
        if i >= N:
            return
        sound = sound[max(0, -i):N - i]
        i = max(0, i)
        left, right = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        self.x[i:i + len(sound), 0] += sound * gain * left * 1.414
        self.x[i:i + len(sound), 1] += sound * gain * right * 1.414


drums, bass, pads, keys, fx = Bus(), Bus(), Bus(), Bus(), Bus()
space = Bus()  # reverb send

time = lambda d: np.arange(int(d * SR)) / SR
hz = lambda midi: 440 * 2 ** ((midi - 69) / 12)


def env(d, attack=.005, release=.1, curve=1.0):
    n = int(d * SR)
    e = np.ones(n)
    a, r = min(n, max(1, int(attack * SR))), min(n, max(1, int(release * SR)))
    e[:a] = np.linspace(0, 1, a)
    e[-r:] *= np.linspace(1, 0, r) ** curve
    return e


def spectral(x, low=0.0, high=SR / 2, soft=0.25):
    """Band-limit with smooth edges, in the frequency domain."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    gain = np.ones_like(f)
    if low > 0:
        gain *= 1 / (1 + (low / np.maximum(f, 1)) ** (2 / soft))
    if high < SR / 2:
        gain *= 1 / (1 + (f / high) ** (2 / soft))
    return np.fft.irfft(np.fft.rfft(x) * gain, len(x))


noise = lambda d: rng.standard_normal(int(d * SR))


def saw(freq, d, bright=2500.0, phase=0.0):
    t = time(d)
    out = np.zeros_like(t)
    k = 1
    while k * freq < min(bright * 2.2, 15000):
        out += np.sin(2 * np.pi * k * freq * t + phase * k) / k * np.exp(-((k * freq) / bright) ** 2)
        k += 1
    return out * 0.6


def kick():
    t = time(.42)
    f = 46 + 130 * np.exp(-t * 34)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)
    click = spectral(noise(.42), 1500, 6000) * np.exp(-t * 260) * .25
    return np.tanh((body + click) * 1.5) * .9


def clap():
    t = time(.35)
    n = spectral(noise(.35), 900, 5200)
    e = sum(np.where(t >= o, np.exp(-(t - o) * 55), 0) for o in (0, .011, .023)) * .5 + np.exp(-t * 17) * .5
    return n * e * .42


def hat(d=.07, open_=False):
    t = time(d)
    return spectral(noise(d), 7500, 15000) * np.exp(-t * (14 if open_ else 70)) * .3


def pluck(midi, d=.4, bright=3200):
    t = time(d)
    f = hz(midi)
    s = np.sin(2 * np.pi * f * t) + .42 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 14) + .22 * np.sin(2 * np.pi * 3.01 * f * t) * np.exp(-t * 26)
    return s * np.exp(-t * 11) * env(d, .002, .05)


def bell(midi, d=2.2):
    t = time(d)
    f = hz(midi)
    s = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * k) for r, a, k in ((1, 1, 2.2), (2.0, .45, 3.4), (3.0, .2, 5), (4.2, .16, 7.5), (5.4, .08, 10)))
    return s * env(d, .003, .3) * .5


def pad(notes, d, bright=1500, attack=.35, release=.6):
    out_l = np.zeros(int(d * SR))
    for i, m in enumerate(notes):
        for k, detune in enumerate((-.11, 0, .12)):
            out_l += saw(hz(m + detune), d, bright, phase=i * 1.3 + k * 2.1)
    return out_l / (len(notes) * 2) * env(d, attack, release)


def riser(d, top=9000):
    t = time(d)
    k = (t / d)
    n = noise(d)
    # sweep by crossfading three band-passed layers
    layers = [spectral(n, lo, hi) for lo, hi in ((150, 700), (700, 2600), (2600, top))]
    mixd = layers[0] * np.clip(1 - 2 * k, 0, 1) + layers[1] * (1 - np.abs(2 * k - 1)) + layers[2] * np.clip(2 * k - 1, 0, 1)
    tone = np.sin(2 * np.pi * np.cumsum(180 + 900 * k ** 2) / SR) * .18
    return (mixd * .5 + tone) * k ** 2.2 * env(d, .01, .02)


def whoosh(d=.55, lo=300, hi=5000):
    t = time(d)
    k = t / d
    shape = np.sin(np.pi * np.clip(k, 0, 1)) ** 2.4
    return (spectral(noise(d), lo, hi * .35) * (1 - k) + spectral(noise(d), hi * .35, hi) * k) * shape * .55


def impact(d=2.4, low=38):
    t = time(d)
    sub = np.sin(2 * np.pi * np.cumsum(low + 70 * np.exp(-t * 12)) / SR) * np.exp(-t * 2.3)
    crack = spectral(noise(d), 200, 7000) * np.exp(-t * 16) * .5
    tail = spectral(noise(d), 3000, 12000) * np.exp(-t * 3.2) * .09
    return np.tanh(sub * 1.4 + crack) * .85 + tail


def tick(freq=3200, d=.03):
    t = time(d)
    return np.sin(2 * np.pi * freq * t) * np.exp(-t * 210) * .5


def snip():
    t = time(.5)
    cut = spectral(noise(.5), 3500, 14000) * (np.exp(-t * 90) + .7 * np.where(t > .035, np.exp(-(t - .035) * 120), 0))
    ring = (np.sin(2 * np.pi * 2793 * t) + .6 * np.sin(2 * np.pi * 4186 * t)) * np.exp(-t * 13) * .22
    thud = np.sin(2 * np.pi * 92 * t) * np.exp(-t * 18) * .6
    return cut * .8 + ring + thud


def buzz():
    d = .55
    t = time(d)
    s = saw(hz(34), d, 900) + saw(hz(35), d, 900)
    return s * np.exp(-t * 6) * .8 + np.sin(2 * np.pi * 55 * t) * np.exp(-t * 7)


# ------------------------------------------------------------------ harmony: D minor night, F major day
CHORDS = {  # (bass note, pad voicing, arpeggio)
    "A": [(41, [53, 57, 60, 64], [65, 69, 72, 76]),   # Fmaj7
          (43, [55, 59, 62, 69], [67, 71, 74, 81]),   # G add9
          (45, [57, 60, 64, 67], [69, 72, 76, 79]),   # Am7
          (40, [55, 60, 64, 67], [67, 72, 76, 79])],  # C/E
    "B": [(38, [53, 57, 60, 64], [65, 69, 72, 76]),   # Dm9
          (46, [53, 57, 58, 62], [65, 69, 70, 74]),   # Bbmaj7
          (45, [53, 57, 60, 65], [69, 72, 77, 81]),   # F/A
          (48, [55, 60, 62, 67], [67, 72, 74, 79])],  # Csus2
}
BAR = 2.0
beat = .5
SC = {k: v[0] for k, v in SCENES.items()}
GRID = at(SC["parse"]) - 1.0            # bars start on even seconds, where the scenes change
GROOVE_FROM, GROOVE_TO = at(SC["parse"]), at(CUE["collapse"])

# The arrangement: (from second, chord set, energy). 0 held breath, 1 half time, 2 full, 3 peak.
# Two minutes of one loop would tire the ear, so the energy follows what the viewer has to read.
ARRANGEMENT = [
    (GROOVE_FROM, "A", 1),                          # reading the code: leave room
    (at(SC["graph"]), "A", 2),
    (at(CUE["snips"][0]) - 1.0, "A", 0),            # the drums fall away while the circle is cut
    (at(CUE["gone"]), "A", 2),
    (at(SC["refactor"]), "B", 1),
    (at(SC["meaning"]), "B", 1),
    (at(CUE["callouts"][0]), "B", 2),
    (at(SC["tests"]), "A", 2),
    (at(SC["history"]), "A", 2),
    (at(CUE["scoreRing"]), "A", 0),                 # and again while the score forms
    (at(CUE["scoreHit"]), "A", 2),
    (at(SC["trust"]), "B", 1),
    (at(SC["bento"]), "A", 3),
]


def section(t):
    return next((c, e) for start, c, e in reversed(ARRANGEMENT) if t >= start - 1e-6)


def hit(sound, frame, gain, pan=0.0, send=0.0, bus=None):
    """One sound on a picture cue, optionally with a share into the reverb."""
    (bus or fx).add(sound, at(frame), gain, pan)
    if send:
        space.add(sound, at(frame), send)


# ---- night: drone, heartbeat, pings, tension
drone_end = at(CUE["implode"]) + .1
pads.add(pad([38, 45, 50], drone_end, 520, attack=2.0, release=.35), 0, .8)
pads.add(pad([62, 65, 69], drone_end - 3.0, 1100, attack=2.4, release=.3), 3.0, .35)
for i, t in enumerate(np.arange(.1, at(CUE["question"]), 1.0)):
    drums.add(kick(), t, .36 + .025 * i)
    drums.add(kick(), t + .19, .19 + .016 * i)
# the counts: ticks that follow the numbers
for first, last in ((14, 134), (CUE["tangle"] + 8, CUE["tangle"] + 72)):
    a, b = at(first), at(last)
    t, step = a, .035
    while t < b - .05:
        fx.add(tick(2200 + 1800 * (t - a) / (b - a)), t, .15, rng.uniform(-.4, .4))
        t += step * (1 + 3.0 * ((t - a) / (b - a)) ** 2)
for frame, m in ((8, 74), (CUE["tangle"], 81), (CUE["tangle"] + 74, 77)):
    hit(bell(m), frame, .34, send=.4, bus=keys)
fx.add(whoosh(.9, 120, 3000), at(CUE["tangle"]) - .3, .8)
fx.add(riser(2.6), at(CUE["implode"]) - 2.4, .5)
hit(impact(1.6, 44), CUE["question"], .55, send=.3)
suck = riser(at(CUE["flash"]) - at(CUE["implode"]), 12000)
fx.add(suck, at(CUE["implode"]), .8)

# ---- the reveal
flash = at(CUE["flash"])
fx.add(impact(3.2, 36), flash, .95)
space.add(impact(1.5, 50), flash, .5)
pads.add(pad([41, 53, 57, 60, 64, 69], GROOVE_FROM - flash + .3, 2600, attack=.02, release=1.0), flash, 1.0)
for i, m in enumerate((77, 81, 84, 88, 93)):
    keys.add(bell(m), flash + .06 * i, .3, -.5 + .25 * i)
    space.add(bell(m), flash + .06 * i, .35)
word = at(CUE["wordmark"])
for i, m in enumerate((72, 76, 79, 84)):
    keys.add(bell(m, 1.8), word + .09 * i, .26, .4 - .25 * i)
    space.add(bell(m, 1.8), word + .09 * i, .3)
for i, m in enumerate((65, 69, 72, 76, 77, 81)):          # a soft figure while the line is read
    hit(pluck(m, .5), CUE["wordmark"] + 60 + i * 15, .2, -.5 + .2 * i, .25, keys)
fx.add(riser(1.6), GROOVE_FROM - 1.6, .45)

# ---- the groove
ORDERS = {"A": (0, 2, 1, 3, 2, 0, 3, 1, 0, 2, 1, 3, 2, 3, 1, 2), "B": (0, 1, 2, 3, 1, 2, 3, 2, 0, 1, 3, 2, 1, 0, 2, 3)}
t = GROOVE_FROM
n = 0
while t < GROOVE_TO - .01:
    chords, energy = section(t)
    bar_pos = t - GRID
    chord = CHORDS[chords][int(bar_pos // BAR) % 4]
    step = int(round((bar_pos % BAR) / (beat / 4))) % 16
    if energy >= 2 and step % 4 == 0:
        drums.add(kick(), t, .8)
    if energy == 1 and step in (0, 10):
        drums.add(kick(), t, .66)
    if energy == 0 and step == 0:
        drums.add(kick(), t, .5)
    if (energy >= 2 and step in (4, 12)) or (energy == 1 and step == 8):
        drums.add(clap(), t, .52 if energy >= 2 else .32)
        space.add(clap(), t, .12)
    if step % 2 == 0:
        drums.add(hat(), t, (.32 if step % 4 == 2 else .15) * (1, .75, 1, 1.1)[energy] * (.55 if energy == 0 else 1), .25)
    elif energy == 3 or (energy == 2 and t > at(SC["tests"])):
        drums.add(hat(.05), t, .11, -.3)
    if step == 14 and energy >= 2:
        drums.add(hat(.25, True), t, .18, .2)
    # bass
    low = chord[0] - 12 if chord[0] > 36 else chord[0]
    if energy >= 2 and step % 2 == 0:
        note = low + (12 if step in (6, 14) else 0)
        d = .21
        bass.add((np.sin(2 * np.pi * hz(note) * time(d)) + .35 * saw(hz(note), d, 420)) * env(d, .004, .05), t, .48 if step % 4 == 2 else .29)
    if energy == 1 and step in (0, 6, 10):
        d = .42
        bass.add((np.sin(2 * np.pi * hz(low) * time(d)) + .2 * saw(hz(low), d, 340)) * env(d, .008, .12), t, .4)
    if energy == 0 and step == 0:
        d = 1.9
        bass.add(np.sin(2 * np.pi * hz(low) * time(d)) * env(d, .2, .4), t, .34)
    # arpeggio: eighths, sixteenths at the peak
    if (step % 2 == 0 or energy == 3) and energy > 0:
        m = chord[2][ORDERS[chords][step]] + (12 if step in (6, 11) and energy >= 2 else 0)
        sound = pluck(m, .32, 2600 if energy == 1 else 3400)
        level = (0, .13, .18, .2)[energy] * (1.0 if step % 4 == 0 else .72)
        keys.add(sound, t, level, .55 * np.sin(n * .7))
        keys.add(sound, t + .375, level * .32, -.6 * np.sin(n * .7))
        space.add(sound, t, level * .35)
    if step == 0:
        pads.add(pad(chord[1], BAR + .15, (900, 1500, 2300, 2800)[energy], attack=.08, release=.25), t, (.75, .62, .5, .55)[energy])
    t += beat / 4
    n += 1

# ---- scene changes
for name, (start, _) in SCENES.items():
    if name in ("hook", "reveal", "end"):
        continue
    fx.add(whoosh(.55, 250, 6500), at(start) - .3, .4, rng.uniform(-.3, .3))

# parsing: the tree grows, the languages arrive
for i in range(10):
    hit(tick(1300 + 120 * i, .06), SC["parse"] + 48 + i * 13, .2, .3)
for i in range(18):
    hit(pluck(77 + (0, 2, 4, 7, 9)[i % 5] + 12 * (i // 10), .18), CUE["chips"] + i * 6, .12, -.7 + i / 13, bus=keys)
hit(bell(84, 1.0), SC["parse"] + 218, .22, bus=keys)
# the wiring
for i in range(16):
    hit(tick(2000 + 90 * i, .025), SC["graph"] + 22 + i * 6, .13, rng.uniform(-.6, .6))
for i in range(7):
    hit(tick(1500 + 160 * i, .05), CUE["labels"] + i * 14, .3, -.3 + i / 8)
# circles: red, one ring, a run of snips, release
hit(impact(.7, 62), SC["cycles"] + 8, .35)
fx.add(whoosh(.8, 200, 6000), at(SC["cycles"] + 66), .55)
fx.add(riser(1.4), at(CUE["snips"][0]) - 1.4, .5)
for i, frame in enumerate(CUE["snips"]):
    last = i == len(CUE["snips"]) - 1
    hit(snip(), frame, .95 if last else .52 + .04 * i, (-1) ** i * .45, .3 if last else .1)
    hit(bell(72 + (0, 2, 4, 7, 9)[i % 5] + 12 * (i // 5), 1.2 if last else .45), frame, .18, bus=keys)
fx.add(whoosh(.7, 200, 9000), at(CUE["dag"]) - .1, .7)
hit(impact(2.4, 40), CUE["gone"], .8)
for i, m in enumerate((72, 76, 79, 84, 88)):
    keys.add(bell(m), at(CUE["gone"]) + .05 * i, .3, -.4 + .2 * i)
    space.add(bell(m), at(CUE["gone"]) + .05 * i, .4)
# folders against clusters
for i, m in enumerate((65, 69, 72)):
    hit(pluck(m, .4), SC["folders"] + 54 + i * 9, .24, bus=keys)
fx.add(whoosh(1.2, 150, 4000), at(CUE["folderMorph"]) - .1, .65)
for i, m in enumerate((72, 76, 79, 84)):
    hit(pluck(m, .4), CUE["folderMorph"] + 44 + i * 9, .24, bus=keys)
hit(bell(81, 1.2), CUE["folderMorph"] + 128, .26, send=.3, bus=keys)
# blast radius: each hop lands lower and wider
for i, frame in enumerate(CUE["hops"]):
    d = .7
    tt = time(d)
    tom = np.sin(2 * np.pi * np.cumsum((150 - 18 * i) * (1 + .6 * np.exp(-tt * 20))) / SR) * np.exp(-tt * 7)
    hit(tom, frame, .75 - .06 * i, (-1) ** i * .2 * i, .35)
    hit(bell(81 - 2 * i, .9), frame, .17, bus=keys)
hit(bell(69, 1.4), CUE["hops"][-1] + 34, .24, send=.25, bus=keys)
# the project's rules, and the broken one
for i in range(12):
    hit(tick(2600 + 90 * i, .03), CUE["ruleChips"] + i * 7, .2)
hit(bell(79, 1.2), SC["rules"] + 138, .24, bus=keys)
fx.add(whoosh(.65, 600, 8000), at(CUE["blocked"]) - .62, .5)
hit(buzz(), CUE["blocked"], .8)
hit(impact(.9, 55), CUE["blocked"], .45)
hit(tick(1200, .09), CUE["blocked"] + 20, .5)
fx.add(whoosh(.5, 400, 6000), at(CUE["blocked"] + 48) - .1, .35)
# copies merging
for i in range(3):
    hit(whoosh(.35, 600, 5000), SC["clones"] + 4 + i * 12, .22, -.3 + .3 * i)
for i in range(10):
    hit(tick(3000 + 80 * i, .02), SC["clones"] + 46 + i * 6, .12)
hit(bell(76, .9), SC["clones"] + 134, .2, bus=keys)
fx.add(whoosh(.6, 300, 7000), at(CUE["merge"]) - .3, .6)
hit(impact(.9, 60), CUE["merge"] + 22, .45)
hit(bell(84, 1.2), CUE["merge"] + 22, .3, bus=keys)
# the refactor
for i, frame in enumerate(CUE["lift"]):
    hit(tick(1700 + 300 * i, .07), frame - 40, .4)
    fx.add(whoosh(.55, 500, 9000), at(frame) - .05, .65, .5)
    hit(pluck(72 + 5 * i, .5), frame + 30, .35, bus=keys)
for i, m in enumerate((76, 83, 88)):
    keys.add(bell(m), at(CUE["pass"]) + .07 * i, .36)
    space.add(bell(m), at(CUE["pass"]) + .07 * i, .4)
# the meaning map
fx.add(whoosh(1.4, 120, 8000), at(CUE["morph"]) - .45, .85)
for i in range(14):
    hit(tick(1800 + 130 * i, .06), CUE["topics"] + i * 6, .2, -.6 + i / 11)
for i, frame in enumerate(CUE["callouts"]):
    hit(impact(.5, 70), frame, .3)
    hit(bell((76, 79, 83, 86)[i], 1.4), frame, .28, send=.25, bus=keys)
# the test wave
for i in range(16):
    keys.add(pluck(65 + (0, 4, 7, 11, 12)[i % 5] + 12 * (i // 5), .3), at(CUE["wave"]) + i * .055, .17, -.7 + i / 11)
hit(buzz(), CUE["wave"] + 4, .26)
fx.add(whoosh(.5, 400, 6000), at(CUE["wave"] + 80) - .1, .35)
hit(bell(81, 1.2), CUE["wave"] + 120, .25, bus=keys)
for i, frame in enumerate((CUE["wave"] + 176, CUE["wave"] + 198)):
    hit(tick(2100 + 300 * i, .06), frame, .4)
# history
hit(impact(1.1, 48), CUE["hot"], .5)
fx.add(whoosh(.8, 200, 5000), at(CUE["links"]) - .3, .6)
for i in range(18):
    hit(tick(3400 + 60 * i, .025), CUE["links"] + 24 + i * 4, .14, rng.uniform(-.7, .7))
hit(bell(79, 1.2), CUE["links"] + 96, .24, bus=keys)
for i in range(3):
    hit(tick(1800 + 260 * i, .05), CUE["links"] + 176 + i * 14, .36)
# the score
for i in range(15):
    hit(pluck(60 + [0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24][i], .3), SC["score"] + 16 + i * 8, .22, -.5 + i / 14, bus=keys)
fx.add(riser(at(CUE["scoreHit"]) - at(CUE["scoreRing"]), 12000), at(CUE["scoreRing"]), .75)
hit(impact(2.8, 36), CUE["scoreHit"], 1.0, send=.3)
for i, m in enumerate((65, 72, 76, 81, 88)):
    keys.add(bell(m), at(CUE["scoreHit"]) + .025 * i, .34)
    space.add(bell(m), at(CUE["scoreHit"]) + .025 * i, .4)
fx.add(whoosh(.7, 200, 6000), at(CUE["ranks"][0]) - .75, .5)
for i, frame in enumerate(CUE["ranks"]):
    hit(tick(1900 + 220 * i, .07), frame, .45)
    hit(pluck(72 + 2 * i, .35), frame, .22, bus=keys)
# tokens
for i in range(2):
    hit(whoosh(.5, 300 + 400 * i, 5000), CUE["tokens"] - 14 + i * 52, .35)
hit(impact(1.4, 40), CUE["ratio"], .65)
hit(bell(84, 1.6), CUE["ratio"], .3, send=.3, bus=keys)
for i, frame in enumerate(CUE["trustChips"]):
    hit(tick(2000 + 240 * i, .06), frame, .4)
# the wall: a marimba cascade, one note per tile
scale = [65, 67, 69, 72, 74, 77, 79, 81, 84, 86, 89, 91]
for i in range(24):
    hit(pluck(scale[i % 12] + (12 if i >= 12 else 0), .35), CUE["tiles"] + 20 + i * 5, .24, np.sin(i * 1.9) * .7, .14, keys)
# collapse and the last chord
fx.add(riser(at(CUE["final"]) - at(CUE["collapse"]), 12000), at(CUE["collapse"]), .75)
final = at(CUE["final"])
fx.add(impact(2.8, 34), final, .95)
pads.add(pad([41, 53, 57, 60, 64, 67, 72], LENGTH - final, 2400, attack=.01, release=2.0), final, 1.15)
for i, m in enumerate((77, 81, 84, 89)):
    keys.add(bell(m, 3.0), final + .07 * i, .32, -.45 + .3 * i)
    space.add(bell(m, 3.0), final + .07 * i, .45)

# ------------------------------------------------------------------ mix
# pump the sustained parts against the kick
duck = np.ones(N)
t = GROOVE_FROM
while t < GROOVE_TO:
    if section(t)[1] >= 2:
        i = int(t * SR)
        k = np.arange(min(int(.34 * SR), N - i)) / SR
        duck[i:i + len(k)] = np.minimum(duck[i:i + len(k)], 1 - .6 * np.exp(-k * 11))
    t += beat
pads.x *= duck[:, None]
bass.x *= (0.35 + 0.65 * duck)[:, None]


def convolve(x, ir):
    size = 1 << int(np.ceil(np.log2(len(x) + len(ir))))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:len(x)]


tail = 2.4
ir_t = time(tail)
wet = np.zeros((N, 2))
send = space.x + pads.x * .18
for ch in range(2):
    ir = spectral(noise(tail), 350, 6500) * np.exp(-ir_t * 2.6) * env(tail, .012, .4)
    ir /= np.sqrt(np.sum(ir ** 2))
    wet[:, ch] = convolve(send[:, ch], ir)

mix = drums.x * .78 + bass.x * .62 + pads.x * .30 + keys.x * .62 + fx.x * .62 + wet * .30
for ch in range(2):
    mix[:, ch] = spectral(mix[:, ch], 28, 17000)
mix /= np.percentile(np.abs(mix), 99.6)
mix = np.tanh(mix * .92) * .71          # lands near -14 LUFS, what video platforms play at
fade = np.ones(N)
fade[:int(.05 * SR)] = np.linspace(0, 1, int(.05 * SR))
fade[-int(1.1 * SR):] = np.linspace(1, 0, int(1.1 * SR)) ** 1.4
mix *= fade[:, None]

out = HERE / "public/soundtrack.wav"
with wave.open(str(out), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
print(f"wrote {out} · {LENGTH:.1f} s · peak {np.abs(mix).max():.2f}")
