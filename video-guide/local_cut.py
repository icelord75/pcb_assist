"""Build a localized picture track from divider captures and the approved opening."""
import argparse
import csv
from functools import lru_cache
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from assemble import FF, frame_count, verify

HERE = Path(__file__).parent
LANG = {'ru':'RU', 'en':'EN', 'de':'DE', 'zh-Hans':'ZH'}
DARK, WHITE, AQUA, GREY, GOLD = '#07141e','#ebf4ff','#60e0c2','#9fb5c9','#ffbf70'
SIZE = 1920,1080


@lru_cache(None)
def font(size, chinese):
    if chinese:
        return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',size,index=2)
    return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',size)


def text(canvas, x, y, value, size, color=WHITE, width=420, anchor='lm'):
    draw = ImageDraw.Draw(canvas)
    chinese = any('\u4e00' <= c <= '\u9fff' for c in value)
    face = font(size,chinese)
    while draw.textlength(value,font=face)>width:
        size -= 1
        face = font(size,chinese)
    draw.text((x,y), value, font=face, fill=color, anchor=anchor)


def layout(lines, section, number, project):
    canvas = Image.new('RGB', SIZE, DARK)
    draw = ImageDraw.Draw(canvas)
    text(canvas,54,49,'PCB',37,AQUA)
    text(canvas,143,49,'Assist',37)
    text(canvas,1860,49,project,25,GREY,1050,'rm')
    draw.line((54,94,1866,94),'#284456',2)
    draw.line((54,898,1866,898),'#284456',4)
    text(canvas,55,182,section,26,AQUA)
    text(canvas,55,319,lines[0],56)
    for j,line in enumerate(lines[1:]):
        text(canvas,55,451+j*72,line,34,AQUA if j==0 else GREY)
    return canvas


