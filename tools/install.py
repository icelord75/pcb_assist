"""Install PCB Assist for the current Linux user from a local checkout."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MARK = 'PCB Assist user installation'
PATTERNS = ('soldering/solder.html','soldering/solder-projects.js','soldering/demo/divider.solder.js',
            'soldering/solder-helper/export_board.py','VERSION','gui.py','assist.py','grid.py','grid2.py','LICENSE','LICENSE-CC-BY-4.0.txt',
            'src/*.py','native/*.h','native/*.cpp','assets/*.svg','assets/*.json','assets/*.html',
            'examples/*.json','examples/*/*.json','examples/*/*.kicad_pcb',
            'examples/*/*.kicad_pro','examples/*/*.kicad_sch')


def check():
    if not sys.platform.startswith('linux'):
        raise SystemExit('Linux required')
    import pcbnew, wx, cairo, numpy
    from PyQt6 import QtWidgets
    from PyQt6.QtCore import QProcess
    if not hasattr(QProcess.UnixProcessFlag,'CreateNewSession'):
        raise SystemExit('PyQt6 with QProcess.CreateNewSession required')
    cli=subprocess.check_output(['kicad-cli','version'],text=True).strip()
    if not cli.startswith('10.') or not pcbnew.GetBuildVersion().startswith('10.'):
        raise SystemExit('KiCad 10 kicad-cli and pcbnew required')
    subprocess.run(['g++','-std=c++17','-x','c++','-fsyntax-only','-'],
                   input=b'#include <bits/stdc++.h>\n',check=True)
    config=Path(pcbnew.SETTINGS_MANAGER.GetUserSettingsPath())
    if not config.is_absolute():
        raise SystemExit('Cannot locate KiCad user profile')
    return config/'scripting/plugins'


def payload(local):
    result={}
    for pattern in PATTERNS:
        for file in ROOT.glob(pattern):
            if '.bak-' not in file.name and file.is_file() and not file.is_symlink():
                result[file.relative_to(ROOT)]=file.read_bytes()
    for key in ('soldering/solder.html','soldering/solder-helper/export_board.py','gui.py','src/gui.py','assets/pcb-assist.svg','native/grid.cpp','native/grid2.cpp',
                'examples/divider/divider.kicad_pcb','examples/contours/divider.kicad_pcb'):
        if Path(key) not in result:
            raise SystemExit('Missing '+key)
    if (ROOT/'.git').exists() and shutil.which('git'):
        head=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True)
        if head.returncode==0:
            result[Path('revision.txt')]=head.stdout
    elif (ROOT/'revision.txt').is_file():
        result[Path('revision.txt')]=(ROOT/'revision.txt').read_bytes()
    if local:
        paths={}
        for line in (ROOT/'tests/regression/inputs.sha256').read_text().splitlines():
            digest,name=line.split(None,1)
            if name.endswith('.kicad_pcb'):
                file=ROOT/'tests/fixtures/boards'/name
                if hashlib.sha256(file.read_bytes()).hexdigest()!=digest:
                    raise SystemExit('Board differs from manifest: '+name)
                paths[Path(name).parts[0]]=str(file)
        start=ROOT/'tests/fixtures/demos/p13live-start/p13live-pro.kicad_pcb'
        if start.is_file():
            paths['pro_start']=str(start)
        result[Path('local-demos.json')]=json.dumps(paths,indent=2).encode()
    return result


def install(local=False):
    plugin=check()/'pcb_assist_action.py'
    home=Path.home()
    app=home/'.local/share/pcb-assist'
    launcher=home/'.local/bin/pcb-assist'
    desktop=home/'.local/share/applications/pcb-assist.desktop'
    payloads=payload(local)
    digest=hashlib.sha256()
    for name,data in sorted(payloads.items()):
        digest.update(os.fsencode(name)+b'\0'+hashlib.sha256(data).digest())
    dest=app/digest.hexdigest()[:16]
    command=shlex.join([sys.executable,'-B',str(dest/'gui.py')])
    exe=str(launcher).replace('\\','\\\\\\\\').replace('"','\\\\"').replace('%','%%').replace('$','\\\\$').replace('`','\\\\`')
    shortcut=f"""[Desktop Entry]
# {MARK}
Type=Application
Name=PCB Assist
Comment=KiCad placement, live routing and board checks
Comment[ru]=Расстановка, живая трассировка и проверка плат KiCad
Exec="{exe}" %f
Icon={dest}/assets/pcb-assist.svg
Terminal=false
Categories=Development;Electronics;
"""
    targets={launcher:f'#!/bin/sh\n# {MARK}\nexec {command} "$@"\n',
             desktop:shortcut,plugin:'# '+MARK+'\n'+(ROOT/'tools/pcb_assist_action.py').read_text()}
    for file,text in targets.items():
        if file.is_symlink():
            raise SystemExit('Refusing linked target: '+str(file))
        if file.exists():
            old=file.read_text()
            legacy=(file==desktop and 'Name=PCB Assist\n' in old and str(ROOT/'gui.py') in old)
            if MARK not in old and not legacy:
                raise SystemExit('Existing unrelated file: '+str(file))
    if dest.is_symlink():
        raise SystemExit('Linked installation directory')
    dest.mkdir(parents=True,exist_ok=True)
    for name,data in payloads.items():
        path=dest/name
        if path.resolve()!=dest.resolve()/name:
            raise SystemExit('Linked package file: '+str(path))
        if path.exists():
            if path.read_bytes()!=data:
                raise SystemExit('Modified package file: '+str(path))
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as out:
                out.write(data)
    stamp=datetime.now().strftime('.bak-%Y%m%d-install-%H%M%S%f')
    for path,text in targets.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists() and path.read_text()==text:
            continue
        if path.exists():
            shutil.copy2(path,str(path)+stamp)
        temp=path.with_name('.'+path.name+stamp+'.tmp')
        with temp.open('x') as out:
            out.write(text)
        temp.chmod(0o755 if path==launcher else 0o644)
        temp.replace(path)
    print(dest,launcher,desktop,plugin,sep='\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-demos',action='store_true',help='Link the local regression fixtures by path')
    try:
        install(parser.parse_args().local_demos)
    except (ImportError,OSError,subprocess.CalledProcessError) as exc:
        sys.exit('Install failed: '+str(exc))
