"""安装出错时恢复受管文件，临时副本仅用于当前操作。"""
from contextlib import contextmanager
from enum import Enum, auto
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile


class RestoreAction(Enum):
    SKIP = auto()
    REPLACE = auto()
    IF_ABSENT = auto()
    KEEP_BACKUP = auto()


@contextmanager
def rollback_on_failure(paths, *, restore=None):
    scratch = Path(tempfile.mkdtemp(prefix='feipi-install-'))
    saved = {}
    keep_scratch = False
    try:
        for index, path in enumerate(dict.fromkeys(paths)):
            copy = scratch/str(index)
            if path.is_symlink():
                copy.symlink_to(os.readlink(path))
            elif path.is_dir():
                shutil.copytree(path, copy, symlinks=True)
            elif path.is_file():
                shutil.copy2(path, copy)
            saved[path] = copy
        try:
            yield
        except BaseException:
            print('安装中断，正在还原受管文件。', file=sys.stderr)
            blocked = {}
            try:
                for path, copy in reversed(list(saved.items())):
                    action = restore(path) if restore is not None else RestoreAction.REPLACE
                    if action is RestoreAction.SKIP:
                        continue
                    if action is RestoreAction.KEEP_BACKUP or (
                        action is RestoreAction.IF_ABSENT and os.path.lexists(path)
                    ):
                        blocked[path] = copy
                        continue
                    if action is RestoreAction.REPLACE:
                        if path.is_symlink() or path.is_file():
                            path.unlink()
                        elif path.is_dir():
                            shutil.rmtree(path)
                    try:
                        if copy.is_symlink():
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.symlink_to(os.readlink(copy))
                        elif copy.is_dir():
                            shutil.copytree(copy, path, symlinks=True)
                        elif copy.is_file():
                            path.parent.mkdir(parents=True, exist_ok=True)
                            with copy.open('rb') as source, path.open('xb') as target:
                                shutil.copyfileobj(source, target)
                            shutil.copystat(copy, path)
                    except FileExistsError:
                        # 恢复时新出现的项目文件也应保留，继续处理其余路径。
                        blocked[path] = copy
            except Exception:
                keep_scratch = True
                print('自动还原未完成，临时副本保留在 '+str(scratch), file=sys.stderr)
                (scratch/'paths.json').write_text(json.dumps({str(path): copy.name for path, copy in saved.items()},
                                                            ensure_ascii=False, indent=2))
                raise
            recovery = {}
            for path, copy in blocked.items():
                print(f'回滚保留安装期间变化的项目路径：{path}', file=sys.stderr)
                if os.path.lexists(copy):
                    recovery[str(path)] = copy.name
            if recovery:
                keep_scratch = True
                manifest = scratch/'paths.json'
                manifest.write_text(json.dumps(recovery, ensure_ascii=False, indent=2))
                print(f'未能原位恢复的备份及路径对应表：{manifest}', file=sys.stderr)
            raise
    finally:
        if not keep_scratch:
            shutil.rmtree(scratch)
