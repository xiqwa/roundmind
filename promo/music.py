# -*- coding: utf-8 -*-
"""RoundMind 宣传片配乐 —— 纯 numpy/scipy 代码合成，可重复运行。
120 BPM / E 小调 / 56.000 s / 48 kHz 立体声 24bit。
用法:  python music.py          -> music.wav, music_nolead.wav, beats.json 并打印自检
"""
import json, os, sys
import numpy as np
from scipy import signal
from scipy.ndimage import minimum_filter1d, maximum_filter1d, uniform_filter1d
import soundfile as sf
import pyloudnorm as pyln

SR = 48000
BPM = 120
BEAT = 60.0 / BPM          # 0.5 s
S16 = BEAT / 4             # 0.125 s
BAR = BEAT * 4             # 2 s
DUR = 56.0
N = int(round(SR * DUR))
HERE = os.path.dirname(os.path.abspath(__file__))
TARGET_LUFS = -13.0
CEIL_DB = -1.2             # 采样峰值天花板，给 true peak 留余量

SECTIONS = [
    ("intro_hook", 0.0, 8.0), ("groove_A1", 8.0, 16.0), ("groove_A2", 16.0, 24.0),
    ("groove_B", 24.0, 32.0), ("push", 32.0, 38.0), ("vacuum", 38.0, 40.0),
    ("big_drop", 40.0, 50.0), ("outro", 50.0, 56.0),
]

# ---------------------------------------------------------------- 基础工具
def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)

def tarr(dur):
    return np.arange(int(round(dur * SR))) / SR

def lp(x, fc, order=2):
    return signal.sosfilt(signal.butter(order, fc, "low", fs=SR, output="sos"), x, axis=0)

def hp(x, fc, order=2):
    return signal.sosfilt(signal.butter(order, fc, "high", fs=SR, output="sos"), x, axis=0)

def bp(x, f1, f2, order=2):
    return signal.sosfilt(signal.butter(order, [f1, f2], "band", fs=SR, output="sos"), x, axis=0)

def noise(n, seed):
    return np.random.default_rng(seed).uniform(-1, 1, n)

def saw(f, n, ph=0.0):
    """polyBLEP 锯齿波"""
    dt = f / SR
    p = (np.arange(n) * dt + ph) % 1.0
    y = 2 * p - 1
    m = p < dt
    tt = p[m] / dt
    y[m] -= tt + tt - tt * tt - 1
    m = p > 1 - dt
    tt = (p[m] - 1) / dt
    y[m] -= tt * tt + tt + tt + 1
    return y

def square(f, n, ph=0.0, pw=0.5):
    return saw(f, n, ph) - saw(f, n, ph + pw)

def supersaw(f, n, spread=1.0, seed=0):
    cents = np.array([-14, -7, 0, 7, 14]) * spread
    pans = [-0.8, 0.5, 0.0, -0.5, 0.8]
    r = np.random.default_rng(seed + int(f * 10))
    out = np.zeros((n, 2))
    for c, pn in zip(cents, pans):
        s = saw(f * 2 ** (c / 1200), n, r.uniform())
        a = (pn + 1) * np.pi / 4
        out[:, 0] += s * np.cos(a)
        out[:, 1] += s * np.sin(a)
    return out / 2.2

def env_ar(n, a=0.003, r=0.02):
    e = np.ones(n)
    na, nr = max(1, int(a * SR)), max(1, int(r * SR))
    na, nr = min(na, n), min(nr, n)
    e[:na] *= np.linspace(0, 1, na)
    e[-nr:] *= np.linspace(1, 0, nr)
    return e

class Bus:
    def __init__(self):
        self.b = np.zeros((N, 2))

    def add(self, sig, t, gain=1.0, pan=0.0):
        i = int(round(t * SR))
        if i >= N or i < 0:
            return
        n = min(len(sig), N - i)
        if sig.ndim == 1:
            a = (pan + 1) * np.pi / 4
            self.b[i:i + n, 0] += sig[:n] * gain * np.cos(a) * 1.4142
            self.b[i:i + n, 1] += sig[:n] * gain * np.sin(a) * 1.4142
        else:
            self.b[i:i + n] += sig[:n] * gain

# ---------------------------------------------------------------- 鼓
def mk_kick():
    t = tarr(0.34)
    f = 46 + (175 - 46) * np.exp(-t / 0.032)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.15)
    body = np.tanh(2.4 * body) * 0.95
    # 高频“咔”：2–5 kHz 噪声瞬态 + 3.2 kHz 短正弦
    click = bp(noise(len(t), 1), 2000, 5000) * np.exp(-t / 0.005) * 1.6
    click += np.sin(2 * np.pi * 3200 * t) * np.exp(-t / 0.0025) * 0.7
    return (body + click) * env_ar(len(t), 0.0002, 0.03)

def mk_snare():
    t = tarr(0.26)
    tone = (np.sin(2 * np.pi * 190 * t) + 0.5 * np.sin(2 * np.pi * 335 * t)) * np.exp(-t / 0.055)
    nz = bp(noise(len(t), 2), 1400, 9500) * np.exp(-t / 0.10) * 1.5
    return np.tanh(1.6 * (tone * 0.8 + nz)) * env_ar(len(t), 0.0003, 0.02)