def place(canvas, pic):
    ratio = min(1350/pic.width,745/pic.height,2.6)
    pic = pic.resize((round(pic.width*ratio),round(pic.height*ratio)),Image.Resampling.LANCZOS)
    canvas.paste(pic,(1180-pic.width//2,497-pic.height//2))


def opening(master, labels, wizard):
    reader = subprocess.Popen(FF+['-threads','2','-i',str(master),'-pix_fmt','rgb24',
                               '-f','rawvideo','-'],stdout=subprocess.PIPE)
    for n in range(1080):
        raw = reader.stdout.read(1280*720*3)
        src = Image.frombytes('RGB',(1280,720),raw)
        i = sum(n>=24*t for t in (5,10,15,20,25,31,37))
        title = ('Micro 8088','Micro 8088','iCESIO V2','P13Live Pro v0.6',
                 'iCESIO V2','P13Live Pro v0.6','Micro 8088','PCB Assist')[i]
        if n in (0,120,240,360,480,600,744,888):
            base = layout(labels[2+i],labels[0][0],i,title)
        slide = base.copy()
        if i==5:
            draw = ImageDraw.Draw(slide)
            draw.rectangle((40,400,480,798),DARK)
            for j,row in enumerate([['Seed']+labels[7][1:],['★ 42','307','2894.04','2366','0'],
                                    ['7','318','2877.04','2310','0']]):
                y = 300+j*132
                active = j==1 and n>=684
                draw.rounded_rectangle((510,y-54,1840,y+54),15,fill='#153e40' if active else '#132839',
                                       outline=AQUA if active else '#294254',width=3)
                for k,entry in enumerate(row):
                    text(slide,635+268*k,y,entry,32 if j==0 else 38,
                         AQUA if active else WHITE,237,'mm')
        elif i==7:
            place(slide,wizard)
        else:
            crop = (490,100,880,540) if i==3 else (482,100,1180,560)
            place(slide,src.crop(crop))
        yield slide
    reader.stdout.close()
    if reader.wait():
        raise RuntimeError('Could not decode opening')


def scenes(root, data, report):
    frames = {r['file'].split('-',1)[1][:-4]:r for r in data['frames']}

    def shot(key, box=None, crop=None):
        row = frames[key]
        im = Image.open(root/row['file']).convert('RGB')
        if isinstance(box,str):
            box = row['widgets'].get(box)
        if box:
            x,y,w,h = box
            ImageDraw.Draw(im).rounded_rectangle((x-4,y-4,x+w+4,y+h+4),7,outline=GOLD,width=3)
        return im.crop(crop) if crop else im

    board = (269,108,1320,842)
    top = (855,0,1600,265)
    start, end = 'board.wizard','board.report'
    action = 'wizard.action'
    view = shot(end,crop=board)
    yield [(0,shot(end,crop=(0,0,1600,842))),(5,view)]
    yield [(0,shot(start,'board.demos',top)),(2.6,Image.open(root/'catalog.png').convert('RGB'))]
    yield [(0,shot(start,(295,226,199,316),board)),(2.5,shot(start,(710,274,420,120),board)),
           (5,shot(action,crop=(0,485,575,717)))]
    yield [(0,shot(start,start,top)),(3,shot(action)),(6,shot(action,'wizard.begin'))]
    yield [(0,shot(action,crop=(0,0,760,360))),(4,shot(action,(9,44,535,21),(0,0,615,230)))]
    yield [(0,shot(action,'wizard.begin')),(3,shot(action,action,(0,56,575,350)))]
    yield [(0,shot('wizard.colors',crop=(568,101,960,667))),
           (5,shot('wizard.colors','wizard.fixed',(0,63,575,343)))]
    yield [(0,shot('wizard.colors','wizard.colors')),(2.5,shot('wizard.goal',crop=(570,103,960,660))),
           (6,shot('wizard.goal'))]
    yield [(0,shot('wizard.goal',crop=(0,72,580,340))),
           (4,shot('wizard.goal','wizard.goal',(0,72,580,340)))]
    yield [(0,shot('wizard.run','wizard.auto_grid',(0,435,604,720))),
           (3.5,shot('wizard.run','wizard.run')),(7,shot('board.place',crop=(0,0,1600,835)))]
    phases = [p for p in ('board.place','board.route','board.optimize','board.detour') if p in frames]
    yield [(10*j/len(phases),shot(p,crop=(0,0,1600,835))) for j,p in enumerate(phases)]
    yield [(0,shot('result.back',crop=(0,0,860,267))),
           (5,shot('result.back',crop=(0,0,860,176)))]
    yield [(0,shot('result.back','result.back',(0,566,860,615))),
           (2.5,shot('board.before','board.before',top)),(4,shot('board.after',crop=board))]
    yield [(0,shot('board.after','board.after',top)),(2,view),
           (5,shot(end,(487,229,103,150),(287,123,942,607))),(8,view)]
    _,y,_,_ = frames[end]['widgets'][end]
    net = Image.open(report).convert('RGB').crop((33,189,961,886))
    yield [(0,shot(end,end,(1100,y-166,1600,y+104))),(3,net),(6,net.crop((62,167,579,345)))]


def render(opt,lang):
    root = opt.captures/LANG[lang]
    data = json.loads((root/'summary.json').read_text())
    if not data['unchanged'] or any(data['drc'].values()) or data['vias']!=1 or data['length']!=28.94:
        raise ValueError('Recheck the scripted metrics before rendering')
    with (HERE/'screens.tsv').open(encoding='utf-8') as f:
        labels = [row[lang].split('|') for row in csv.DictReader(f,delimiter='\t')]
    target = opt.out/f'{lang}.mp4'
    info = json.loads((opt.build/'timeline.json').read_text())
    # Reuse encoded audio, captions and chapters without a second lossy audio encode.
    cmd = FF+['-f','rawvideo','-s','1920x1080','-pix_fmt','rgb24','-r','24','-i','-',
              '-i',str(opt.build/target.name),'-map','0:v','-map','1:a','-map','1:s',
              '-map_chapters','1','-c','copy','-c:v','libx264','-threads','4','-preset','veryfast',
              '-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(target)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        wizard = Image.open(root/'01-wizard.action.png').convert('RGB')
        for j,img in enumerate(opening(opt.intro,labels,wizard)):
            ImageDraw.Draw(img).line((54,898,54+1812*j/1080,898),AQUA,4)
            proc.stdin.write(img.tobytes())
        prev = img
        for i,items in enumerate(scenes(root,data,opt.report)):
            for k,(t,pic) in enumerate(items):
                img = layout(labels[10+i],f'{i+1:02}   /   15',i,labels[1][0])
                place(img,pic)
                stop = items[k+1][0] if k+1<len(items) else 10
                start = round(t*24)
                for j in range(start,round(stop*24)):
                    frame = Image.blend(prev,img,(j-start+1)/8) if j-start<7 else img
                    ImageDraw.Draw(frame).line((54,898,54+1812*(i*240+j)/3600,898),AQUA,4)
                    proc.stdin.write(frame.tobytes())
                prev = img
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError('Video encode failed')
    verify(target,info,[lang])
    if frame_count(target)!=info['frames']:
        raise ValueError('Frame mismatch')
    for stream in ['a','s']:
        def digest(file):
            return subprocess.check_output(FF+['-i',str(file),'-map','0:'+stream,
                                               '-c','copy','-f','hash','-'])
        if digest(target)!=digest(opt.build/target.name):
            raise ValueError(f'Changed {stream} stream')
    print(target,flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('captures','intro','report','build','out'):
        parser.add_argument(key,type=Path)
    parser.add_argument('--lang',choices=LANG)
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    for code in [args.lang] if args.lang else LANG:
        render(args,code)
