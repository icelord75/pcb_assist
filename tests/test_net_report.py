"""What the report tells about the answers: on a small board, in the page and in the app."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pcbnew as k
import pytest

import net_answers
import net_report
from test_class_widths import board, draw
from test_power_vias import crossing
from test_replace_parts import zone

ROOT = Path(__file__).resolve().parents[1]


def rows(path, nets, change=None, **options):
    b = k.LoadBoard(str(path))
    if change:
        change(b)
    return net_report.audit(b, dict(options, nets=nets))['nets']


def test_a_narrow_place_has_its_pads_and_what_it_carries(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', 1.35, 3, 4, 3, 12), ('VCC', .3, 3, 12, 3, 14), ('VCC', .5, 3, 14, 3, 16), ('VCC', 1.35, 3, 4, 8, 4))
    row = rows(path, {'VCC': dict(amps=3)})['VCC']
    assert (row['state'], row['need'], row['total'], row['below'], row['weakest']) == ('short', dict(outer=1.35), 17, 4, .3)
    assert .9 < row['amps'] < 1.1
    spot, = row['places']       # the two touch each other
    assert (spot['width'], spot['mm'], spot['pads'], spot['tight'], spot['locked'], spot['layer']) == (.3, 4, ['D.1'], False, False, 'F.Cu')
    assert len(spot['lines']) == 2
    # The report of the widths tells the same.
    import power
    old = power.audit(k.LoadBoard(str(path)), {'VCC': 1.35})['VCC']
    assert (old['total'], old['below'], old['minimum']) == (17, 4, .3)
    assert rows(path, {'VCC': dict(width_mm=.3)})['VCC']['state'] == 'full'


def test_apart_and_tight(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', .2, 3, 4, 3, 6), ('VCC', 1, 3, 6, 3, 14), ('VCC', .3, 3, 14, 3, 16), ('SIG', .2, 3.65, 5, 3.65, 5.9))
    def lock(b):
        next(t for t in b.GetTracks() if t.GetWidth() == k.FromMM(.3)).SetLocked(True)
    row = rows(path, {'VCC': dict(width_mm=1)}, lock)['VCC']
    assert [(p['width'], p['pads'], p['tight'], p['locked']) for p in row['places']] == [(.2, ['C.1'], True, False), (.3, ['D.1'], False, True)]


def test_every_answer_has_a_row_and_the_short_ones_come_first(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', .2, 3, 4, 3, 16), ('SIG', .2, 4, 10, 16, 10))
    found = rows(path, {'ALONE': dict(amps=1), 'SIG': 'unknown', 'VCC': dict(amps=3)})
    assert [(net, row['state']) for net, row in found.items()] == [('VCC', 'short'), ('ALONE', 'none'), ('SIG', 'unknown')]
    assert found['SIG']['need'] == {} and found['SIG']['weakest'] == .2 and found['SIG']['amps'] > .5     # nothing asked, but it tells what it has
    assert found['ALONE']['amps'] is None
    assert rows(path, {'SIG': 'usual', 'GONE': 'unknown'})['SIG']['state'] == 'usual'
    assert rows(path, {'VCC': dict(amps=30)})['VCC']['state'] == 'area'
    thick = rows(path, {'SIG': 'unknown'}, copper=dict(outer=70))['SIG']['amps']
    assert thick > 1.5*found['SIG']['amps']
    with pytest.raises(ValueError):
        rows(path, {'SIG': 3})


def test_an_area_carries_what_a_thin_track_in_it_does_not(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', .2, 2, 6, 2, 12), ('VCC', .2, 2, 12, 2, 16))
    def pour(b):
        zone(b, 'VCC', 1, 3, 4, 10)
        k.ZONE_FILLER(b).Fill(b.Zones())
    row = rows(path, {'VCC': dict(amps=3)}, pour)['VCC']
    assert row['zone'] and (row['total'], row['poured'], row['below']) == (10, 6, 4)
    row = rows(draw(board(tmp_path/'b'), ('VCC', .2, 2, 6, 2, 12)), {'VCC': dict(amps=30)}, pour)['VCC']
    assert row['state'] == 'full' and row['weakest'] is row['amps'] is None


def test_inner_layers_need_more(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', 1.35, 3, 4, 3, 10), ('VCC', 1.35, 3, 10, 3, 16))
    def four(b):
        b.SetCopperLayerCount(4)
        list(b.GetTracks())[1].SetLayer(k.In1_Cu)
    said = dict(copper=dict(outer=35, inner=35))
    row = rows(path, {'VCC': dict(amps=3)}, four, **said)['VCC']
    assert row['need']['outer'] == 1.35 < row['need']['inner'] and row['below'] == 6
    assert [p['layer'] for p in row['places']] == ['In1.Cu'] and row['amps'] < 2
    row = rows(path, {'VCC': dict(amps=8)}, lambda b: b.SetCopperLayerCount(4), **said)['VCC']
    assert row['need']['inner'] is None and row['state'] == 'short'       # nothing of it is inside


def test_vias_with_too_thin_a_wall(tmp_path):
    path, _ = crossing(tmp_path/'a')
    row = rows(path, {'SIG': dict(width_mm=1)})['SIG']
    assert (row['state'], row['below'], row['vias']) == ('short', 0, 1)
    assert [(v['xy'], v['count'], v['have']) for v in row['small']] == [([10, 10], 1, .3)] and row['small'][0]['need'] > .5
    path, _ = crossing(tmp_path/'b', drill=.6, size=1)
    assert rows(path, {'SIG': dict(width_mm=1)})['SIG']['state'] == 'full'


def test_inner_layers_count_without_their_copper_in_the_answer(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', 1.35, 3, 4, 3, 10), ('VCC', .4, 3, 10, 3, 16), ('SIG', .3, 4, 10, 10, 10), ('SIG', .4, 10, 10, 16, 10))
    def four(b):
        b.SetCopperLayerCount(4)
        for t in b.GetTracks():
            if t.GetWidth() == k.FromMM(.4):
                t.SetLayer(k.In1_Cu)
    row = rows(path, {'VCC': dict(amps=3)}, four)['VCC']
    assert row['need']['inner'] > 3 and (row['state'], row['below'], row['share']) == ('short', 6, 50)
    row = rows(path, {'SIG': 'unknown'}, four, copper=dict(outer=35, inner=17.5))['SIG']      # both numbers belong to the inner track
    assert row['weakest'] == .4 and row['amps'] == round(net_report.carries(.4, 'inner', dict(copper=dict(inner=17.5))), 2) < .5


@pytest.mark.parametrize('project', (False, True))
def test_room_means_the_clearance_of_the_board(tmp_path, project):
    path = draw(board(tmp_path/'a'), ('VCC', .3, 3, 6, 3, 14), ('SIG', .2, 3.75, 9, 3.75, 11))      # .15 mm beside a track of 1 mm
    file = path.with_suffix('.kicad_pro')
    if project:
        file.write_text(json.dumps(dict(net_settings=dict(classes=[dict(name='Default', clearance=.1, track_width=.2)]))))
    else:
        file.unlink(missing_ok=True)
    def least(b):
        b.GetDesignSettings().m_MinClearance = k.FromMM(.2 if project else 0)
    assert rows(path, {'VCC': dict(width_mm=1)}, least)['VCC']['places'][0]['tight']


@pytest.mark.parametrize('beside, tight', ((((10, 15.5), (10, 17)), False), (((9, 11.5), (11, 11.5)), True)))
def test_an_arc_is_no_straight_line(tmp_path, beside, tight):
    path = draw(board(tmp_path/'a'), ('SIG', .2, *beside[0], *beside[1]))
    def bend(b):
        arc = k.PCB_ARC(b)
        arc.SetStart(k.VECTOR2I_MM(6, 16)); arc.SetMid(k.VECTOR2I_MM(10, 12)); arc.SetEnd(k.VECTOR2I_MM(14, 16))
        arc.SetWidth(k.FromMM(.3))
        arc.SetNet(b.FindNet('VCC'))
        b.Add(arc)
        line = net_report.points(arc)
        assert line[0] == (6000000, 16000000) and line[-1] == (14000000, 16000000)
        assert all(abs(((x/1e6-10)**2+(y/1e6-16)**2)**.5-4) < .001 and y < 16.001e6 for x, y in line)
    assert rows(path, {'VCC': dict(width_mm=1)}, bend)['VCC']['places'][0]['tight'] is tight


def test_a_track_that_leaves_the_area_on_its_way_is_narrow(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', .2, 3, 7, 3, 15))
    def pour(b):
        zone(b, 'VCC', 1, 3, 4, 10)
        zone(b, 'VCC', 1, 11.5, 4, 18)
        k.ZONE_FILLER(b).Fill(b.Zones())
    assert rows(path, {'VCC': dict(amps=3)}, pour)['VCC']['below'] == 8
    path = draw(board(tmp_path/'b'), ('VCC', .2, 3, 5, 9, 5))
    def comb(b):      # both ends and the middle lie in one area, two gaps between them
        area = zone(b, 'VCC', 1, 3, 11, 10)
        poly = k.SHAPE_POLY_SET()
        poly.NewOutline()
        for x, y in ((1, 3), (4, 3), (4, 8), (5.5, 8), (5.5, 3), (6.5, 3), (6.5, 8), (8, 8), (8, 3), (11, 3), (11, 10), (1, 10)):
            poly.Append(k.FromMM(x), k.FromMM(y))
        area.SetOutline(poly)
        k.ZONE_FILLER(b).Fill(b.Zones())
    row = rows(path, {'VCC': dict(amps=3)}, comb)['VCC']
    assert row['zone'] and (row['poured'], row['below']) == (0, 6)


def test_one_odd_object_does_not_take_the_other_nets_away(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', .2, 3, 4, 3, 16), ('SIG', .2, 4, 10, 16, 10))
    def odd(b):
        next(t for t in b.GetTracks() if t.GetNetname() == 'SIG').SetWidth(0)
        for item in [d for d in b.GetDrawings() if d.GetLayer() == k.Edge_Cuts][:1]:
            b.Delete(item)
    found = rows(path, {'VCC': dict(amps=3), 'SIG': dict(amps=1)}, odd)
    assert found['VCC']['state'] == found['SIG']['state'] == 'short' and found['SIG']['weakest'] == found['SIG']['amps'] == 0


def test_a_net_of_an_area_alone_is_no_failure(tmp_path):
    path = board(tmp_path/'a')
    def pour(b, fill=True):
        zone(b, 'VCC', 1, 1, 6, 19)
        if fill:
            k.ZONE_FILLER(b).Fill(b.Zones())
    row = rows(path, {'VCC': dict(amps=30)}, pour)['VCC']
    assert (row['state'], row['total'], row['share']) == ('full', 0, None)
    assert rows(path, {'VCC': dict(amps=30)}, lambda b: pour(b, False))['VCC']['state'] == 'none'     # no copper in it


def test_specks_and_the_share(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', 1.35, 3, 4, 3, 9.19), ('VCC', .1, 3, 6, 3, 6.0004), ('SIG', .2, 4, 10, 4.0004, 10))
    found = rows(path, {'VCC': dict(amps=3), 'SIG': dict(amps=1)})
    assert (found['VCC']['state'], found['VCC']['share'], found['VCC']['weakest']) == ('full', 100, 1.35)       # 5.19/5.19*100 is 99.99...
    assert found['SIG']['state'] == 'none'
    path = draw(board(tmp_path/'b'), ('VCC', 1.35, 3, 4, 3, 16), ('VCC', .2, 3, 4, 3.01, 4))
    row = rows(path, {'VCC': dict(amps=3)}, lambda b: [t.SetLocked(True) for t in b.GetTracks()])['VCC']
    assert (row['state'], row['share'], row['locked']) == ('short', 99, .01)


def test_the_table_of_widths_skips_what_is_told_already():
    asked = dict(nets=dict(A=dict(need=dict(outer=1.35)), B=dict(need=dict(outer=5, inner=None)), C=dict(need={}), D=dict(need=dict(outer=1.35, inner=3.5))))
    told = lambda net, mm: net_answers.told(asked, net, mm)
    assert told('A', 1.35) and told('D', 3.5)
    assert not any((told('A', 1), told('B', 5), told('C', .3), told('GONE', 1), net_answers.told(None, 'A', 1.35)))


def report(path, out, profile):
    file = out.with_name(out.name+'.json')
    file.write_text(json.dumps(profile))
    done = subprocess.run([sys.executable, '-B', ROOT/'src/assist.py', path, out, '--profile', file, '--base', path], capture_output=True, text=True)
    assert done.returncode in (0, 2), done.stderr
    return json.loads((out/'metrics.json').read_text()), done.stdout


def test_the_report(tmp_path):
    path = draw(board(tmp_path/'a'), ('VCC', .2, 3, 4, 3, 16), ('SIG', .2, 4, 10, 16, 10))
    plain, _ = report(path, tmp_path/'plain', {})
    assert 'asked' not in plain['active'] and not (tmp_path/'plain/asked.json').exists()     # nobody was asked
    said = dict(important_nets=dict(nets={'VCC': dict(amps=3), 'SIG': 'unknown'}), power_widths={'VCC': 1.35})
    data, _ = report(path, tmp_path/'said', said)
    asked = data['active']['asked']
    assert (asked['rise'], asked['copper']['outer']) == (10, 35) and asked['nets']['VCC']['state'] == 'short'
    assert data['base']['asked'] == asked == json.loads((tmp_path/'said/asked.json').read_text())
    data, told = report(path, tmp_path/'bad', dict(important_nets=dict(nets={'VCC': 3})))
    assert 'asked' not in data['active'] and 'the answer for VCC cannot be used' in told      # a damaged profile stops no check


def test_the_page_speaks_every_language(tmp_path):
    page = (ROOT/'assets/report.html').read_text()
    phrases = json.loads(re.search(r'const phrases = (\{.*?\n\});', page, re.S)[1])
    assert all(len(words) == 3 and all(words) for words in phrases.values())
    part = page[page.index('const asked=b.asked'):page.index('const rails=')]
    texts = [text for call in re.findall(r"uiText\((?:p\.locked\?)?((?:'[^']*'[?:]?|p\.tight\?)+)\)", part) for text in re.findall(r"'([^']*)'", call)]
    assert len(texts) > 20 and 'место есть' in texts
    for text in texts:
        left = re.sub('|'.join(sorted(map(re.escape, phrases), key=len, reverse=True)), '', text)
        assert not re.search('[а-яё]', left, re.I), text
    if node := shutil.which('node'):
        script = tmp_path/'page.js'
        script.write_text(re.search(r"<script>\n'use strict';(.*?)</script>", page, re.S)[1].replace('/*BOARD*/', '{}'))
        subprocess.run([node, '--check', script], check=True)