def mk_clap():
    t = tarr(0.30)
    e = np.zeros(len(t))
    for d in (0.0, 0.011, 0.022):
        m = t >= d
        e[m] += np.exp(-(t[m] - d) / 0.006)
    m = t >= 0.03
    e[m] += 0.8 * np.exp(-(t[m] - 0.03) / 0.085)
    return np.tanh(2.5 * bp(noise(len(t), 3), 900, 3800) * e) * env_ar(len(t), 0.0003, 0.02)

def mk_hat(decay, dur, seed):
    t = tarr(dur)
    return hp(noise(len(t), seed), 7000, 4) * np.exp(-t / decay) * env_ar(len(t), 0.0003, 0.01)

def mk_crash(dur=2.6, decay=0.75, seed=9):
    t = tarr(dur)
    a = hp(noise(len(t), seed), 3500, 2) * np.exp(-t / decay)
    b = hp(noise(len(t), seed + 1), 3500, 2) * np.exp(-t / decay)
    return np.stack([a, b], 1) * env_ar(len(t), 0.001, 0.2)[:, None]

def mk_impact(size=1.0):
    t = tarr(2.2)
    f = 34 + (120 - 34) * np.exp(-t / 0.09)
    sub = np.tanh(3.0 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / (0.55 * size)))
    boom = lp(noise(len(t), 11), 2400) * np.exp(-t / (0.22 * size)) * 1.6
    n = len(t)
    braam = supersaw(midi(40), n, 1.4, 3) + 0.8 * supersaw(midi(52), n, 1.4, 4) \
        + 0.5 * supersaw(midi(59), n, 1.4, 5)
    braam = np.tanh(2.2 * lp(braam, 2200)) * np.exp(-t / (0.5 * size))[:, None]
    click = bp(noise(n, 12), 2000, 6000) * np.exp(-t / 0.006) * 1.8
    mono = sub * 0.9 + boom + click
    out = braam * 0.75 + mono[:, None]
    return out * env_ar(n, 0.0002, 0.3)[:, None]

# ---------------------------------------------------------------- 音色
_cache = {}

def bass_note(f, dur, drive=4.5, bright=1.0):
    key = ("bass", round(f, 3), round(dur, 4), drive, bright)
    if key not in _cache:
        n = int(dur * SR)
        t = np.arange(n) / SR
        x = saw(f, n) + 0.55 * saw(2 * f * 1.004, n, 0.3) + 0.5 * square(f, n, 0.1)
        y = lp(x, 700) + bright * bp(x, 500, 3500) * (0.35 + 1.6 * np.exp(-t / 0.05))
        y = np.tanh(drive * 0.5 * y)                      # 过饱和失真 -> 200 Hz 以上谐波
        y = hp(y, 35) + 0.5 * np.sin(2 * np.pi * f * t)
        _cache[key] = y * env_ar(n, 0.002, 0.012)
    return _cache[key]

def chord_stab(notes, dur, cutoff=3200):
    key = ("chord", tuple(notes), round(dur, 4), cutoff)
    if key not in _cache:
        n = int(dur * SR)
        y = np.zeros((n, 2))
        for i, m in enumerate(notes):
            y += supersaw(midi(m), n, 1.0, i)             # 130–260 Hz 和弦本体
            y += 0.35 * supersaw(midi(m + 12), n, 1.2, i + 7)
        y = np.tanh(1.3 * lp(y, cutoff) / 1.6)
        _cache[key] = y * env_ar(n, 0.004, 0.03)[:, None]
    return _cache[key]

def lead_note(f, dur, kind="saw"):
    key = ("lead", kind, round(f, 3), round(dur, 4))
    if key not in _cache:
        n = int(dur * SR)
        t = np.arange(n) / SR
        if kind == "saw":
            y = supersaw(f, n, 1.1, 21) + 0.45 * supersaw(f / 2, n, 0.8, 22)
            y += 0.3 * square(f, n, 0.2, 0.35)[:, None]
            y = lp(y, 7000)
        else:
            s = square(f, n, 0.0, 0.3) + 0.4 * saw(f * 1.005, n, 0.4)
            y = lp(np.stack([s, s], 1) * 0.7, 4500)
        e = env_ar(n, 0.004, 0.035) * (0.75 + 0.25 * np.exp(-t / 0.12))
        _cache[key] = y * e[:, None]
    return _cache[key]

def pluck(f, kind="sq"):
    key = ("pluck", kind, round(f, 3))
    if key not in _cache:
        n = int(0.16 * SR)
        t = np.arange(n) / SR
        x = square(f, n, 0.0, 0.4) if kind == "sq" else saw(f, n) + 0.6 * saw(f * 1.007, n, 0.5)
        y = lp(x, 2500) * np.exp(-t / 0.10) + hp(lp(x, 9000), 2500) * np.exp(-t / 0.035)
        _cache[key] = y * env_ar(n, 0.001, 0.02)
    return _cache[key]

