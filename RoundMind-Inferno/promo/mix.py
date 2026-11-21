"""Final audio: casters + music (ducked under the voice) + synthesized gunshots and transition whooshes."""
import json
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SR = 48000
TIMELINE = json.loads((HERE / 'timeline.json').read_text(encoding='utf-8'))
LENGTH = int(TIMELINE['duration'] * SR)
rng = np.random.default_rng(7)


def decode(path, channels):
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'f32le', '-ac', str(channels),
                                   '-ar', str(SR), '-'])
    return np.frombuffer(raw, np.float32).reshape(-1, channels).copy()


def place(track, clip, start):
    i = int(round(start * SR))
    n = min(len(clip), len(track) - i)
    if n > 0:
        track[i:i + n] += clip[:n]


def one_pole(signal, cutoff, high=False):
    a = np.exp(-2 * np.pi * cutoff / SR)
    out = np.empty_like(signal)
    state = np.zeros(signal.shape[1:])
    for i, x in enumerate(signal):
        state = (1 - a) * x + a * state
        out[i] = state
    return signal - out if high else out


# --- voice -------------------------------------------------------------------------------------------------
voice = np.zeros((LENGTH, 1), np.float32)
for line in json.loads((HERE / 'voice' / 'voice.json').read_text(encoding='utf-8')):
    clip = decode(HERE / 'voice' / line['file'], 1)
    place(voice, clip, line['start'])
# Presence: a little high-pass and a gentle compressor so the casters cut through like a broadcast.
voice = one_pole(voice, 90, high=True)
envelope = np.abs(voice[:, 0])
win = int(.01 * SR)
envelope = np.convolve(envelope, np.ones(win) / win, mode='same')
gain = np.minimum(1.0, (0.18 / np.maximum(envelope, 1e-6)) ** 0.45)
voice[:, 0] *= gain
voice *= 0.9 / max(1e-6, np.abs(voice).max())

# --- music, ducked under the voice ---------------------------------------------------------------------------
music = decode(HERE / 'music' / 'music.wav', 2)[:LENGTH]
if len(music) < LENGTH:
    music = np.vstack([music, np.zeros((LENGTH - len(music), 2), np.float32)])
active = np.convolve((np.abs(voice[:, 0]) > .02).astype(np.float32), np.ones(int(.25 * SR)), mode='same') > 0
duck = np.where(active, 0.42, 1.0).astype(np.float32)
# Smooth the ducking (fast attack, slower release).
smooth = np.empty_like(duck)
level = 1.0
for i, target in enumerate(duck):
    rate = 1 - np.exp(-1 / (0.03 * SR)) if target < level else 1 - np.exp(-1 / (0.35 * SR))
    level += (target - level) * rate
    smooth[i] = level
music *= smooth[:, None]

# --- sound effects -----------------------------------------------------------------------------------------
sfx = np.zeros((LENGTH, 2), np.float32)


def gunshot(awp=False):
    n = int((0.9 if awp else 0.55) * SR)
    t = np.arange(n) / SR
    crack = rng.standard_normal(n) * np.exp(-t / (0.012 if awp else 0.008))
    body = rng.standard_normal(n) * np.exp(-t / (0.09 if awp else 0.05)) * .35
    thump = np.sin(2 * np.pi * (70 if awp else 95) * t * (1 - t)) * np.exp(-t / (0.12 if awp else 0.07))
    tail = one_pole((rng.standard_normal(n) * np.exp(-t / (0.35 if awp else 0.22)))[:, None], 1800)[:, 0] * .5
    mono = crack + one_pole(body[:, None], 3000)[:, 0] + thump * .9 + tail
    mono /= np.abs(mono).max()
    return np.stack([mono * .95, mono], 1).astype(np.float32)


def whoosh(length=.55):
    n = int(length * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal((n, 2))
    sweep = np.sin(np.pi * t / length) ** 2
    out = one_pole(noise, 1200) * sweep[:, None]
    return (out / np.abs(out).max()).astype(np.float32)


for kill in TIMELINE['kills']:
    awp = kill['weapon'].upper() == 'AWP'
    place(sfx, gunshot(awp) * (0.5 if awp else 0.38), kill['t'] - 0.03)
for cut in (4.0, 9.0, 13.0, 17.0, 20.0, 26.0, 31.0, 36.0):
    place(sfx, whoosh() * .16, cut - .4)

mix = music * 0.9 + voice * 1.0 + sfx
fade = np.ones(LENGTH, np.float32)
fade[-int(.6 * SR):] = np.linspace(1, 0, int(.6 * SR))
mix *= fade[:, None]
mix /= max(1.0, np.abs(mix).max() / 0.95)
raw = HERE / 'audio_raw.wav'
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-',
                '-c:a', 'pcm_s24le', str(raw)], input=mix.astype(np.float32).tobytes(), check=True)
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(raw), '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11',
                '-ar', str(SR), '-c:a', 'pcm_s24le', str(HERE / 'audio.wav')], check=True)
print('audio.wav written')
