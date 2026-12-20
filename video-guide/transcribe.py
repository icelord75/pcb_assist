"""Compare each recorded line with the script, without sending audio off-machine."""
import argparse
import csv
import json
import subprocess
from pathlib import Path

import numpy as np
import sherpa_onnx as onnx


def recognizer(folder, lang):
    if lang == "zh-Hans":
        return onnx.OfflineRecognizer.from_sense_voice(
            model=str(folder / "model.int8.onnx"), tokens=str(folder / "tokens.txt"),
            language="zh", use_itn=False, num_threads=4)
    return onnx.OfflineRecognizer.from_whisper(
        encoder=str(folder / "small-encoder.int8.onnx"),
        decoder=str(folder / "small-decoder.int8.onnx"),
        tokens=str(folder / "small-tokens.txt"), language=lang, num_threads=4)


def decode(rec, audio):
    stream = rec.create_stream()
    stream.accept_waveform(16000, audio)
    rec.decode_stream(stream)
    return stream.result.text.strip()


def read_audio(path, index=0):
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(path),
        "-map", f"0:a:{index}", "-ar", "16000", "-ac", "1", "-f", "f32le", "-"])
    return np.frombuffer(raw, dtype="<f4")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("models", type=Path)
    parser.add_argument("--lang", default="zh-Hans")
    args = parser.parse_args()
    info = json.loads((args.build / "timeline.json").read_text(encoding="utf-8"))
    lang = args.lang
    audio = read_audio(args.build / "PCB-Assist.mkv", info["languages"].index(lang))
    rec = recognizer(args.models, lang)
    with (args.build / f"asr-{lang}.tsv").open("x", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, delimiter="\t")
        writer.writerow(["start_ms", "shot", "script", "recognized"])
        for cue in info["cues"]:
            # SenseVoice expects a speech segment. Keep the surrounding silence
            # for Whisper, which uses longer analysis windows.
            start, end = cue["mix"][lang]["voice"] if lang == "zh-Hans" else (cue["start"], cue["end"])
            result = decode(rec, audio[start*16:end*16])
            writer.writerow([cue["start"], cue["shot"], cue["text"][lang], result])
            if not result:
                print("No speech detected:", cue["shot"])


if __name__ == "__main__":
    main()
