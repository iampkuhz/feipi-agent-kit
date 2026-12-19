"""按单项或模块平均秒数分组。每个进程独立发现全部组件测试。"""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1] / 'components/multica/tests'
GROUPS = 4


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def partition(ids, seconds):
    if len(set(ids)) != len(ids) or len(ids) < GROUPS:
        raise ValueError('测试 ID 重复或用例不足，不能完整分组')
    groups = [set() for _ in range(GROUPS)]
    loads = [0.0] * GROUPS
    def weight(key):
        return max(0.001, seconds.get(key, seconds.get(key.split('.')[0], 0.1)))

    for key in sorted(ids, key=lambda k: (-weight(k), k)):
        slot = loads.index(min(loads))
        groups[slot].add(key)
        loads[slot] += weight(key)
    return groups, loads


def main(group):
    loader = unittest.TestLoader()
    tests = list(cases(loader.discover(str(TESTS))))
    if loader.errors:
        raise RuntimeError('\n'.join(loader.errors))
    weights = json.loads((HERE / 'multica-seconds.json').read_text())
    groups, loads = partition([t.id() for t in tests], weights)
    if group not in range(1, GROUPS + 1):
        raise ValueError('无效分组')
    selected = groups[group - 1]
    print(f'第 {group} 组，共 {len(selected)} 项，预计 {loads[group-1]:.1f} 秒', flush=True)
    suite = unittest.TestSuite(t for t in tests if t.id() in selected)
    options = {"durations": 20} if sys.version_info >= (3, 12) else {}
    result = unittest.TextTestRunner(**options).run(suite)
    return not result.wasSuccessful()


if __name__ == '__main__':
    sys.exit(main(int(sys.argv[1])))
