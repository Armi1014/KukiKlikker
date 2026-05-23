import math
import os
import struct
import wave


def _wave_sample(phase, wave_type):
    if wave_type == "square":
        return 1.0 if math.sin(phase) >= 0 else -1.0
    if wave_type == "triangle":
        normalized = (phase / (2 * math.pi)) % 1.0
        return (4.0 * abs(normalized - 0.5)) - 1.0
    return math.sin(phase)


def render_sfx_wave(path, spec, sample_rate=22050):
    duration = max(0.04, float(spec.get("duration", 0.1)))
    segments = spec.get("segments", ())
    frame_count = max(1, int(duration * sample_rate))
    pcm_data = bytearray()

    for idx in range(frame_count):
        t = idx / float(sample_rate)
        mix = 0.0
        for seg in segments:
            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", duration))
            if t < start or t > end or end <= start:
                continue
            seg_ratio = (t - start) / max(1e-6, end - start)
            freq = float(seg.get("f0", 440.0)) + (
                (float(seg.get("f1", seg.get("f0", 440.0))) - float(seg.get("f0", 440.0))) * seg_ratio
            )
            amp = float(seg.get("amp", 0.3))
            phase = 2.0 * math.pi * freq * t
            mix += amp * _wave_sample(phase, str(seg.get("wave", "sine")))

        attack = 0.008
        release = 0.05
        env = 1.0
        if t < attack:
            env = t / max(1e-6, attack)
        remaining = duration - t
        if remaining < release:
            env *= remaining / max(1e-6, release)
        mix *= max(0.0, min(1.0, env))

        sample = int(max(-1.0, min(1.0, mix)) * 32767)
        pcm_data.extend(struct.pack("<h", sample))

    with wave.open(path, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(pcm_data))


def ensure_sfx_assets(sfx_dir, presets):
    os.makedirs(sfx_dir, exist_ok=True)
    for sound_key, spec in presets.items():
        target = os.path.join(sfx_dir, f"{sound_key}.wav")
        if not os.path.exists(target):
            render_sfx_wave(target, spec)