def piano(m, dur=1.2, vel=1.0):
    key = ("piano", m, round(dur, 3))
    if key not in _cache:
        f = midi(m)
        n = int(dur * SR)
        t = np.arange(n) / SR
        y = np.zeros(n)
        for k in range(1, 13):
            fk = f * k * np.sqrt(1 + 0.0004 * k * k)
            if fk > 16000:
                break
            y += np.sin(2 * np.pi * fk * t + 0.3 * k) / k ** 1.05 * np.exp(-t * (1.6 + 0.75 * k))
        y += 0.25 * np.sin(2 * np.pi * f * 1.003 * t) * np.exp(-t * 1.2)
        y += bp(noise(n, 31), 1500, 6000) * np.exp(-t / 0.004) * 0.25   # 琴槌
        _cache[key] = y * env_ar(n, 0.002, 0.05)
    return _cache[key] * vel

def riser(dur, f0=400, f1=9000, seed=40):
    """噪声扫频（时变状态变量带通）+ 上行锯齿"""
    n = int(dur * SR)
    x = noise(n, seed)
    fc = f0 * (f1 / f0) ** (np.arange(n) / n)
    fcoef = 2 * np.sin(np.pi * fc / SR)
    q = 0.35
    out = np.empty(n)
    lo = bd = 0.0
    xs, fs_ = x.tolist(), fcoef.tolist()
    for i in range(n):
        f = fs_[i]
        lo += f * bd
        hi = xs[i] - lo - q * bd
        bd += f * hi
        out[i] = bd
    t = np.arange(n) / SR
    u = t / dur
    ph = 2 * np.pi * np.cumsum(midi(52) * 2 ** (u * 2)) / SR       # 两个八度上行
    tone = np.sign(np.sin(ph)) * 0.5 + np.sin(ph) * 0.5
    trem = 0.6 + 0.4 * np.sign(np.sin(2 * np.pi * np.cumsum(8 + 24 * u) / SR))
    y = out * 0.9 * (0.35 + 0.65 * u ** 1.3) + lp(tone * trem, 6000) * 0.28 * (0.3 + 0.7 * u)
    return y * env_ar(n, 0.02, 0.004)

def reverb_ir(dur=1.9, decay=0.45, seed=50):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ir = np.stack([noise(n, seed), noise(n, seed + 1)], 1) * np.exp(-t / decay)[:, None]
    ir = hp(ir, 350)
    ir[: int(0.012 * SR)] *= 0.0
    return ir / np.sqrt((ir ** 2).sum(0)).mean()

def convolve(bus, ir):
    out = np.zeros_like(bus)
    for c in range(2):
        out[:, c] = signal.fftconvolve(bus[:, c], ir[:, c])[:N]
    return out

def echo(bus, delay, fb=0.38, taps=3):
    out = np.zeros_like(bus)
    d = int(delay * SR)
    for k in range(1, taps + 1):
        g = fb ** k
        sh = np.zeros_like(bus)
        sh[k * d:] = bus[: N - k * d]
        out += (sh[:, ::-1] if k % 2 else sh) * g
    return out

# ---------------------------------------------------------------- 编曲数据
E, C, G, D, Am, B = "Em", "C", "G", "D", "Am", "B"
CH = {  # bass 根音, 和弦（130–260 Hz 区间内的三和弦排列）, 琶音音
    "Em": (40, [52, 55, 59], [64, 67, 71, 76]),
    "C":  (36, [48, 52, 55], [64, 67, 72, 76]),
    "G":  (43, [50, 55, 59], [62, 67, 71, 74]),
    "D":  (38, [50, 54, 57], [62, 66, 69, 74]),
    "Am": (45, [48, 52, 57], [64, 69, 72, 76]),
    "B":  (35, [51, 54, 59], [63, 66, 71, 75]),
}
BARS = [E, E, C, B,                 # 0–8   前奏
        E, C, G, D, E, C, G, D,     # 8–24  律动 A
        Am, C, D, B,                # 24–32 律动 B
        E, G, B,                    # 32–38 推进
        None,                       # 38–40 真空
        E, C, G, D, "CD",           # 40–50 大 Drop
        E, E, E]                    # 50–56 结尾
PROGRESSION = "前奏 Em Em C B | A: Em C G D ×2 | B: Am C D B | 推进 Em G B | 真空 | Drop: Em C G D (C→D) | 结尾 Em"

# 主旋律动机（16 分音符位置, midi, 时值16分）
M1 = [(0, 76, 3), (3, 79, 3), (6, 83, 4), (10, 81, 2), (12, 79, 2), (14, 78, 2)]   # Em
M2 = [(0, 79, 3), (3, 76, 3), (6, 79, 4), (10, 78, 2), (12, 76, 2), (14, 74, 2)]   # C
M3 = [(0, 83, 3), (3, 79, 3), (6, 86, 4), (10, 83, 2), (12, 81, 2), (14, 79, 2)]   # G
M4 = [(0, 81, 3), (3, 78, 3), (6, 81, 4), (10, 83, 2), (12, 81, 2), (14, 78, 2)]   # D
M5 = [(0, 79, 3), (3, 76, 3), (6, 79, 2), (8, 81, 3), (11, 78, 3), (14, 86, 2)]    # C→D
ARP_IDX = [0, 2, 1, 3, 2, 1, 3, 2, 0, 2, 1, 3, 2, 3, 1, 2]
IMPACTS = [0.0, 2.0, 4.0, 8.0, 24.0, 40.0, 44.0, 48.0, 50.0, 54.0]

