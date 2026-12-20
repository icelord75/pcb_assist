"""Assemble a chapter cut from silent 24 fps videos and reviewed WAV takes."""
import argparse
import csv
import json
import subprocess
import tempfile
import wave
from pathlib import Path

from export import LANGS, ROOT, load, seconds

CODES = ("rus", "eng", "deu", "zho")
NAMES = ("Русский", "English", "Deutsch", "简体中文")
FF = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
# Signed 16-bit mono at 48 kHz.
BYTES_MS = 96


def probe(path):
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_chapters",
        "-show_format", "-of", "json", str(path)]))


def frame_count(path):
    streams = [s for s in probe(path)["streams"] if s["codec_type"] == "video"]
    if len(streams) != 1 or streams[0]["avg_frame_rate"] != "24/1":
        raise ValueError(f"{path}: expected a single 24 fps video")
    stream = streams[0]
    count = int(stream["nb_frames"])
    if abs(float(stream["duration"]) - count / 24) > .001:
        raise ValueError(f"{path}: inconsistent frame count")
    return count


def translations(rows):
    result = {}
    for row in rows:
        shot = row["shot"]
        if shot in result or not all(row.get(k, "").strip() for k in LANGS[1:]):
            raise ValueError(f"Duplicate or incomplete translation: {shot}")
        result[shot] = {k: row[k] for k in LANGS[1:]}
    return result


def timing(rows, texts, start, end):
    starts = [start + seconds(r["start"]) * 1000 for r in rows]
    if not starts or starts[0] != start:
        raise ValueError("Each chapter must start at 00:00")
    for row, left, right in zip(rows, starts, starts[1:] + [end]):
        shot = row["shot"]
        if right - left < 1000 or not row["caption"].strip() or shot not in texts:
            raise ValueError(f"Check timing and translation of {shot}")
        yield dict(shot=shot, start=left, end=right,
                   text={"ru": row["caption"], **texts[shot]})


def plan(source, audio, selected):
    with (ROOT / "translations.tsv").open(encoding="utf-8", newline="") as fp:
        texts = translations(csv.DictReader(fp, delimiter="\t"))
    chapters, cues, seen = [], [], set()
    frames = 0
    for row in load("cut.tsv", ["chapter", "video"]):
        name = row["chapter"]
        if selected and selected != name:
            continue
        start = round(frames * 1000 / 24)
        frames += frame_count(source / row["video"])
        end = round(frames * 1000 / 24)
        chapters.append(dict(row, start=start, end=end))
        with (ROOT / f"{name}-ru.tsv").open(encoding="utf-8", newline="") as fp:
            for cue in timing(list(csv.DictReader(fp, delimiter="\t")), texts, start, end):
                shot = cue["shot"]
                if shot in seen:
                    raise ValueError(f"Repeated shot: {shot}")
                seen.add(shot)
                for lang in LANGS:
                    path = audio / lang / f"{shot}.wav"
                    if not path.is_file():
                        raise FileNotFoundError(path)
                cues.append(cue)
    if not chapters:
        raise ValueError(f"No chapters selected: {selected}")
    return dict(languages=LANGS, chapters=chapters, cues=cues, frames=frames)


def stamp(ms):
    s, frac = divmod(ms, 1000)
    return f"{s//3600:02}:{s//60%60:02}:{s%60:02},{frac:03}"


def wrap(text, lang):
    chinese = lang == "zh-Hans"
    if len(text) <= (24 if chinese else 54):
        return text
    choices = [i for i, ch in enumerate(text) if ch == " " or
               (chinese and i and text[i-1] in "。，？！")]
    if not choices:
        return text
    split = min(choices, key=lambda i: abs(2*i - len(text)))
    return text[:split] + "\n" + text[split:].lstrip()


def speech(path, available):
    def render(rate):
        filters = f"atempo={rate},loudnorm=I=-17:TP=-2.5:LRA=7"
        return subprocess.check_output(FF + ["-i", str(path), "-af", filters,
            "-ac", "1", "-ar", "48000", "-f", "s16le", "-"])

    pcm = render(1)
    rate = 1.
    if len(pcm) > available * BYTES_MS:
        rate = len(pcm) / ((available - 75) * BYTES_MS)
        if rate > 1.15:
            raise ValueError(f"{path}: record a shorter take")
        pcm = render(rate)
    if not 300 * BYTES_MS <= len(pcm) <= available * BYTES_MS or not any(pcm):
        raise ValueError(f"{path}: silent, too short or exceeds slot")
    return pcm, round(rate, 4)


