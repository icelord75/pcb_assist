"""Offline review of a SenseVoice TSV, with playback from the packaged MP4."""
import csv
import json
import re
import sys
from html import escape
from pathlib import Path

from pypinyin import Style, lazy_pinyin

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from html_ui import page, tr


def han(text):
    return re.sub(r"[\s，。？！、,.?!]", "", text)


def compare(left, right):
    left, right = han(left), han(right)
    if left == right:
        return 0
    for i, style in enumerate((Style.TONE3, Style.NORMAL), 1):
        if lazy_pinyin(left, style=style) == lazy_pinyin(right, style=style):
            return i
    return 3


def report(folder):
    with (folder / "asr-zh-Hans.tsv").open(encoding="utf-8", newline="") as f:
        lines = list(csv.DictReader(f, delimiter="\t"))
    cues = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))["cues"]
    if [c["shot"] for c in cues] != [r["shot"] for r in lines]:
        raise ValueError("ASR report and cut have different shots")
    labels = [tr('Текст совпал','Text matches'), tr('Совпал пиньинь с тонами','Pinyin and tones match'),
              tr('Сверить тоны','Check tones'), tr('Сверить речь','Check speech')]
    counts = [0] * len(labels)
    cards = []
    for row, cue in zip(lines, cues):
        result = compare(row["script"], row["recognized"])
        counts[result] += 1
        t = cue["start"] // 1000
        cards.append(f"""<article class="r{result}">
<button data-start="{cue['start']}" data-end="{cue['end']}">▶ {t//60:02}:{t%60:02}</button>
<strong>{labels[result]}</strong><p>{escape(cue['text']['ru'])}</p>
<div lang="zh-Hans"><small>{tr('Текст','Script')}</small>{escape(row['script'])}</div>
<div lang="zh-Hans"><small>ASR</small>{escape(row['recognized'])}</div></article>""")
    summary = " · ".join(f"{label} — {n}" for label, n in zip(labels, counts))
    html = """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PCB Assist · ASR</title>
<style>
body{background:#0b141e;color:#eef5fb;font:16px/1.5 system-ui;margin:24px auto;padding:0 16px;max-width:1280px}
h1{line-height:1.1}strong,h1{color:#66dfc4}.r1 strong{color:#94ceff}.r2 strong,.r3 strong{color:#ffbd6d}
main{display:grid;grid-template-columns:42% 1fr;gap:20px}aside{position:sticky;top:12px;align-self:start}
video{width:100%;background:#020609;border-radius:12px}article{padding:16px;background:#142231;border-radius:10px;margin-bottom:10px}
button{cursor:pointer;background:#66dfc4;color:#09161c;border:none;border-radius:6px;padding:8px 14px;margin-right:12px}
small{color:#99b7d1;display:inline-block;width:60px;font-size:14px}div[lang]{font-size:19px}p{margin:10px 0;color:#c0d4e5}
@media(max-width:800px){main{display:block}aside{background:#0b141e;top:0}video{max-height:28vh}aside p{display:none}}
</style><h1>PCB Assist · """+tr('Проверка китайской озвучки','Chinese voice-over review')+"""</h1>
<p>SUMMARY</p><main><aside><video controls preload="metadata" src="zh-Hans.mp4"></video>
<p>"""+tr('Кнопка времени проигрывает выбранную реплику. SenseVoice распознал звук из MKV.\nДля просмотра используется MP4 с тем же монтажом.','Click a timestamp to play a line. SenseVoice analyzed the MKV audio. The MP4 uses the same edit.')+"""</p>
<p>"""+tr('Сравнение пропускает пробелы и знаки препинания. Пиньинь рассчитан по тексту.\nСовпадение не подтверждает правильность произнесённых тонов. Русская строка передаёт смысл сцены.','Spaces and punctuation are ignored. Pinyin comes from text. A match does not verify spoken tones. Russian lines summarize each scene.')+"""</p>
</aside><section>CARDS</section></main>
<script>
const video = document.querySelector("video")
let until = Infinity
document.querySelectorAll("button").forEach(b => b.onclick = () => {
  until = Number(b.dataset.end)/1000
  video.currentTime = Number(b.dataset.start)/1000
  video.play()
})
video.ontimeupdate = () => {
  if (video.currentTime >= until) {
    video.pause()
    until = Infinity
  }
}
</script></html>"""
    with (folder / "review-zh.html").open("x", encoding="utf-8") as f:
        f.write(page(html.replace("SUMMARY", summary).replace("CARDS", "\n".join(cards))))
    print(" · ".join(f"{label} — {n}" for label,n in zip(["Текст совпал","Совпал пиньинь с тонами","Сверить тоны","Сверить речь"],counts)))


if __name__ == "__main__":
    report(Path(sys.argv[1]))