# ---------------------------------------------------------------- 渲染
def render(with_lead=True):
    drums, bass, chords, arp, lead, pno, fx = (Bus() for _ in range(7))
    KICK, SNARE, CLAP = mk_kick(), mk_snare(), mk_clap()
    HATS = [mk_hat(0.022, 0.09, 60 + i) for i in range(4)]
    OHAT = mk_hat(0.11, 0.24, 70)
    CRASH = mk_crash()
    IMP_BIG, IMP_SM = mk_impact(1.0), mk_impact(0.6)
    kick_times = []

    def kick(t, g=1.0):
        drums.add(KICK, t, g)
        kick_times.append((t, g))

    def hat(t, g, i=0, pan=0.25):
        drums.add(HATS[i % 4], t, g, pan)

    def snare_roll(t0, t1, g0=0.25, g1=0.8):
        """8分 -> 16分 -> 32分 滚奏，渐强"""
        span = t1 - t0
        t = t0
        while t < t1 - 1e-6:
            u = (t - t0) / span
            drums.add(SNARE, t, g0 + (g1 - g0) * u ** 1.2)
            t += 0.25 if u < 0.5 else (0.125 if u < 0.75 else 0.0625)

    def impact(t, big=True, g=1.0):
        fx.add(IMP_BIG if big else IMP_SM, t, g)
        kick_times.append((t, 1.0))

    # ---------- 前奏 0–8
    impact(0.0, True, 1.0)
    impact(2.0, False, 0.8)
    impact(4.0, False, 0.85)
    for b in range(4):
        root, _, arpn = CH[BARS[b]]
        t0 = b * BAR
        for s in range(16):
            t = t0 + s * S16
            # 脉冲贝斯：8 分为主，夹 16 分
            if s % 2 == 0 or s in (7, 15):
                bass.add(bass_note(midi(root), S16 * (1.5 if s % 2 == 0 else 0.8), 5.0, 1.2), t,
                         0.62 if s % 4 == 0 else 0.5)
            hat(t, 0.30 if s % 4 == 2 else (0.20 if s % 2 == 0 else 0.13), s, 0.3 if s % 2 else -0.2)
            # 紧张琶音（加 F#/C 小二度摩擦）
            tense = [arpn[0], arpn[2], arpn[1], arpn[2], arpn[0] + 14, arpn[2], arpn[1], arpn[2] + 1]
            arp.add(pluck(midi(tense[s % 8] + (12 if b >= 2 else 0)), "saw"), t, 0.42,
                    0.5 if s % 2 else -0.5)
        chords.add(chord_stab(CH[BARS[b]][1], BAR * 0.98, 1500 + 500 * b), t0, 0.30 + 0.05 * b)
        if b < 3:
            kick(t0 + 1.0, 0.8)
            kick(t0 + 1.75, 0.6)
    fx.add(riser(2.0, 400, 10000, 40), 6.0, 0.55)
    snare_roll(6.0, 8.0, 0.25, 0.7)
    for k in range(4):
        kick(6.0 + k * 0.5, 0.75)

    # ---------- 通用律动小节
    def groove_bar(b, level):
        """level: 1=A1, 2=A2, 3=B/推进, 4=大Drop"""
        name = BARS[b]
        t0 = b * BAR
        halves = [("C", 0, 8), ("D", 8, 16)] if name == "CD" else [(name, 0, 16)]
        for s in range(16):
            t = t0 + s * S16
            cname = [h[0] for h in halves if h[1] <= s < h[2]][0]
            root, tri, arpn = CH[cname]
            # 鼓
            if s % 4 == 0:
                kick(t, 1.0)
            if level >= 3 and s == 14 and b % 2 == 1:
                kick(t, 0.8)
            if level >= 4 and s == 11:
                kick(t, 0.6)
            if s in (4, 12):
                drums.add(CLAP, t, 0.60 if level < 4 else 0.72)
                drums.add(SNARE, t, 0.45 if level < 4 else 0.62)
            if level >= 3 and s == 15:
                drums.add(SNARE, t, 0.22)
            if s % 4 == 2:                                   # 反拍踩镲
                if level >= 2:
                    drums.add(OHAT, t, 0.30 if level < 4 else 0.36, 0.2)
                else:
                    hat(t, 0.36, s)
            elif level >= 2 or s % 2 == 1:
                hat(t, 0.16 if level < 3 else 0.21, s, -0.3 if s % 2 else 0.3)
            # 失真贝斯
            if level <= 2:
                pat = {2: 0, 3: 0, 6: 0, 7: 12, 10: 0, 11: 0, 14: 0, 15: 12 if b % 2 else 7}
            elif level == 3:
                pat = {1: 0, 2: 12, 3: 0, 5: 0, 6: 12, 7: 0, 9: 0, 10: 12, 11: 7, 13: 0, 14: 12, 15: 10}
            else:
                pat = {1: 0, 2: 0, 3: 12, 5: 0, 6: 0, 7: 12, 9: 0, 10: 12, 11: 0, 13: 0, 14: 12, 15: 7}
            if s in pat:
                bass.add(bass_note(midi(root + pat[s]), S16 * 0.92, 5.0 if level < 4 else 6.0,
                                   1.0 if level < 3 else 1.4), t, 0.60)
            elif s % 4 == 0:
                bass.add(bass_note(midi(root), S16 * 0.9, 5.0, 0.8), t, 0.40)
            # 琶音
            octv = 12 if level >= 3 else 0
            arp.add(pluck(midi(arpn[ARP_IDX[s]] + octv), "saw" if level != 3 else "sq"), t,
                    0.30 if level < 4 else 0.22, 0.6 if s % 2 else -0.6)
            # 和弦切分
            if s in ((0, 3, 6, 10, 12) if level < 4 else (0, 3, 6, 8, 11, 14)):
                chords.add(chord_stab(tri, S16 * (2.4 if level < 4 else 2.0),
                                      2600 + 500 * level), t, 0.42 if level < 4 else 0.44)
            # 钢琴切分点缀（大 Drop）
            if level == 4 and s in (3, 6, 11, 14):
                for i, m in enumerate(tri):
                    pno.add(piano(m + 12, 0.7), t, 0.20, -0.3 + 0.3 * i)
                pno.add(piano(root + 24, 0.7), t, 0.16, 0.0)

    def melody(b, motif, kind, g):
        if not with_lead:
            return
        t0 = b * BAR
        for s, m, ln in motif:
            lead.add(lead_note(midi(m), ln * S16 * 0.94, kind), t0 + s * S16, g)

    # ---------- 小 Drop 8–24
    impact(8.0, False, 0.9)
    fx.add(CRASH, 8.0, 0.30)
    for b in range(4, 8):
        groove_bar(b, 1)
    fx.add(CRASH, 16.0, 0.22)
    for b in range(8, 12):
        groove_bar(b, 2)
    for b, mo in zip(range(8, 12), (M1, M2, M3, M4)):       # 16 s 起：主音动机层
        melody(b, mo[:3] if b % 2 == 0 else mo, "sq", 0.36)
    drums.add(SNARE, 23.75, 0.4)
    drums.add(SNARE, 23.875, 0.55)

    # ---------- 律动 B 24–32
    impact(24.0, False, 0.75)
    t = tarr(0.5)                                           # “闪光”白噪 whoosh，峰值在 24.0
    flash = hp(np.stack([noise(len(t), 80), noise(len(t), 81)], 1), 4000) \
        * (np.exp(-t / 0.12) + 0.3 * np.exp(-t / 0.4))[:, None]
    fx.add(flash, 24.0, 0.85)
    tp = tarr(0.30)
    pre = hp(np.stack([noise(len(tp), 82), noise(len(tp), 83)], 1), 3000) * ((tp / 0.30) ** 3)[:, None]
    fx.add(pre, 24.0 - 0.30, 0.45)
    for b in range(12, 16):
        groove_bar(b, 3)
    drums.add(SNARE, 31.75, 0.4)
    drums.add(SNARE, 31.875, 0.55)

    # ---------- 推进 32–38
    fx.add(CRASH, 32.0, 0.25)
    for b in range(16, 19):
        groove_bar(b, 3)
    melody(16, M1, "sq", 0.36)
    melody(17, M3, "sq", 0.36)
    fx.add(riser(2.0, 500, 11000, 41), 36.0, 0.45)
    snare_roll(36.0, 38.0, 0.3, 0.5)
    for k in range(8):                                      # 底鼓加密到 8 分
        kick(36.25 + k * 0.5, 0.8) if k < 4 else None
    for k in range(8):
        kick(37.0 + k * 0.125, 0.32)

    # ---------- 真空 38–40（只留高频尾巴）
    fx.add(CRASH, 38.0, 0.55)
    pno.add(piano(88, 1.8), 38.0, 0.35, 0.2)
    pno.add(piano(83, 1.8), 38.5, 0.25, -0.3)
    rv = mk_crash(1.0, 0.30, 90)[::-1]                      # 反向上升
    fx.add(rv, 39.985 - 1.0, 0.55)
    ti = tarr(0.485)                                        # 39.5–40 吸气
    inh = bp(np.stack([noise(len(ti), 91), noise(len(ti), 92)], 1), 2500, 11000) \
        * (np.exp((ti - 0.485) / 0.11))[:, None]
    fx.add(inh, 39.5, 0.9)

    # ---------- 大 Drop 40–50
    impact(40.0, True, 1.0)
    fx.add(CRASH, 40.0, 0.38)
    for b in range(20, 25):
        groove_bar(b, 4)
    for b, mo in zip(range(20, 25), (M1, M2, M3, M4, M5)):
        melody(b, mo, "saw", 0.46)
    for tt in (44.0, 48.0):
        impact(tt, False, 0.55)
        fx.add(CRASH, tt, 0.28)
    for tt, g in ((43.75, 0.5), (43.8125, 0.55), (43.875, 0.65), (43.9375, 0.7)):   # fill -> 44
        drums.add(SNARE, tt, g)
    for k in range(6):                                                            # fill -> 48
        drums.add(SNARE, 47.5 + k * 0.0833, 0.4 + 0.06 * k)
    snare_roll(49.5, 50.0, 0.45, 0.8)

    # ---------- 结尾 50–56
    impact(50.0, True, 1.0)
    fx.add(CRASH, 50.0, 0.40)
    root, tri, arpn = CH["Em"]
    n4 = int(4.0 * SR)
    tl = np.arange(n4) / SR
    longc = chord_stab(tri + [64], 4.0, 3800) * (0.55 + 0.45 * np.exp(-tl / 1.5))[:, None]
    chords.add(longc, 50.0, 0.46)
    for s in range(32):
        t = 50.0 + s * S16
        if s % 2 == 0:
            bass.add(bass_note(midi(root), S16 * 1.5, 5.0, 1.2), t, 0.56 if s % 4 == 0 else 0.46)
            hat(t, 0.24 if s % 4 == 2 else 0.17, s, 0.3)
        else:
            hat(t, 0.11, s, -0.3)
        arp.add(pluck(midi(arpn[ARP_IDX[s % 16]]), "saw"), t, 0.20, 0.6 if s % 2 else -0.6)
        if s % 8 == 0 and s > 0:
            kick(t, 0.9)                                    # 鼓减半
        elif s % 4 == 0:
            kick_times.append((t, 0.6))                     # 只留泵感
    drums.add(CLAP, 51.0, 0.4)
    drums.add(CLAP, 53.0, 0.4)
    # 钢琴动机（主旋律动机的回声）
    for tt, m, v in ((50.0, 76, 1.0), (50.375, 79, 0.9), (50.75, 83, 1.0), (51.25, 81, 0.8),
                     (51.5, 79, 0.9), (52.0, 76, 1.0), (52.375, 79, 0.9), (52.75, 86, 1.0),
                     (53.25, 83, 0.85), (53.5, 78, 0.9), (53.75, 79, 0.9)):
        pno.add(piano(m, 1.4, v), tt, 0.42, 0.15)
        pno.add(piano(m - 12, 1.4, v), tt, 0.24, -0.15)
    drums.add(SNARE, 53.75, 0.4)
    drums.add(SNARE, 53.875, 0.55)
    # 54.0 定格 stinger
    impact(54.0, True, 1.0)
    fx.add(CRASH, 54.0, 0.30)
    n2 = int(2.0 * SR)
    t2 = np.arange(n2) / SR
    chords.add(chord_stab(tri + [64, 71], 2.0, 4200) * np.exp(-t2 / 2.6)[:, None], 54.0, 0.6)
    bass.add(bass_note(midi(root), 1.9, 5.0, 1.2) * np.exp(-t2[: int(1.9 * SR)] / 2.2), 54.0, 0.6)
    for m in (40, 52, 64, 67, 71, 76):
        pno.add(piano(m, 2.0), 54.0, 0.36, (m - 60) / 40)
    if with_lead:
        lead.add(lead_note(midi(76), 1.2, "saw") * np.exp(-np.arange(int(1.2 * SR)) / SR / 0.5)[:, None],
                 54.0, 0.36)

    # ---------- 侧链泵感
    duck = np.ones(N)
    td = tarr(0.30)
    for t, g in kick_times:
        i = int(round(t * SR))
        n = min(len(td), N - i)
        if n > 0:
            duck[i:i + n] = np.minimum(duck[i:i + n], 1 - g * np.exp(-td[:n] / 0.085))

    def sc(depth):
        return (1 - depth * (1 - duck))[:, None]

    ir = reverb_ir()
    lead_wet = lead.b + echo(lead.b, 3 * S16) * 0.45
    send = lead_wet * 0.30 + pno.b * 0.40 + arp.b * 0.15 + fx.b * 0.10 + hp(drums.b, 600) * 0.06
    wet = convolve(send, ir)

    mix = (drums.b * 1.0
           + bass.b * sc(0.80) * 0.95
           + lp(chords.b, 6000) * sc(0.60) * 1.0
           + hp(arp.b, 250) * sc(0.30) * 1.0
           + hp(lead_wet, 200) * sc(0.20) * 1.0
           + hp(pno.b, 120) * sc(0.15) * 1.0
           + fx.b * 1.0
           + wet * 0.9)

    # 真空段：整轨切到 1.5 kHz 高通（抽掉鼓和低音），40.0 前 15 ms 留一口气
    tt = np.arange(N) / SR
    m = np.clip((tt - 38.0) / 0.004, 0, 1) * np.clip((40.0 - tt) / 0.0005, 0, 1)
    mix = mix * (1 - m[:, None]) + hp(mix, 1500, 4) * m[:, None] * 1.5
    g = np.ones(N)
    g *= 1 - np.clip((tt - 39.983) / 0.002, 0, 1) * (tt < 40.0)
    for cut in (8.0, 24.0, 50.0):                           # Drop 前 20 ms 轻微收口，让瞬态更干净
        g *= 1 - 0.75 * np.clip((tt - (cut - 0.022)) / 0.006, 0, 1) * (tt < cut)
    mix *= g[:, None]
    return hp(mix, 28)

