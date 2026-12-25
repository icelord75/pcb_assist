"""Check launcher errors with substitute KiCad folders. Usage: launcher_check.py "PCB Assist.exe" x64-python.exe"""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile


def launch(exe,folder,kicad):
    env=dict(os.environ,KICAD10_BIN=str(kicad),TEMP=str(folder),TMP=str(folder))
    code=subprocess.run([str(exe),'--check'],env=env,timeout=120).returncode
    return code,(folder/'pcb-assist-start.log').read_text(encoding='utf-8')


def main(launcher,python):
    with tempfile.TemporaryDirectory(prefix='Проверка PCB ') as folder:
        folder=Path(folder)
        exe=folder/'app'/'PCB Assist.exe'
        (exe.parent/'src').mkdir(parents=True)
        shutil.copy2(launcher,exe)

        code,log=launch(exe,folder,folder/'missing')
        assert code==2 and 'KICAD10_BIN' in log,(code,log)

        kicad=folder/'kicad'
        kicad.mkdir()
        (kicad/'kicad-cli.exe').touch()
        raw=bytearray(Path(python).read_bytes())
        header=struct.unpack_from('<I',raw,0x3c)[0]
        assert raw[header:header+4]==b'PE\0\0' and struct.unpack_from('<H',raw,header+4)[0]==0x8664
        for machine,name in ((0xaa64,'ARM64'),(0x14c,'x86 (32-bit)')):
            struct.pack_into('<H',raw,header+4,machine)
            (kicad/'python.exe').write_bytes(raw)
            code,log=launch(exe,folder,kicad)
            assert code==4 and name in log and 'x86_64' in log,(code,log)

        (kicad/'python.exe').write_bytes(b'not a program')
        code,log=launch(exe,folder,kicad)
        assert code==3 and 'Windows error' in log,(code,log)

        # Real Python, but the application fails before it can open its own log.
        (exe.parent/'src/windows_check.py').write_text('import missing_library\n')
        code,log=launch(exe,folder,Path(python).parent)
        assert code==1 and 'missing_library' in log and 'exit code 1' in log,(code,log)

        (exe.parent/'src/windows_check.py').write_text('print("Старт")\n',encoding='utf-8')
        code,log=launch(exe,folder,Path(python).parent)
        assert code==0 and log.strip()=='Старт',(code,log)
    print('Launcher errors OK')


if __name__=='__main__':
    main(*sys.argv[1:])
