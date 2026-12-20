"""仅管理自动取证目录中的转写中间音频。独立下载与用户原件不走此入口。"""
from contextlib import contextmanager
from pathlib import Path
import re
import sys


_AUDIO = re.compile(r"\.(?:mp3|wav|m4a|webm|opus|ogg|aac|flac|weba|mka)(?:\.part(?:-Frag\d+)?)?$", re.I)


def intermediates(root):
    # 与正文、字幕、ASR 回执同级的音轨。目录必须属于单次取证，不接受任意媒体目录。
    text = root / "text"
    if text.is_symlink() or not text.is_dir():
        return
    for path in text.rglob("*"):
        if _AUDIO.search(path.name) and not path.is_symlink() and path.is_file():
            yield path


def discard(root, *, keep=(), rendered=False):
    """返回未能删除的文件数，供宿主的恢复流程重试。"""
    paths = set(intermediates(root))
    if rendered:
        paths.add(root / "rendered-audio.m4a")
    failed = 0
    for path in paths.difference(keep):
        try:
            if not path.is_symlink() and path.is_file() and path.resolve() == path:
                path.unlink(missing_ok=True)
        except OSError:
            failed += 1
    return failed


@contextmanager
def transcription(root, source, platform):
    root = Path(root).resolve()
    # 小红书取证器在全新输出目录生成的独立音轨，其余输入均由调用方保管。
    rendered = platform == "xiaohongshu" and str(source) == str(root / "rendered-audio.m4a")
    previous = set(intermediates(root))
    try:
        yield
    finally:
        if discard(root, keep=previous, rendered=rendered):
            print("transcription_audio_cleanup_pending", file=sys.stderr)