# ---------------------------------------------------------------- 响度 / 母带
KB1, KA1 = [1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585]
KB2, KA2 = [1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621]

def kweight(x):
    return signal.lfilter(KB2, KA2, signal.lfilter(KB1, KA1, x, axis=0), axis=0)

def win_loudness(x, win=1.0, hop=1.0):
    k = kweight(x) ** 2
    cs = np.vstack([np.zeros((1, 2)), np.cumsum(k, 0)])
    w, h = int(win * SR), int(hop * SR)
    starts = np.arange(0, len(x) - w + 1, h)
    ms = (cs[starts + w] - cs[starts]).sum(1) / w
    return starts / SR, -0.691 + 10 * np.log10(np.maximum(ms, 1e-12))

def limiter(x, ceil_db):
    ceil = 10 ** (ceil_db / 20)
    look = int(0.003 * SR)
    up = np.abs(signal.resample_poly(x, 4, 1, axis=0)).max(1)
    up = maximum_filter1d(up, size=9, mode="nearest")[::4][: len(x)]
    pk = np.maximum(np.abs(x).max(1), up)
    need = np.minimum(1.0, ceil / np.maximum(pk, 1e-9))
    gmin = minimum_filter1d(need, size=2 * look + 1, mode="nearest")
    rel = int(0.06 * SR)                                    # 60 ms 释放
    gr = minimum_filter1d(gmin, size=rel, origin=(rel // 2) - 1, mode="nearest")
    gr = 0.5 * gmin + 0.5 * np.minimum(gmin, uniform_filter1d(gr, size=rel, mode="nearest"))
    gs = np.minimum(need, uniform_filter1d(gr, size=look + 1, mode="nearest"))
    return x * gs[:, None]

def true_peak_db(x):
    y = signal.resample_poly(x, 4, 1, axis=0)
    return 20 * np.log10(np.abs(y).max())

def leveler_gain(x, integ, tol=2.2, maxg=4.0):
    """慢速电平骑行：把偏离整体 ±tol LU 的秒拉回边界（真空段与收尾不动）"""
    ts, L = win_loudness(x, 1.0, 0.25)
    c = ts + 0.5
    gdb = np.where(L < integ - tol, integ - tol - L, np.where(L > integ + tol, integ + tol - L, 0.0))
    gdb = np.clip(gdb, -maxg, maxg)
    gdb[(c > 37.6) & (c < 40.4)] = 0.0
    gdb[c > 55.6] = 0.0
    gdb = uniform_filter1d(gdb, size=3, mode="nearest")
    g = np.interp(np.arange(len(x)) / SR, c, gdb)
    return 10 ** (g / 20)

def master(mix):
    meter = pyln.Meter(SR)
    x = mix / np.percentile(np.abs(mix), 99.9) * 0.9
    x = np.tanh(1.25 * x) / np.tanh(1.25)                   # 总线软削波，粘合
    x = lp(x, 19000, 8)                                     # 限带，压住采样间峰值
    for it in range(3):                                     # 电平骑行
        integ = meter.integrated_loudness(x)
        x = x * leveler_gain(x, integ)[:, None]
    ceil = CEIL_DB
    for it in range(8):
        y = x
        for _ in range(6):
            l = meter.integrated_loudness(y)
            y = limiter(y * 10 ** ((TARGET_LUFS - l) / 20), ceil)
        if true_peak_db(y) <= -1.0:
            break
        ceil -= 0.2
    # 最后 0.3 s 淡出到静音
    nf = int(0.3 * SR)
    y[-nf:] *= (np.cos(np.linspace(0, np.pi / 2, nf)) ** 2)[:, None]
    y[-1] = 0.0
    return y

# ---------------------------------------------------------------- 自检
def onset_offset_ms(x, t):
    """相对目标时刻的偏差：(2–8 kHz 带包络最陡上升点, 150 Hz 以上包络首次越过其后 50 ms 峰值一半的时刻)"""
    hb, wb = bp(x.mean(1), 2000, 8000), hp(x.mean(1), 150)
    i0, i1 = int((t - 0.06) * SR), int((t + 0.06) * SR)
    e = uniform_filter1d(np.abs(hb[i0:i1]), size=48, mode="nearest")      # 1 ms 包络
    d = e[96:] - e[:-96]
    lo, hi = int(0.02 * SR) - 48, int(0.10 * SR) - 48
    k = lo + int(np.argmax(d[lo:hi]))
    r1 = (i0 + k + 48) / SR * 1000 - t * 1000
    j0 = int((t - 0.015) * SR)
    e2 = uniform_filter1d(np.abs(wb[j0:int((t + 0.05) * SR)]), size=48, mode="nearest")
    r2 = (j0 + int(np.argmax(e2 >= 0.5 * e2.max()))) / SR * 1000 - t * 1000
    return r1, r2

def band_db(x, f1, f2, t0, t1):
    seg = x[int(t0 * SR):int(t1 * SR)].mean(1)
    f, p = signal.welch(seg, SR, nperseg=min(8192, len(seg)))
    m = (f >= f1) & (f < f2)
    return 10 * np.log10(p[m].sum() * (f[1] - f[0]) + 1e-20)

def report(path):
    x, sr = sf.read(path)
    meter = pyln.Meter(sr)
    print(f"\n===== 自检 {os.path.basename(path)} =====")
    print(f"采样率 {sr}  声道 {x.shape[1]}  采样数 {len(x)}  时长 {len(x) / sr:.6f} s")
    integ = meter.integrated_loudness(x)
    print(f"integrated = {integ:.2f} LUFS   true peak = {true_peak_db(x):.2f} dBTP   "
          f"sample peak = {20 * np.log10(np.abs(x).max()):.2f} dBFS")
    ts, L = win_loudness(x, 1.0, 1.0)
    print("逐秒响度（1 s 窗, K 加权 LUFS），每行 2 秒：")
    bad = []
    for i in range(0, 56, 2):
        flag = ""
        for j in (i, i + 1):
            if abs(L[j] - integ) > 3.0:
                flag += f"  <-- {j}s 偏差 {L[j] - integ:+.1f}"
                if not (38 <= j < 40):
                    bad.append(j)
        print(f"  {i:2d}-{i + 2:2d}s : {L[i]:6.1f}  {L[i + 1]:6.1f}{flag}")
    print("超出 ±3 LU 的秒（真空段除外）:", bad if bad else "无")
    _, m4 = win_loudness(x, 0.4, 0.1)
    print(f"momentary(400ms) 最大 {m4.max():.1f} / 非真空段最小 "
          f"{np.concatenate([m4[:375], m4[402:552]]).min():.1f} LUFS")
    print("分段响度：")
    for name, a, b in SECTIONS:
        seg = x[int(a * sr):int(b * sr)]
        k = kweight(seg) ** 2
        print(f"  {name:10s} {a:4.0f}-{b:4.0f}s : {-0.691 + 10 * np.log10(k.mean(0).sum()):6.1f} LUFS")
    print("切点瞬态偏差（2–8 kHz 带 / 150 Hz 以上越过半峰值, ms）：")
    for t in (8.0, 24.0, 40.0, 50.0, 54.0):
        a, b = onset_offset_ms(x, t)
        print(f"  {t:5.1f}s : {a:+.2f} / {b:+.2f}  {'OK' if abs(a) < 10 and abs(b) < 10 else 'FAIL'}")
    print("频谱能量（dBFS 带内功率）：")
    kc = band_db(x, 2000, 5000, 12.0, 12.012)
    kn = band_db(x, 2000, 5000, 12.2, 12.212)
    print(f"  底鼓 click 2–5 kHz：击中瞬间 12.000–12.012s = {kc:.1f} dB，两拍之间 12.200–12.212s = {kn:.1f} dB")
    for a, b in ((8, 24), (40, 50)):
        print(f"  {a}-{b}s  130–260 Hz 和弦带 = {band_db(x, 130, 260, a, b):.1f} dB ；"
              f"40–130 Hz = {band_db(x, 40, 130, a, b):.1f} dB ；200–1000 Hz = {band_db(x, 200, 1000, a, b):.1f} dB ；"
              f"2–5 kHz = {band_db(x, 2000, 5000, a, b):.1f} dB")
    print(f"  真空 38.1–39.4s：<200 Hz = {band_db(x, 20, 200, 38.1, 39.4):.1f} dB ；"
          f">2 kHz = {band_db(x, 2000, 20000, 38.1, 39.4):.1f} dB")
    print(f"  末尾 10 ms 峰值 = {np.abs(x[-480:]).max():.6f}")

def main():
    for name, wl in (("music.wav", True), ("music_nolead.wav", False)):
        y = master(render(wl))
        assert len(y) == N
        sf.write(os.path.join(HERE, name), y, SR, subtype="PCM_24")
    beats = {
        "bpm": BPM, "beat_sec": BEAT, "bar_sec": BAR, "duration_sec": DUR, "sample_rate": SR,
        "key": "E minor", "progression": PROGRESSION,
        "sections": [{"name": n, "start": a, "end": b} for n, a, b in SECTIONS],
        "impacts": IMPACTS,
        "drops": {"small": 8.0, "big": 40.0},
        "vacuum": [38.0, 40.0],
        "risers": [[6.0, 8.0], [36.0, 38.0]],
        "whoosh": [24.0],
        "fills_before": [44.0, 48.0, 50.0],
        "bars": [{"index": i, "start": i * BAR, "chord": c} for i, c in enumerate(BARS)],
        "beats": [round(i * BEAT, 3) for i in range(int(DUR / BEAT))],
    }
    with open(os.path.join(HERE, "beats.json"), "w", encoding="utf-8") as f:
        json.dump(beats, f, ensure_ascii=False, indent=1)
    report(os.path.join(HERE, "music.wav"))
    report(os.path.join(HERE, "music_nolead.wav"))

if __name__ == "__main__":
    main()
