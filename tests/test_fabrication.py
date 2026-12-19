from pathlib import Path
import pytest
import fabrication as fab


def test_catalog():
    profiles = fab.profiles()
    assert len({p['id'] for p in profiles}) == len(profiles)
    assert {p['region'] for p in profiles} == {'US','EU','CN','RU'}
    for p in profiles:
        assert p['source'].startswith('https://')
        assert p['trace_mm'] > 0 and p['gap_mm'] > 0
        assert set(p['layers']) <= {2,4}


def test_slot():
    data = """M48
; #@! TF.FileFunction,Plated,1,2,PTH
METRIC
T1C1.000
%
G90
G05
T1
X10Y-11G85X10Y-9
G05
M30
"""
    holes = [(1.,10.,-11.,10.,-9.)]
    fab.check_drill(data, 'PTH', 2, holes)
    for bad in ('NPTH','X11Y-9','X10Y-8','X10Y-9G85',''):
        with pytest.raises(ValueError):
            fab.check_drill(data.replace('G85X10Y-9',bad), 'PTH', 2, holes)
    with pytest.raises(ValueError):
        fab.check_drill(data,'NPTH',2,holes)


def test_blocked(tmp_path):
    src = Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'
    report = fab.export(src,tmp_path,'oshpark')
    assert report['errors'] and not list(tmp_path.rglob('*.zip'))
    assert (tmp_path/'report.json').exists()


def test_export_and_tamper(tmp_path):
    import subprocess
    import sys
    from zipfile import ZipFile
    from assist import k
    src = Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'
    run = tmp_path/'route'
    subprocess.run([sys.executable,src.parents[2]/'grid2.py',src,run],check=True,timeout=120)
    board = run/src.name
    original = board.read_bytes()
    dest = tmp_path/'fab'
    report = fab.export(board,dest,'jlcpcb-2-1')
    assert not report['errors'] and board.read_bytes()==original
    assert report['clearance_drc_mm']==.1
    with ZipFile(dest/report['zip']) as z:
        assert not z.testzip()
        assert len([p for p in z.namelist() if p.endswith('.gbr')])==7
        assert all(p.endswith(('.drl','.gbr')) for p in z.namelist())
    work = dest/'snapshot'
    drills = fab.geometry(k.LoadBoard(str(work/src.name)),report['profile'],report)
    plots = work/'plots'
    mask = next(plots.glob('*F_Mask.gbr'))
    altered = mask.read_text().replace('Soldermask,Top','Soldermask,Bot')
    mask.rename(work/mask.name)
    with pytest.raises(ValueError,match='paths'):
        fab.verify(plots,2,drills,[])
    mask.write_text(altered)
    with pytest.raises(ValueError,match='X2'):
        fab.verify(plots,2,drills,[])
