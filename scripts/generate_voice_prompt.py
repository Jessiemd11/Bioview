'''
Generate a timed counting voice prompt for BioView's Voice Prompt panel:

    0 s 預備, 5 s 一, 15 s 二 ... 95 s 十, 105 s 結束

Speech comes from the Windows built-in zh-TW voice (System.Speech, offline),
so no extra Python packages are needed beyond numpy. Each word's leading
silence is trimmed so its onset lands exactly on its time mark.

    python scripts/generate_voice_prompt.py [--lead 5] [--interval 10] [--count 10] [--out path.wav]
'''
import os
import wave
import argparse
import tempfile
import subprocess
from pathlib import Path

import numpy as np

RATE_HZ = 22050
DIGITS = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']
# Volume multipliers for words the TTS voice speaks too quietly
GAINS = {'一': 3.0, '五': 2.2}
TAIL_S = 1.0           # silence after the last word
SILENCE_LEVEL = 300    # int16 amplitude treated as silence when trimming

# Text, path and culture go through environment variables, so Chinese
# characters and spaces need no quoting
_PS_SCRIPT = r'''
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$culture = [System.Globalization.CultureInfo]::new($env:TTS_CULTURE)
$voice = $s.GetInstalledVoices($culture) | Where-Object { $_.Enabled } | Select-Object -First 1
if ($null -eq $voice) { Write-Error "No installed $($env:TTS_CULTURE) voice"; exit 1 }
$s.SelectVoice($voice.VoiceInfo.Name)
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo([int]$env:TTS_RATE, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($env:TTS_PATH, $fmt)
$s.Speak($env:TTS_TEXT)
$s.Dispose()
'''

def synthesize(text, wav_path, voice_culture='zh-TW', rate_hz=RATE_HZ):
    env = dict(os.environ, TTS_TEXT=text, TTS_PATH=str(wav_path),
               TTS_CULTURE=voice_culture, TTS_RATE=str(rate_hz))
    result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', _PS_SCRIPT],
                            env=env, capture_output=True, text=True)
    if result.returncode != 0 or not Path(wav_path).exists():
        raise RuntimeError(f'Speech synthesis failed for {text!r}: {result.stderr.strip()}')

def load_trimmed(wav_path):
    with wave.open(str(wav_path), 'rb') as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1 or w.getframerate() != RATE_HZ:
            raise RuntimeError(f'Unexpected WAV format in {wav_path}')
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    loud = np.flatnonzero(np.abs(x.astype(np.int32)) > SILENCE_LEVEL)
    if loud.size == 0:
        raise RuntimeError(f'{wav_path} is silent')
    return x[loud[0]:loud[-1] + 1]

def apply_gain(clip, gain):
    return np.clip(np.rint(clip * gain), -32768, 32767).astype(np.int16)

def build(words_at, out_path):
    ''' words_at: list of (onset_s, clip) - clips are int16 arrays at RATE_HZ. '''
    end = max(int(round(t * RATE_HZ)) + len(clip) for t, clip in words_at)
    mix = np.zeros(end + int(TAIL_S * RATE_HZ), dtype=np.int32)
    for t, clip in words_at:
        start = int(round(t * RATE_HZ))
        mix[start:start + len(clip)] += clip
    mix = np.clip(mix, -32768, 32767).astype(np.int16)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE_HZ)
        w.writeframes(mix.tobytes())
    return len(mix) / RATE_HZ

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--lead', type=float, default=5.0, help='seconds from 預備 to 一')
    parser.add_argument('--interval', type=float, default=10.0, help='seconds between counts')
    parser.add_argument('--count', type=int, default=10, choices=range(1, len(DIGITS) + 1), help='number of counts')
    parser.add_argument('--out', type=Path,
                        default=Path.home() / 'Downloads' / 'voice_prompts' / 'count_10x10s_zh.wav')
    args = parser.parse_args()

    words = ['預備'] + DIGITS[:args.count] + ['結束']
    with tempfile.TemporaryDirectory() as tmp:
        clips = []
        for i, word in enumerate(words):
            path = Path(tmp) / f'{i}.wav'
            synthesize(word, path)
            clips.append(apply_gain(load_trimmed(path), GAINS.get(word, 1.0)))

    # 預備 at 0, 一 at `lead`, then every `interval`; 結束 one interval after the last count
    words_at = [(0.0, clips[0])] + [(args.lead + k * args.interval, clip) for k, clip in enumerate(clips[1:])]

    duration = build(words_at, args.out)
    for word, (t, _) in zip(words, words_at):
        print(f'{t:7.2f} s  {word}')
    print(f'Saved {duration:.1f} s prompt to {args.out}')

if __name__ == '__main__':
    main()
