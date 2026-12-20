"""Bridge to an installed solder-helper. Run KiCad only in the worker."""
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from uuid import uuid4


BUNDLED = Path(__file__).resolve().parents[1]/'soldering'


def exclusive(lock):
    if os.name=='nt':
        import msvcrt
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
    else:
        import fcntl
        fcntl.flock(lock,fcntl.LOCK_EX)


def catalog_root(helper, output):
    if helper.resolve()!=BUNDLED:
        return helper
    root=output/'solder-catalog'
    page=root/'solder.html'
    if not root.is_symlink() and not page.is_symlink() and page.is_file():
        template=(BUNDLED/'solder.html').read_bytes()
        if page.read_bytes()!=template:
            # Keep old exports and their local progress intact.
            return output/('solder-catalog-'+hashlib.sha256(template).hexdigest()[:10])
    return root


def instruction_for(board, source):
    for path in (board, source):
        settings=path.with_suffix('.solder.json')
        if settings.is_file():
            return settings


def register(helper, root, directory, stem, title):
    # Build the replacement on the same filesystem. Serialize PCB Assist writers.
    index=root/helper.LIST
    with (directory.parent/'.catalog.lock').open('a+b') as lock:
        exclusive(lock)
        if index.is_symlink():
            raise ValueError(f'Symlink: {index}')
        staged=directory/helper.LIST
        old=index.read_bytes() if index.exists() else None
        if old is not None:
            shutil.copy2(index,staged)
        helper.add_to_list(str(directory),directory.relative_to(root).as_posix(),stem,title)
        if (index.read_bytes() if index.exists() else None)!=old:
            raise ValueError(f'Catalog changed during export: {index}')
        if old is not None:
            backup=index.with_name(index.name+datetime.now().strftime('.bak-%Y%m%d-solder-%H%M%S%f'))
            with backup.open('xb') as f:
                f.write(old)
        os.replace(staged,index)


def export_board(root, board, output, instruction, shared):
    root=root.resolve()
    board=board.resolve()
    if board.suffix!='.kicad_pcb' or not board.is_file():
        raise ValueError(str(board))
    script=root/'solder-helper/export_board.py'
    template=(root/'solder.html').read_text(encoding='utf-8')
    if template.count('<!--BOARD-->')!=1:
        raise ValueError('solder.html: expected one <!--BOARD--> marker')
    spec=importlib.util.spec_from_file_location('solder_helper',script)
    helper=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    settings=json.loads(instruction.read_text(encoding='utf-8')) if instruction else {}
    if not isinstance(settings,dict):
        raise ValueError('Expected an object in .solder.json')
    now=datetime.now()
    stamp=now.strftime('%Y%m%d-%H%M%S-%f')
    if shared and root==BUNDLED:
        root=catalog_root(root,output)
        if root.is_symlink():
            raise ValueError(f'Symlink: {root}')
        root.mkdir(parents=True,exist_ok=True)
        page=root/'solder.html'
        with (root/'.page.lock').open('a+b') as lock:
            exclusive(lock)
            if page.is_symlink():
                raise ValueError(f'Symlink: {page}')
            if not page.exists():
                with page.open('x',encoding='utf-8') as stream:
                    stream.write(template)
            elif page.read_text(encoding='utf-8')!=template:
                raise ValueError(f'Different solder.html in {root}. Select a new output folder.')
    parent=root/'solder-exports' if shared else output
    if shared and parent.is_symlink():
        raise ValueError(f'Symlink: {parent}')
    directory=parent/('solder-'+stamp)
    directory.mkdir(parents=True,exist_ok=False)
    # A safe file name for catalog URLs even if the source contains # or ?.
    stem='board' if shared else board.stem
    copy=directory/(stem+'.kicad_pcb')
    shutil.copyfile(board,copy)
    digest=hashlib.sha256(copy.read_bytes())
    digest.update(json.dumps([str(board),settings],sort_keys=True).encode())
    key=uuid4().hex if shared else digest.hexdigest()
    settings['id']='pcb-assist-'+key
    title=settings.get('title') or board.stem
    if shared:
        title+=now.strftime(' · %Y-%m-%d %H:%M:%S')
    settings['title']=title
    data=helper.export(str(copy),settings)
    if data.get('format')!=1 or data.get('id')!=settings['id']:
        raise ValueError('Incompatible solder-helper format')
    payload=helper.dump(data)
    html=directory/(stem+'.solder.html')
    if not shared:
        # Keep local progress outside the common catalog's bulk reset.
        template=template.replace('"solder:"','"pcb-assist-solder:"')
    embedded='<script type="application/json" id="embedded">'+payload+'</script>'
    (directory/(stem+'.solder.json')).write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf-8')
    (directory/(stem+'.solder.js')).write_text('SOLDER_BOARD('+payload+');\n',encoding='utf-8')
    html.write_text(template.replace('<!--BOARD-->',embedded),encoding='utf-8')
    fit=[p for p in data['parts'] if not p['dnp'] and not p.get('wire')]
    check=[p['ref'] for p in fit if p['polar']['type']=='check']
    if shared:
        register(helper,root,directory,stem,title)
    return dict(html=str(html),title=title,id=data['id'],fit=len(fit),
                dnp=sum(bool(p['dnp']) for p in data['parts']),check=check)


if __name__=='__main__':
    root,board,output,instruction,shared=sys.argv[1:]
    result=export_board(Path(root),Path(board),Path(output),Path(instruction) if instruction else None,shared=='1')
    print(json.dumps(result,ensure_ascii=True))
