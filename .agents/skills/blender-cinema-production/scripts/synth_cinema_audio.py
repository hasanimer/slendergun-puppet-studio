"""
Zero-Cost Procedural 48 kHz Stereo Cinema Ambience & Doppler Sound Designer (Pure NumPy).
Synthesizes layered rain on glass/cobbles, droplet impulses, distant thunder, Doppler-shifted
passing vehicle (wet tire hiss + warm inline-6 purr), and subtle sub-bass cinematic pad.
Usage:
  python synth_cinema_audio.py output.wav [duration_sec]
"""
import sys
import wave
import numpy as np


def bandpass(x, sr, f_lo, f_hi):
    X = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / sr)
    w = np.zeros_like(freqs)
    w[(freqs >= f_lo) & (freqs <= f_hi)] = 1.0
    lo_t = (freqs >= f_lo * 0.65) & (freqs < f_lo)
    hi_t = (freqs > f_hi) & (freqs <= f_hi * 1.45)
    w[lo_t] = 0.5 * (1.0 - np.cos(np.pi * (freqs[lo_t] - f_lo * 0.65) / max(1.0, f_lo * 0.35)))
    w[hi_t] = 0.5 * (1.0 + np.cos(np.pi * (freqs[hi_t] - f_hi) / max(1.0, f_hi * 0.45)))
    return np.fft.irfft(X * w, n=len(x))


def render_rain_doppler_wav(out_wav, dur=10.0, sr=48000, seed=2026):
    N = int(sr * dur)
    t = np.linspace(0.0, dur, N, endpoint=False, dtype=np.float64)
    rng = np.random.default_rng(seed)

    # 1. Stereo rain ambience bed
    rl, rr = rng.normal(0, 1, N), rng.normal(0, 1, N)
    swell = 0.85 + 0.15 * np.sin(t * 0.9 + 0.4) + 0.08 * np.sin(t * 2.1)
    L = (bandpass(rl, sr, 90, 2600) * 0.16 + bandpass(rl, sr, 2400, 7500) * 0.045) * swell
    R = (bandpass(rr, sr, 90, 2600) * 0.16 + bandpass(rr, sr, 2400, 7500) * 0.045) * swell

    # 2. Random glass droplet micro-impulses
    for _ in range(int(26 * dur)):
        idx = int(rng.uniform(0, max(1, N - 900)))
        pan = rng.uniform(0.0, 1.0)
        tt = np.arange(650) / sr
        tap = np.sin(2.0 * np.pi * rng.uniform(950, 3200) * tt) * np.exp(-tt * rng.uniform(160, 340)) * rng.uniform(0.015, 0.07)
        L[idx:idx + 650] += tap * (1.0 - pan * 0.7)
        R[idx:idx + 650] += tap * (0.3 + pan * 0.7)

    # 3. Distant nocturnal rolling thunder swell
    th = bandpass(rng.normal(0, 1, N), sr, 26, 105) * np.exp(-((t - dur * 0.21) / 1.15) ** 2) * (0.65 + 0.35 * np.sin(t * 4.8))
    L += th * 0.24
    R += th * 0.21

    # 4. Doppler-shifted passing car (L -> R peaking at midpoint)
    car_x = -15.5 + np.clip((t - 0.8) / max(1.0, dur - 2.2), -0.2, 1.2) * 32.0
    car_y = 5.4
    dist = np.hypot(car_x, car_y)
    prox = (car_y / dist) ** 1.45
    pan_r = np.clip(0.5 + (car_x / 12.0) * 0.48, 0.04, 0.96)
    tire = bandpass(rng.normal(0, 1, N), sr, 420, 4800) * 0.26
    doppler = 1.0 + (-4.1 * (car_x / dist) / 343.0) * 2.2
    phase = np.cumsum(2.0 * np.pi * (68.0 * doppler) / sr)
    eng = bandpass((0.55 * np.sin(phase) + 0.30 * np.sin(phase * 2) + 0.14 * np.sin(phase * 3)) * 0.085, sr, 40, 320)
    env = np.clip((t - 0.9) / 0.8, 0, 1) * np.clip((dur - 0.6 - t) / 0.9, 0, 1)
    car = (tire + eng) * prox * env
    L += car * np.sqrt(1.0 - pan_r)
    R += car * np.sqrt(pan_r)

    # 5. Subtle warm atmospheric drone + soft broadcast limiting
    pad = (0.020 * np.sin(2 * np.pi * 73.42 * t) + 0.014 * np.sin(2 * np.pi * 110.0 * t + 0.6)) * (0.4 + 0.6 * np.sin(np.pi * t / dur))
    fade = np.clip(t / 0.35, 0, 1) * np.clip((dur - t) / 0.65, 0, 1)
    L = np.tanh((L + pad) * fade * 1.4) * 0.85
    R = np.tanh((R + pad * 0.96) * fade * 1.4) * 0.85

    inter = np.empty((N, 2), dtype=np.int16)
    inter[:, 0] = np.clip(L * 32767.0, -32767, 32767).astype(np.int16)
    inter[:, 1] = np.clip(R * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(inter.tobytes())
    print("Wrote stereo cinema audio:", out_wav)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "cinema_audio.wav"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    render_rain_doppler_wav(out, dur=dur)
