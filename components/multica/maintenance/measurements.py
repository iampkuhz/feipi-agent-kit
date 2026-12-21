"""复算发布采样或运行隔离回放。保留观测量，业务阈值与实际覆盖由验收方判定。"""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median


# 与 release_display.finish 同一口径。缺失的稀疏计数只用完整的终端汇总补证。
COUNTERS = ('cli', 'issues', 'tasks', 'reused', 'retries')
TOTAL = re.compile(r'^全程总耗时 .+? · 发布阶段 CLI 调用 (\d+) 次 · 工单 (\d+) 次'
                   r' · 角色任务 (\d+) 次 · 复用 (\d+) 次 · 重试 (\d+) 次$', re.M)


def observations(sample, index):
    raw = sample['apply']['counts']
    lines = TOTAL.findall(sample.get('stdout', ''))
    if len(lines) > 1:
        raise ValueError(f'样本 {index} 存在多份终端汇总')
    terminal = dict(zip(COUNTERS, map(int, lines[0]))) if lines else {}
    if (any(raw[k] != terminal[k] for k in raw.keys() & terminal.keys())
            or terminal.get('retries', sample['retries']) != sample['retries']):
        raise ValueError(f'样本 {index} 的终端汇总与原始计数冲突')
    counters = {k: raw.get(k, terminal.get(k)) for k in COUNTERS}
    if sum(counters[k] for k in ('tasks', 'issues') if counters[k] is not None) > counters['cli']:
        raise ValueError(f'样本 {index} 的分类调用超过 CLI 总数')
    sources = {k: 'apply.counts' if k in raw else 'stdout' for k, n in counters.items() if n is not None}
    return dict(observed=counters, counter_source=sources, missing_counters=[k for k, n in counters.items() if n is None])


def timing(sample, index):
    plan, apply = sample['plan'], sample['apply']
    wall, elapsed = sample['wall_seconds'], apply['seconds']
    phases = [p.get('seconds') for p in apply['phases']]

    def duration(value, bound):
        if value is None:
            return bound
        if type(value) not in (float, int) or not isfinite(value) or not 0 <= value <= bound:
            raise ValueError(f'样本 {index} 的阶段或墙钟耗时无效')
        return value

    if not wall or not elapsed:
        raise ValueError(f'样本 {index} 缺少全程或墙钟耗时')
    duration(wall, float('inf'))
    duration(elapsed, wall)
    # 发布阶段串行，阶段及全程各自四舍五入到毫秒。阶段内的并行工作只逐项核上界。
    recorded = [n for n in phases if n is not None]
    for order, phase in enumerate(apply['phases']):
        limit = duration(phase.get('seconds'), elapsed)
        if order == 0:
            limit = duration(plan.get('seconds'), limit)
        for stage in phase.get('stages', []):
            duration(stage.get('seconds'), limit)
    if sum(recorded) > elapsed + (len(recorded) + 1) * 0.0005:
        raise ValueError(f'样本 {index} 的串行阶段总时长超过全程')
    stamps = [datetime.fromisoformat(p['time']) for p in (plan, *apply['phases']) if p.get('time')]
    if stamps != sorted(stamps):
        raise ValueError(f'样本 {index} 的计划或阶段时间倒序')
    start, end = sample.get('start'), sample.get('end')
    if start and end:
        left, right = datetime.fromisoformat(start), datetime.fromisoformat(end)
        if right <= left or abs((right - left).total_seconds() - wall) > 0.002:
            raise ValueError(f'样本 {index} 的起止时间与墙钟不符')
        # 发布记录截到整秒，按秒比较。
        if any(not left.replace(microsecond=0) <= stamp <= right for stamp in stamps):
            raise ValueError(f'样本 {index} 的记录超出采样窗口')
    return dict(start=start, end=end, wall_seconds=wall, plan_seconds=plan.get('seconds'), phase_seconds=phases,
                plan_time=plan.get('time'), phase_times=[p.get('time') for p in apply['phases']])


