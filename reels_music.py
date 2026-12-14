# -*- coding: utf-8 -*-
"""Фирменная новостная музыка «Германия сегодня» — синтезируется кодом при каждой сборке ролика.
Своя музыка: никаких авторских прав, лицензий и блокировок звука в Instagram.
Стиль ТВ-новостей: тиканье-пульс 16-ми, бас, струнный пэд, удары литавр на сменах сюжетов, финальный аккорд.

music(total_sec, hits=[секунды переходов], path="music.wav")"""
import wave
import numpy as np

SR = 44100
BPM = 120
BEAT = 60 / BPM
BAR = BEAT * 4
# i – VI – III – VII в ре миноре
PROG = [("D", [62, 65, 69]), ("Bb", [58, 62, 65]), ("F", [57, 60, 65]), ("C", [55, 60, 64])]


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def env(n, a, d):
    """атака a сек, экспоненциальный спад d сек"""
    t = np.arange(n) / SR
    e = np.exp(-t / max(d, 1e-3))
    na = max(1, int(a * SR))
    e[:na] *= np.linspace(0, 1, na)
    return e


def tone(f, dur, harm=6, roll=1.6, detune=0.0):
    t = np.arange(int(dur * SR)) / SR
    out = np.zeros_like(t)
    for k in range(1, harm + 1):
        for dd in ((-detune, 0, detune) if detune else (0,)):
            out += np.sin(2 * np.pi * f * k * (1 + dd) * t + k) / k ** roll
    return out / (np.abs(out).max() + 1e-9)


def add(buf, x, at, gain=1.0, pan=0.0):
    i = int(at * SR)
    if i >= buf.shape[0]:
        return
    x = x[: buf.shape[0] - i] * gain
    buf[i:i + len(x), 0] += x * (1 - max(0, pan))
    buf[i:i + len(x), 1] += x * (1 + min(0, pan))


def timpani(dur=1.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 52 * (1 + 0.25 * np.exp(-t * 18))
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.35 * np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR)
    rng = np.random.default_rng(1)
    noise = rng.standard_normal(n) * np.exp(-t * 40) * 0.4
    return (body * env(n, 0.003, 0.55) + noise) * 0.9


def stab(notes, dur=1.2):
    """«брасс»-удар аккордом"""
    x = sum(tone(hz(m), dur, harm=10, roll=1.1, detune=0.003) for m in notes)
    return x / len(notes) * env(len(x), 0.008, 0.35)


def bell(m, dur=2.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = hz(m)
    x = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * dcy) for r, a, dcy in
            ((1, 1, 1.4), (2.76, 0.4, 3), (5.4, 0.2, 5), (2, 0.3, 2)))
    return x * env(n, 0.002, 10)


def whoosh(dur=0.6):
    n = int(dur * SR)
    rng = np.random.default_rng(7)
    spec = np.fft.rfft(rng.standard_normal(n))
    fr = np.fft.rfftfreq(n, 1 / SR)
    spec *= np.exp(-((np.log(fr + 1) - np.log(2500)) ** 2) / 1.2)
    x = np.fft.irfft(spec, n)
    x /= np.abs(x).max() + 1e-9
    shape = np.linspace(0, 1, n) ** 2.5
    shape[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))
    return x * shape


def reverb(x, sec=1.8, mix=0.22):
    n = int(sec * SR)
    rng = np.random.default_rng(3)
    t = np.arange(n) / SR
    out = np.empty_like(x)
    L = x.shape[0] + n
    size = 1 << int(np.ceil(np.log2(L)))
    for ch in range(2):
        ir = rng.standard_normal(n) * np.exp(-t * 3.2)
        ir[: int(0.012 * SR)] = 0
        wet = np.fft.irfft(np.fft.rfft(x[:, ch], size) * np.fft.rfft(ir, size), size)[: x.shape[0]]
        wet /= np.abs(wet).max() + 1e-9
        out[:, ch] = x[:, ch] * (1 - mix) + wet * mix * np.abs(x[:, ch]).max()
    return out


def music(total, hits=(), path="music.wav", final_at=None):
    """total — длина ролика; hits — смены сюжетов; final_at — где музыка разрешается финальным аккордом."""
    n = int((total + 2.5) * SR)
    buf = np.zeros((n, 2))
    end = final_at if final_at else total - 2.0
    bars = int(np.ceil(end / BAR))
    # заранее сделанные «сэмплы»
    pluck = {}
    for b in range(bars):
        t0 = b * BAR
        name, ch = PROG[b % 4]
        root = ch[0] - 24 if ch[0] - 24 >= 31 else ch[0] - 12
        # пэд (струнные): мягкая атака, держится весь такт
        pad = sum(tone(hz(m - 12), BAR + 0.3, harm=7, roll=1.8, detune=0.004) for m in ch) / 3
        pe = np.minimum(1, np.arange(len(pad)) / (0.35 * SR))
        pe[-int(0.3 * SR):] *= np.linspace(1, 0, int(0.3 * SR))
        add(buf, pad * pe, t0, 0.16)
        # бас: восьмые
        for i in range(8):
            if t0 + i * BEAT / 2 >= end:
                break
            bs = tone(hz(root), 0.24, harm=4, roll=1.4)
            add(buf, bs * env(len(bs), 0.004, 0.09), t0 + i * BEAT / 2, 0.42 if i % 2 == 0 else 0.26)
        # тиканье: шестнадцатые по звукам аккорда (как «часы» в заставках новостей)
        arp = [ch[0] + 12, ch[2], ch[1] + 12, ch[2]]
        for i in range(16):
            at = t0 + i * BEAT / 4
            if at >= end:
                break
            m = arp[i % 4]
            if m not in pluck:
                p = tone(hz(m), 0.16, harm=3, roll=2.2)
                pluck[m] = p * env(len(p), 0.002, 0.035)
            add(buf, pluck[m], at, 0.13 if i % 4 == 0 else 0.07, pan=0.35 if i % 2 else -0.35)
        # мягкий «клик» на долю
        for i in range(4):
            if t0 + i * BEAT < end:
                rng = np.random.default_rng(b * 4 + i)
                c = rng.standard_normal(int(0.03 * SR)) * env(int(0.03 * SR), 0.0005, 0.006)
                add(buf, c, t0 + i * BEAT, 0.05)
    # удары: старт, переходы, финал
    for h in [0.0] + list(hits):
        if h > 0.6:
            add(buf, whoosh(0.55), h - 0.55, 0.12)
        add(buf, timpani(), h, 0.85)
        add(buf, stab([50, 57, 62, 65, 69]), h, 0.35)
    add(buf, bell(86), 0.0, 0.12)
    # финал: литавры + аккорд + колокол, музыка гаснет
    add(buf, timpani(2.2), end, 1.0)
    fin = sum(tone(hz(m), 2.4, harm=8, roll=1.3, detune=0.003) for m in (38, 50, 57, 62, 65)) / 5
    add(buf, fin * env(len(fin), 0.01, 0.9), end, 0.5)
    add(buf, bell(74, 2.4), end, 0.14)
    buf = reverb(buf)
    buf = buf[: int(total * SR)]
    buf[-int(1.5 * SR):] *= np.linspace(1, 0, int(1.5 * SR))[:, None]
    buf = np.tanh(buf * 1.1)
    buf /= np.abs(buf).max() + 1e-9
    pcm = (buf * 0.89 * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


if __name__ == "__main__":
    import sys
    music(30, [3, 13], "music_demo.wav", final_at=26)
    print("music_demo.wav")
