"""Bound admission to the measurement queue by currently available host memory."""
from pathlib import Path
import threading
import time


def memory_available(path=Path('/proc/meminfo')):
    if not path.exists():
        return float('inf')
    line = next(s for s in path.read_text().splitlines() if s.startswith('MemAvailable:'))
    return int(line.split()[1]) / 1024**2


def wait_memory(reserve=16):
    while memory_available() < reserve:
        time.sleep(3)


def monitor(root, reserve):
    def record():
        cgroup = Path('/sys/fs/cgroup'+Path('/proc/self/cgroup').read_text().strip().split('::')[-1])
        with (root/f'memory-{time.time_ns()}.tsv').open('x', buffering=1) as log:
            print('timestamp\tavailable_gib\tgroup_mib\toom_total\tadmit', file=log)
            while True:
                available = memory_available()
                used = cgroup/'memory.current'
                mib = int(used.read_text())/1024**2 if used.is_file() else -1
                oom = next(s.split()[1] for s in Path('/proc/vmstat').read_text().splitlines()
                           if s.startswith('oom_kill '))
                print(f'{time.time():.0f}\t{available:.2f}\t{mib:.0f}\t{oom}\t{int(available >= reserve)}', file=log)
                time.sleep(2)
    threading.Thread(target=record, daemon=True).start()
