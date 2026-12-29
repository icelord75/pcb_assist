import os
import subprocess
import sys


def test_languages_and_animation():
    script="""
from PyQt6.QtWidgets import QApplication
from local_wizard import Preview, strings, selections
app=QApplication([])
assert len(set(strings(lang)['title'] for lang in ('RU','EN','DE','ZH')))==4
assert selections('U1 U2, U3','U1 U2; U3 U4')[1]==[['U1','U2'],['U3','U4']]
w=Preview(dict(contours=[],parts={'U1':dict(box=[1,2,6,8],xy=[1,2])}))
w.show()
move={'U1':dict(start=[1,2,0],target=[4,5,180])}
w.animate(move)
w.frame(.5)
assert w.parts['U1'].rotation()==-90 or w.parts['U1'].rotation()==90
w.frame(1)
assert w.parts['U1'].pos().x()==3
w.reset()
assert w.parts['U1'].pos().x()==0
"""
    subprocess.run([sys.executable,'-B','-c',script],check=True,env=dict(os.environ,QT_QPA_PLATFORM='offscreen'))
