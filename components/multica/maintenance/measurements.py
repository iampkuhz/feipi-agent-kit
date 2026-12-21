"""只读复算一组发布采样。保留观测量，业务阈值与实际覆盖由验收方判定。"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import median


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
        counts = Counter()
        for phase in apply['phases']:
            if any(type(n) is not int or n < 0 for n in phase['counts'].values()):
                raise ValueError(f'样本 {index} 的阶段计数无效')
            counts.update(phase['counts'])
        if dict(counts) != apply['counts'] or sample['retries'] != counts['retries']:
            raise ValueError(f'样本 {index} 的阶段计数与汇总不符')
        first = apply['phases'][0]
        matches = [p for p in plans if p['stages'] == first['stages'] and p['counts'] == first['counts']]
        if not first['stages'] or matches != [plan]:
            raise ValueError(f'样本 {index} 未唯一匹配计划')
        if any(s['total'] is not None and s['done'] != s['total'] for s in plan['stages']):
            raise ValueError(f'样本 {index} 存在未完成的盘点项')
        elapsed, calls = apply['seconds'], apply['counts']['cli']
        if (type(elapsed) not in (int, float) or not isfinite(elapsed) or not 0 < elapsed <= sample['wall_seconds']
                or type(calls) is not int or calls < 1):
            raise ValueError(f'样本 {index} 的耗时或调用量无效')
        if apply['success'] is not True or sample['errors'] or sample['exit_code'] != 0:
            raise ValueError(f'样本 {index} 未成功完成')
        rows.append(dict(sample=index, seconds=elapsed, counts=apply['counts'], changes=plan['changes'],
                         stages=plan['stages'],
                         writes=sample['writes'], retries=sample['retries'], exit_code=sample['exit_code'],
                         phases=phases, load_before=sample['load_before'],
                         load_after=sample['load_after'], plan_sha256=sample['plan_sha256'],
                         apply_sha256=sample['apply_sha256']))
    times = [row['seconds'] for row in rows]
    return dict(workspace=workspace, scope=scope, commit=data['commit'], command=data['command'],
                samples=rows, median_seconds=median(times), range_seconds=[min(times), max(times)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='含计划与发布原件的采样文件')
    args = parser.parse_args()
    try:
        raw = args.source.read_bytes()
        result = summarize(json.loads(raw))
    except (KeyError, TypeError, IndexError, AttributeError, OSError, ValueError) as error:
        parser.error(f'无法复算采样，{error}')
    print(json.dumps(dict(source_sha256=sha256(raw).hexdigest(), **result), ensure_ascii=False))
