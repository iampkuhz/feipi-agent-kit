"""已核实的来源和执行结果。调用方必须先核对原系统，不能以填写字段代替授权。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re


def text(value):
    return isinstance(value, str) and bool(value.strip())


def digest(content):
    return sha256(content.encode('utf-8')).hexdigest()


def current_sources(sources):
    """每个定位只认本次回查的最高修订。相同修订不得有两份不同的原件。"""
    latest = {}
    for row in sources:
        if (not isinstance(row, dict) or not text(row.get('ref'))
                or type(row.get('revision')) is not int or row['revision'] < 0):
            raise ValueError('缺少原始来源定位或修订')
        ref = row['ref']
        if ref not in latest or row['revision'] > latest[ref]['revision']:
            latest[ref] = row
    for row in sources:
        last = latest[row['ref']]
        if row['revision'] == last['revision'] and row != last:
            raise ValueError('同一来源的当前修订有冲突，须重新回查')
    for row in latest.values():
        if (not text(row.get('author_id')) or not text(row.get('sha256'))
                or not re.fullmatch('[0-9a-f]{64}', row['sha256'])
                or (row.get('author_type') == 'member' and row.get('mode') not in ('quote', 'summary'))
                or not isinstance(row.get('decisions'), list)
                or any(not isinstance(d, dict) or not all(text(d.get(k)) for k in ('action', 'scope', 'version'))
                       for d in row['decisions'])):
            raise ValueError('原始来源缺少身份、指纹或决定范围')
    return [latest[ref] for ref in sorted(latest)]


def matches(item, original, decision, kind):
    if not isinstance(item, dict) or item.get('kind') != kind:
        return False
    if (item.get('ref') != original['ref'] or type(item.get('revision')) is not int
            or item['revision'] != original['revision']
            or any(item.get(k) != decision[k] for k in ('action', 'scope', 'version'))
            or any(item.get(k, True) is not True for k in ('direct', 'verified', 'current'))):
        return False
    if 'quote' in item:
        return (original.get('mode') == 'quote' and 'summary' not in item and text(item['quote'])
                and digest(item['quote']) == original['sha256'])
    # 受限摘要仅用于展示。动作取自另行回查的原件。
    summary = item.get('summary')
    return (original.get('mode') == 'summary' and text(summary) and summary == summary.strip()
            and len(summary.splitlines()) == 1 and not summary.startswith('>')
            and digest(summary) == original.get('summary_sha256') != original['sha256'])


def matches_for(record, action, scope=None, kinds=('user',), *, sources=(), ref=None, boundary=False):
    scope = scope or record.get('scope')
    version = record.get('version')
    if not text(scope) or not text(version) or not text(action):
        return
    if action in ('authorize', 'implement', 'accept', 'revise') and source(
            record, 'deny', scope, ('user', 'rule'), sources=sources):
        return
    if scope != record.get('scope') and action in ('authorize', 'implement') and source(
            record, 'prerequisite', scope, ('fact',), sources=sources):
        return
    for original in current_sources(sources):
        if ref is not None and original['ref'] != ref:
            continue
        kind = {'member': 'user', 'policy': 'rule', 'system': 'fact'}.get(original.get('author_type'))
        author = original.get('author_id')
        if kind not in kinds or (kind == 'user' and author != record.get('decider')):
            continue
        for decision in original.get('decisions') or []:
            if (decision.get('scope') != scope or decision.get('version') != version
                    or decision.get('action') != action):
                continue
            if action == 'review' and 'artifact' in decision and decision['artifact'] != record.get('artifact'):
                continue
            if action in ('accept', 'revise', 'implement') and (
                    not text(record.get('artifact')) or decision.get('artifact') != record['artifact']):
                continue
            # 交接漏抄不得抹掉原件中仍适用的硬边界。修改请求能阻止结案，执行仍须核实决定。
            if action in ('deny', 'review', 'prerequisite') or (action == 'revise' and boundary) or any(
                    matches(item, original, decision, kind) for item in record.get('origins') or []):
                yield dict(decision, ref=original['ref'], kind=kind, author_id=author,
                           revision=original['revision'])


def source(record, action, scope=None, kinds=('user',), **options):
    return next(matches_for(record, action, scope, kinds, **options), None)


def reviews(record, sources):
    return list(matches_for(record, 'review', kinds=('user', 'rule'), sources=sources))


def authority(record, sources=()):
    permit = source(record, 'authorize', sources=sources, ref=record.get('authority'))
    review = reviews(record, sources)
    wait = source(record, 'prerequisite', kinds=('fact',), sources=sources)
    denied = source(record, 'deny', kinds=('user', 'rule'), sources=sources)
    revise = source(record, 'revise', sources=sources, boundary=True)
    return dict(authorized=bool(permit), scope=record.get('scope'), version=record.get('version'),
                authority=permit['ref'] if permit else None,
                human_stop=bool(review), review_source=review[0]['ref'] if review else None,
                review_sources=sorted({r['ref'] for r in review}),
                restriction=denied['ref'] if denied else None,
                revision_source=revise['ref'] if revise else None,
                prerequisite=wait['ref'] if wait else None)


def bound_decisions(record, action, sources):
    decision = record.get('decision') or {}
    if (action not in ('accept', 'revise', 'implement') or decision.get('action') != action
            or decision.get('current') is not True or decision.get('version') != record.get('version')
            or decision.get('actor_type') != 'member' or not text(record.get('decider'))
            or decision.get('member') != record['decider'] or not text(decision.get('comment_id'))
            or not text(record.get('artifact')) or decision.get('artifact') != record['artifact']):
        return []
    scope = 'implement' if action == 'implement' else record.get('scope')
    answers = list(matches_for(record, action, scope, sources=sources))
    bound = [a for a in answers if a['ref'] == decision['comment_id']]
    # 当前回执必须能定位。逐项验收可由同一决定人对同版产物的多条已核实评论共同覆盖。
    return answers if bound and action == 'accept' else bound


def pending_reviews(record, sources, answers):
    requests = reviews(record, sources)
    if not answers:
        return requests
    # 同版多项确认只扣除已明确覆盖的事项。
    if len({r.get('question') for r in requests}) <= 1 and all('questions' not in a for a in answers):
        return []
    covered = {q for row in answers if isinstance(row.get('questions'), list)
               for q in row['questions'] if text(q)}
    return [r for r in requests if r.get('question') not in covered]


def decided(record, action, sources=()):
    answers = bound_decisions(record, action, sources)
    if not answers or action == 'revise':
        return bool(answers)
    # 实施许可不能替代方案验收。原件中另有明确的同版验收时才扣除停点。
    if action == 'implement':
        answers = list(matches_for(record, 'accept', sources=sources))
    return not pending_reviews(record, sources, answers)


def independent_passed(record, review):
    return bool(review and review.get('passed') is True and text(review.get('evidence'))
                and text(record.get('operator')) and text(review.get('reviewer'))
                and review['reviewer'] != record['operator']
                and text(record.get('artifact')) and review.get('artifact') == record['artifact']
                and review.get('version') == record.get('version'))


def label(value):
    if not text(value) or len(value) > 40 or re.search(r'[\r\n\[\]<>@*\x60]|mention://', value):
        raise ValueError('须用短且脱敏的角色或决定名称')
    return value


# 状态和影响使用枚举，避免把计划写成已经上线的结论。
RESULTS = {
    'unpublished': ('线上未发布，相关变更尚未生效', '核对发布条件并继续交付'),
    'unbound': ('已发布，目标尚未关联', '核对目标关联与影响范围'),
    'unverified': ('线上验收未完成', '核对验收结果和回执'),
    'unknown': ('执行结果未确认，已停止重发', '核对原操作和实际副作用'),
    'recovered': ('已查回原操作，未重复执行', '按原卡已授权范围继续'),
    'decision': ('当前阶段需明确决定，后续动作暂停', '核对原卡决定后续接'),
    'delivered': ('约定范围内的交付已验收', '保留交付证据'),
}


def report(record, sources=()):
    observed = record['observed']
    actual = observed['status']
    owner = label(record['owner'])
    result = record['result']
    if (not text(observed.get('evidence')) or not text(record.get('issue'))
            or observed.get('issue') != record['issue'] or observed.get('version') != record.get('version')
            or not text(record.get('version')) or result not in RESULTS
            or actual not in {'todo', 'in_progress', 'blocked', 'in_review', 'done'}
            or observed.get('owner') != owner or record.get('status') != actual):
        raise ValueError('任务、版本、实测状态或责任人不一致')
    if observed.get('stage') != result or (actual == 'done') != (result == 'delivered'):
        raise ValueError('摘要与实测阶段不符')
    if result == 'recovered' and (not text(observed.get('receipt')) or observed.get('replayed') is not False):
        raise ValueError('未核实原回执')
    if actual == 'blocked' and (record.get('progress') or observed.get('progress')):
        raise ValueError('阻塞首屏不得列出已完成事项')
    if len(record.get('progress') or []) > 1:
        raise ValueError('首屏最多一项新增进展')
    auth = authority(record, sources)
    if result == 'delivered':
        if auth['human_stop'] and not decided(record, 'accept', sources):
            raise ValueError('实测完成与人工停点冲突，须核实本版本有权人的验收决定')
        if record.get('independent') is not False and not independent_passed(record, observed.get('review')):
            raise ValueError('须核实独立复核结果，不向用户转派')
        if (observed.get('accepted') is not True or not auth['authorized']
                or auth['prerequisite'] or auth['revision_source'] or record.get('remaining')):
            raise ValueError('须核实授权、未完成阶段或验收证据')
    elif auth['human_stop'] and not decided(record, 'accept', sources) and result == 'recovered':
        raise ValueError('查回执行不能解除人工停点，须核实决定')
    impact, action = RESULTS[result]
    ask = '无需用户操作'
    if result == 'decision':
        reasons = pending_reviews(record, sources, bound_decisions(record, 'accept', sources))
        if not reasons or actual not in ('in_review', 'blocked'):
            raise ValueError('缺少本版本、本动作的原始审批依据')
        prompts = {(label(r.get('question')), label(r['ref'])) for r in reasons}
        ask = '。'.join(f'需用户决定是否{q}，依据 {ref}' for q, ref in sorted(prompts))
    elif record.get('request') or record.get('question'):
        raise ValueError('不能附加审批要求')
    if actual == 'blocked' and observed.get('wait'):
        wait = observed['wait']
        fields = [label(wait[k]) for k in ('missing', 'impact', 'provider', 'source', 'condition', 'stage')]
        missing, effect, provider, entry, trigger, stage = fields
        return (f'**blocked · 缺{missing}，{effect}。** {provider}在{entry}提供依据。'
                f'{owner}在{trigger}时核对，符合后恢复 {stage}。{ask}。')
    return f'**{impact}。** 原卡为 {actual}。{owner}负责{action}。{ask}。'


def verify(record, body, sources=()):
    if body != report(record, sources):
        raise ValueError('首屏与已核实执行记录不一致')
    return body


def verify_intake(record, sources, body):
    """仅比对用户来源段的传递保真度，不从正文选动作。"""
    indexed = {s['ref']: s for s in current_sources(sources)}
    blocks = {}
    for item in record.get('origins') or []:
        if item.get('kind') != 'user':
            continue
        row = indexed.get(item.get('ref'))
        if (not row or row.get('author_type') != 'member' or not text(record.get('decider'))
                or row.get('author_id') != record['decider'] or item.get('version') != record.get('version')
                or not any(matches(item, row, d, 'user') for d in row['decisions'])):
            raise ValueError('用户来源未对应当前原件，请核实或移入派生内容')
        ref = row['ref']
        index = f"{ref} · r{row['revision']} · {record['version']}"
        if 'quote' in item:
            quote = '\n'.join('> ' + line for line in item['quote'].split('\n'))
            block = f'**逐字原文** {index}\n\n{quote}'
        else:
            block = f"**受限来源摘要** {index}\n\n{item['summary']}"
        if blocks.setdefault(ref, block) != block:
            raise ValueError('同一来源重复且内容冲突')
    required = {ref for ref, row in indexed.items()
                if row.get('author_type') == 'member' and row['author_id'] == record.get('decider')
                and any(d['version'] == record.get('version') for d in row['decisions'])}
    if required - blocks.keys():
        raise ValueError('用户来源段漏交了本版原件')
    expected = '## 用户来源\n\n' + '\n\n'.join(blocks.values())
    sections = re.split(r'(?m)(?=^## )', body)
    actual = [part.rstrip('\n') for part in sections if part.startswith('## 用户来源\n')]
    if not blocks or actual != [expected.rstrip('\n')]:
        raise ValueError('用户来源段缺失、重复或与回查不符')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('authority', 'report', 'verify'))
    parser.add_argument('record', type=Path)
    parser.add_argument('--body', type=Path)
    parser.add_argument('--sources', type=Path, help='本次独立回查的来源清单，不能使用交接稿代替')
    args = parser.parse_args()
    data = json.loads(args.record.read_text(encoding='utf-8'))
    sources = json.loads(args.sources.read_text(encoding='utf-8')) if args.sources else []
    if not isinstance(sources, list):
        parser.error('来源清单必须是数组')
    if args.action == 'authority':
        if args.body:
            verify_intake(data, sources, args.body.read_text(encoding='utf-8'))
        print(json.dumps(authority(data, sources), ensure_ascii=False))
    elif args.action == 'report':
        print(report(data, sources))
    else:
        if not args.body:
            parser.error('verify 需要 --body')
        verify(data, args.body.read_text(encoding='utf-8').removesuffix('\n'), sources)


if __name__ == '__main__':
    main()