def summarize(data):
    samples = data['samples']
    if not samples or not data['commit']:
        raise ValueError('缺少采样或实测提交')
    plans = [row['plan'] for row in samples]
    workspace, scope = plans[0]['workspace'], plans[0]['scope']
    seen, rows = set(), []
    for index, sample in enumerate(samples, 1):
        plan, apply = sample['plan'], sample['apply']
        for kind in ('plan', 'apply'):
            digest = sha256(json.dumps(sample[kind], ensure_ascii=False).encode()).hexdigest()
            if digest != sample[kind + '_sha256'] or digest in seen:
                raise ValueError(f'样本 {index} 的 {kind} 指纹不符或重复')
            seen.add(digest)
        if (not workspace or not scope or plan['workspace'] != workspace or plan['scope'] != scope
                or not plan['commit'] == apply['commit'] == data['commit']):
            raise ValueError(f'样本 {index} 的工作区、范围或提交不一致')
        if type(plan['changes']) is not int or plan['changes'] < 0:
            raise ValueError(f'样本 {index} 的变更数无效')
        phases = ['Plan', 'Apply', 'Verify'] if plan['changes'] else ['Plan']
        if ([p['name'] for p in apply['phases']] != phases
                or any(p['done'] is not True for p in apply['phases']) or (not plan['changes'] and sample['writes'])):
            raise ValueError(f'样本 {index} 的发布阶段未完成或与计划不符')
        if any(type(n) is not int or n < 0 for n in (sample['writes'], sample['retries'], *apply['counts'].values())):
            raise ValueError(f'样本 {index} 的动作计数无效')
        counts = Counter()
        for phase in apply['phases']:
            part = phase['counts']
            if any(type(n) is not int or n < 0 for n in part.values()):
                raise ValueError(f'样本 {index} 的阶段计数无效')
            calls, retries = part.get('cli', 0), part.get('retries', 0)
            # 重试也属于对应命令的调用，且同一阶段至少有一次初始调用。
            if part.get('issues', 0) + part.get('tasks', 0) > calls or (retries and retries >= calls):
                raise ValueError(f'样本 {index} 的阶段调用明细与 CLI 总数不符')
            counts.update(part)
        if dict(counts) != apply['counts'] or sample['retries'] != counts['retries']:
            raise ValueError(f'样本 {index} 的阶段计数与汇总不符')
        first = apply['phases'][0]
        matches = [n for n, p in enumerate(plans, 1) if p['stages'] == first['stages'] and p['counts'] == first['counts']]
        if not first['stages'] or matches != [index]:
            raise ValueError(f'样本 {index} 未唯一匹配计划')
        if any(s['total'] is not None and s['done'] != s['total'] for s in plan['stages']):
            raise ValueError(f'样本 {index} 存在未完成的盘点项')
        elapsed, calls = apply['seconds'], apply['counts']['cli']
        if calls < 1:
            raise ValueError(f'样本 {index} 的耗时或调用量无效')
        if (apply['success'] is not True or sample['errors'] != []
                or type(sample['exit_code']) is not int or sample['exit_code'] != 0):
            raise ValueError(f'样本 {index} 未成功完成')
        rows.append(dict(sample=index, seconds=elapsed, counts=apply['counts'], changes=plan['changes'],
                         stages=plan['stages'], matched_plan=matches[0], plan_key=plan.get('key'),
                         errors=sample['errors'], **timing(sample, index), **observations(sample, index),
                         writes=sample['writes'], retries=sample['retries'], exit_code=sample['exit_code'],
                         phases=phases, load_before=sample['load_before'],
                         load_after=sample['load_after'], plan_sha256=sample['plan_sha256'],
                         apply_sha256=sample['apply_sha256']))
    times = [row['seconds'] for row in rows]
    if 'median_seconds' in data and data['median_seconds'] != median(times):
        raise ValueError('声明的中位数与复算结果冲突')
    return dict(branch=data.get('branch'), sample_count=len(rows), workspace=workspace, scope=scope, commit=data['commit'], command=data['command'],
                samples=rows, median_seconds=median(times), range_seconds=[min(times), max(times)])


def replay(suite):
    """由标准 unittest 运行器记录实际用例。保留原始输出及每次发布的位置。"""
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO
    import unittest

    cases = []

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            cases.append(test.id())
            super().startTest(test)

    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    observations = []
    for line, text in enumerate(stdout.getvalue().splitlines(), 1):
        if text.startswith('{"case":'):
            row = json.loads(text)
            if row['case'] not in cases:
                raise ValueError('回放记录没有对应的测试用例')
            observations.append(dict(row, line=line))
    return dict(tests=result.testsRun, exit_code=int(not cases or not result.wasSuccessful()),
                skipped=[[test.id(), reason] for test, reason in result.skipped],
                cases=cases, observations=observations, stdout=stdout.getvalue(), stderr=stderr.getvalue())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('source', nargs='?', type=Path, help='含计划与发布原件的采样文件')
    mode.add_argument('--replay', action='store_true', help='在当前 Kit 中运行完整隔离发布测试并输出原件')
    args = parser.parse_args()
    if args.replay:
        import unittest
        tests = Path(__file__).resolve().parents[1] / 'tests'
        report = replay(unittest.defaultTestLoader.discover(str(tests), pattern='test_release*.py'))
        print(json.dumps(report, ensure_ascii=False))
        raise SystemExit(report['exit_code'])
    try:
        raw = args.source.read_bytes()
        result = summarize(json.loads(raw))
    except (KeyError, TypeError, IndexError, AttributeError, OSError, ValueError) as error:
        parser.error(f'无法复算采样，{error}')
    print(json.dumps(dict(source_sha256=sha256(raw).hexdigest(), **result), ensure_ascii=False))