def soundtrack(info, lang, audio, work, out):
    captions = []
    with wave.open(str(work / f"{lang}.wav"), "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", "NONE"))
        for i, cue in enumerate(info["cues"], 1):
            left, right = cue["start"], cue["end"]
            offset = min(640 if right - left >= 9000 else 340, (right - left)//10)
            pcm, rate = speech(audio / lang / (cue["shot"] + ".wav"), right-left-offset-140)
            start = left + offset
            finish = start + (len(pcm) + BYTES_MS - 1)//BYTES_MS
            wav.writeframesraw(bytes(offset*BYTES_MS))
            wav.writeframesraw(pcm)
            wav.writeframesraw(bytes((right-start)*BYTES_MS-len(pcm)))
            cap_end = min(right-130, max(finish+800, start+6800))
            cue.setdefault("mix", {})[lang] = dict(voice=[start, finish], tempo=rate,
                                                    caption=[start-130, cap_end])
            text = wrap(cue["text"][lang], lang)
            captions.append(f"{i}\n{stamp(start-130)} --> {stamp(cap_end)}\n{text}\n")
    (out / f"{lang}.srt").write_text("\n".join(captions), encoding="utf-8")


def picture(info, source, target):
    args, filters, labels = [], [], []
    for i, chapter in enumerate(info["chapters"]):
        args.extend(["-threads", "2", "-i", str(source / chapter["video"])])
        filters.append(f"[{i}:v]scale=1920:1080:flags=lanczos,setsar=1,"
                       f"format=yuv420p,setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
    filters.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[cut]")
    subprocess.run(FF + args + ["-filter_complex", ";".join(filters), "-map", "[cut]",
                   "-c:v", "libx264", "-threads", "6", "-preset", "veryfast", "-crf", "16",
                   str(target)], check=True)
    if frame_count(target) != info["frames"]:
        raise ValueError("Frame count changed during assembly")


def chapter_files(info, lang, work, out):
    lines, metadata = [], [";FFMETADATA1"]
    for item in info["chapters"]:
        title = item[lang]
        time = stamp(item["start"]).split(",")[0]
        lines.append(f"{time.removeprefix('00:')} {title}\n")
        for char in "\\=;#":
            title = title.replace(char, "\\" + char)
        metadata.extend(["[CHAPTER]", "TIMEBASE=1/1000", f"START={item['start']}",
                         f"END={item['end']}", f"title={title}"])
    (out / f"chapters.{lang}.txt").write_text("".join(lines), encoding="utf-8")
    (work / f"{lang}.meta").write_text("\n".join(metadata)+"\n", encoding="utf-8")


def mux(languages, work, out, target):
    master = target.suffix == ".mkv"
    inputs = ["-i", str(work / "picture.mp4"), "-f", "ffmetadata",
              "-i", str(work / f"{languages[0]}.meta")]
    maps = ["-map", "0:v:0", "-map_chapters", "1", "-map_metadata", "1"]
    input_index = 2
    for stream, folder, ext in [("a", work, "wav"), ("s", out, "srt")]:
        for index, lang in enumerate(languages):
            pos = LANGS.index(lang)
            inputs += ["-i", str(folder / f"{lang}.{ext}")]
            spec = f"{stream}:{index}"
            maps += ["-map", f"{input_index}:{stream}:0",
                     f"-metadata:s:{spec}", f"language={CODES[pos]}",
                     f"-metadata:s:{spec}", f"title={NAMES[pos]}",
                     f"-disposition:{spec}", "default" if index == 0 else "0"]
            input_index += 1
    codecs = (["-c:a", "flac", "-c:s", "srt"] if master else
              ["-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text", "-movflags", "+faststart"])
    subprocess.run(FF + inputs + maps + ["-c:v", "copy"] + codecs + [str(target)], check=True)


def verify_tracks(target, info, languages, work):
    # Check the muxed subtitles, not only the sidecars. The master uses lossless audio.
    for index, lang in enumerate(languages):
        args = FF + ["-i", str(target), "-map"]
        subtitles = subprocess.check_output(args + [f"0:s:{index}", "-f", "srt", "-"])
        expected = (target.parent / f"{lang}.srt").read_text(encoding="utf-8")
        if subtitles.decode().replace("\r\n", "\n").strip() != expected.strip():
            raise ValueError(f"{target}: subtitle mismatch for {lang}")
        raw = subprocess.check_output(args + [f"0:a:{index}", "-f", "s16le", "-"])
        if abs(len(raw) - info["chapters"][-1]["end"]*BYTES_MS) > 2048:
            raise ValueError(f"{target}: audio length for {lang}")
        if target.suffix == ".mkv":
            with wave.open(str(work / f"{lang}.wav")) as wav:
                if raw != wav.readframes(wav.getnframes()):
                    raise ValueError(f"{target}: audio mismatch for {lang}")


def verify(target, info, languages):
    data = probe(target)
    for kind in ("audio", "subtitle"):
        streams = [s for s in data["streams"] if s["codec_type"] == kind]
        if ([s["tags"]["language"] for s in streams] != [CODES[LANGS.index(l)] for l in languages]
                or [s["disposition"]["default"] for s in streams] != [1]+[0]*(len(languages)-1)):
            raise ValueError(f"{target}: incorrect {kind} metadata")
    expected = info["chapters"]
    if len(data["chapters"]) != len(expected):
        raise ValueError(f"{target}: chapter count")
    for actual, item in zip(data["chapters"], expected):
        for key in ("start", "end"):
            if abs(float(actual[key+"_time"])*1000 - item[key]) > 1:
                raise ValueError(f"{target}: chapter {key}")
        if actual["tags"]["title"] != item[languages[0]]:
            raise ValueError(f"{target}: chapter title")
    if abs(float(data["format"]["duration"])*1000 - expected[-1]["end"]) > 2:
        raise ValueError(f"{target}: duration")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--chapter")
    args = parser.parse_args()
    info = plan(args.source, args.audio, args.chapter)
    args.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="pcb-video-") as tmp:
        work = Path(tmp)
        for lang in LANGS:
            soundtrack(info, lang, args.audio, work, args.out)
            chapter_files(info, lang, work, args.out)
        picture(info, args.source, work / "picture.mp4")
        for langs, name in [(LANGS, "PCB-Assist.mkv")] + [([l], f"{l}.mp4") for l in LANGS]:
            mux(langs, work, args.out, args.out / name)
            verify(args.out / name, info, langs)
            verify_tracks(args.out / name, info, langs, work)
        (args.out / "timeline.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
