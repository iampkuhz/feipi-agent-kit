"""脚本共用的实时进度与阶段计时。只向 stderr 输出，支持重叠阶段。"""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
from shutil import get_terminal_size
import subprocess
import sys
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
from time import monotonic, time_ns
from unicodedata import east_asian_width


def duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f'{minutes:02}:{seconds:02}'


def interactive(stream):
    return stream.isatty() and os.environ.get('TERM') != 'dumb'


def color(text, code, stream=None):
    if code and interactive(stream or sys.stdout) and 'NO_COLOR' not in os.environ:
        return f'\033[{code}m{text}\033[0m'
    return text


class Stage:
    def __init__(self, name, total, lock):
        self.name, self.total, self.lock = name, total, lock
        self.start, self.done = monotonic(), 0

    def advance(self, n=1):
        with self.lock:
            self.done += n

    def label(self, now):
        count = '' if self.total is None else f' {self.done}/{self.total}'
        return f'{self.name}{count} {duration(now - self.start)}'


class Progress:
    """with Progress() as p, p.stage('读取', total=10) as bar: ... bar.advance()"""
    def __init__(self, *, started=None, stream=None, overall_started=None):
        self.stream = stream or sys.stderr
        self.live = interactive(self.stream)
        self.start = monotonic() if started is None else started
        self.origin = self.start if overall_started is None else overall_started
        self.stop, self.lock = Event(), Lock()
        self.active, self.stages, self.counts = [], [], Counter()
        self.worker = Thread(target=self._tick, daemon=True)

    def __enter__(self):
        self.worker.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.worker.join()
        self.elapsed = monotonic() - self.start
        if self.live and self.active:
            print('\r\033[K', end='', file=self.stream, flush=True)

    def message(self, text):
        with self.lock:
            clear = '\r\033[K' if self.live else ''
            print(clear + text, file=self.stream, flush=True)
            if self.live and self.active:
                self._show()

    def count(self, key, n=1):
        with self.lock:
            self.counts[key] += n

    @contextmanager
    def stage(self, name, total=None):
        bar = Stage(name, total, self.lock)
        with self.lock:
            self.active.append(bar)
            self._show()
        ended = False
        try:
            yield bar
            ended = True
        finally:
            with self.lock:
                now = monotonic()
                self.active.remove(bar)
                self.stages.append(dict(name=name, seconds=round(now - bar.start, 3),
                                        done=bar.done, total=bar.total))
                mark = color('结束', 90, self.stream) if ended else color('中断', 31, self.stream)
                clear = '\r\033[K' if self.live else ''
                print(f'{clear}{mark} · {bar.label(now)}', file=self.stream, flush=True)
                if self.live and self.active:
                    self._show()

    def _tick(self):
        while not self.stop.wait(1 if self.live else 10):
            with self.lock:
                if self.active:
                    self._show()

    def _show(self):
        now = monotonic()
        line = ' · '.join([f'累计 {duration(now - self.origin)}', *(s.label(now) for s in self.active)])
        if self.live:
            width = get_terminal_size().columns - 1
            for i, char in enumerate(line):
                width -= 2 if east_asian_width(char) in 'WF' else 1
                if width < 0:
                    line = line[:i]
                    break
            print('\r\033[K' + color(line, 36, self.stream), end='', file=self.stream, flush=True)
        else:
            print(line, file=self.stream, flush=True)

    def record(self):
        elapsed = self.elapsed if hasattr(self, 'elapsed') else monotonic() - self.start
        return dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),
                    seconds=round(elapsed, 3), stages=self.stages, counts=dict(self.counts))


def save_record(directory, record, limit=20):
    """每次独立原子落盘，仅保留最近的计时摘要。调用者选择非敏感字段。"""
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile('w', encoding='utf-8', dir=directory, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(record, f, ensure_ascii=False)
            f.close()
            temp.replace(directory / f'record-{time_ns()}-{temp.name}.json')
        finally:
            temp.unlink(missing_ok=True)
    for old in sorted(directory.glob('record-*-tmp*.json'), reverse=True)[limit:]:
        old.unlink(missing_ok=True)


def history(directory):
    for path in sorted(Path(directory).glob('record-*-tmp*.json'), reverse=True):
        try:
            yield json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            continue


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='给单个命令显示进度和总用时')
    parser.add_argument('label')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error('缺少命令')
    with Progress() as progress, progress.stage(args.label):
        result = subprocess.run(args.command)
    print(f'{args.label} · {progress.elapsed:.2f}s', file=sys.stderr)
    sys.exit(result.returncode)
