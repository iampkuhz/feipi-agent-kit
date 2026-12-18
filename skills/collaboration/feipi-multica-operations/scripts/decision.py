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
                or not isinstance(row.get('decisions'), list) or not isinstance(row.get('history', []), list)
                or any(not isinstance(d, dict) or not all(text(d.get(k)) for k in ('action', 'scope', 'version'))
                       for d in row['decisions'] + row.get('history', []))):
            raise ValueError('原始来源缺少身份、指纹或决定范围')
    return [latest[ref] for ref in sorted(latest)]


def general_sources(sources, issue, workflow):
    """委派和换列共用同一来源边界。文件与条文的实际适用性由运行方独立回查。"""
    expected = {}
    for row in current_sources(sources):
        if row['author_type'] == 'member':
            if row['ref'] == issue and row['decisions'] and row['revision'] != 0:
                raise ValueError('编辑人身份未核实，不能沿用建卡人决定')
            expected[row['ref']] = (row['author_id'], row['revision'], row['sha256'])
        if row['author_type'] == 'policy':
            if any(d['action'] == 'independent' for d in row['decisions']):
                if not policy_clause(row, workflow) or row['document_sha256'] == workflow:
                    raise ValueError('须重新核对独立复核条文及所属文件，不能用工作流替代')
            elif row['sha256'] != workflow:
                raise ValueError('须重新核对当前强制规则')
    return expected


def policy_clause(row, workflow):
    document = row.get('document_sha256')
    return (text(document) and bool(re.fullmatch('[0-9a-f]{64}', document))
            and row['sha256'] not in (document, workflow))


def same_action(item, decision):
    return all(item.get(k) == decision[k] for k in ('action', 'scope', 'version'))


def faithful(item, original):
    if (item.get('ref') != original['ref'] or type(item.get('revision')) is not int
            or item['revision'] != original['revision']):
        return False
    if 'quote' in item:
        return (original.get('mode') == 'quote' and 'summary' not in item and text(item['quote'])
                and digest(item['quote']) == original['sha256'])
    # 受限摘要仅用于展示。动作取自另行回查的原件。
    summary = item.get('summary')
    return (original.get('mode') == 'summary' and text(summary) and summary == summary.strip()
            and len(summary.splitlines()) == 1 and not summary.startswith('>')
            and digest(summary) == original.get('summary_sha256') != original['sha256'])


def matches(item, original, decision, kind):
    if not isinstance(item, dict) or item.get('kind') != kind:
        return False
    if (not same_action(item, decision)
            or ('question' in item and item['question'] != decision.get('question'))
            or any(item.get(k, True) is not True for k in ('direct', 'verified', 'current'))):
        return False
    if (decision['action'] == 'review' and 'question' not in item and 'question' in decision
            and any(d.get('question') != decision['question']
                    and all(d[k] == decision[k] for k in ('action', 'scope', 'version'))
                    for d in original['decisions'])):
        return False
    return faithful(item, original)


def matches_for(record, action, scope=None, kinds=('user',), *, sources=(), ref=None, boundary=False):
    scope = scope or record.get('scope')
    version = record.get('version')
    if not text(scope) or not text(version) or not text(action):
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
            linked = any(matches(item, original, decision, kind) for item in record.get('origins') or [])
            if kind == 'rule' and action in ('review', 'independent'):
                linked = linked and policy_clause(original, record.get('workflow'))
            if action in ('deny', 'review', 'prerequisite') or boundary or linked:
                yield dict(decision, ref=original['ref'], kind=kind, author_id=author,
                           revision=original['revision'], linked=linked)


def source(record, action, scope=None, kinds=('user',), **options):
    return next(matches_for(record, action, scope, kinds, **options), None)


def reviews(record, sources):
    return list(matches_for(record, 'review', kinds=('user', 'rule'), sources=sources))


def authority(record, sources=()):
    permit = source(record, 'authorize', sources=sources, ref=record.get('authority'))
    pending = pending_reviews(record, sources)
    # 回查已有答复但交接漏项或当前回执不符时，先补核，不让用户再答一次。
    answers = list(matches_for(record, 'accept', sources=sources, boundary=True)) if pending else []
    recheck = {r['ref'] for r in pending if not r['linked']}
    review = []
    for request in pending:
        answered = {a['ref'] for a in answers if coverage(a, request) != 'unrelated'}
        if answered:
            recheck.update(answered)
        elif request['linked']:
            review.append(request)
    wait = source(record, 'prerequisite', kinds=('fact',), sources=sources)
    denied = source(record, 'deny', kinds=('user', 'rule'), sources=sources)
    revise = source(record, 'revise', sources=sources, boundary=True)
    # 记录实施决定和可执行性两件事实。机器前置不能撤销已核实的答复。
    implementation = None
    if record.get('scope') == 'proposal':
        implementation = (source(record, 'implement', 'implement', sources=sources, boundary=True)
                          or source(record, 'authorize', 'implement', sources=sources, boundary=True))
    if denied:
        permit = None
    return dict(implementation_source=implementation['ref'] if implementation else None,
                authorized=bool(permit), scope=record.get('scope'), version=record.get('version'),
                authority=permit['ref'] if permit else None,
                human_stop=bool(review), review_source=review[0]['ref'] if review else None,
                review_sources=sorted({r['ref'] for r in review}),
                recheck_sources=sorted(recheck),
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
    return list(matches_for(record, action, scope, sources=sources, ref=decision['comment_id']))


def coverage(answer, request):
    """同名旧答缺少定位时先查回。已明确属于另一轮的答复与本轮无关。"""
    if 'question' in request:
        questions = answer.get('questions')
        if not (text(request['question']) and isinstance(questions, list) and request['question'] in questions):
            return 'unrelated'
    elif 'questions' in answer:
        return 'unrelated'
    elif 'review_ref' not in answer and 'review_revision' not in answer:
        return 'covered'
    ref, revision = answer.get('review_ref'), answer.get('review_revision')
    if ((text(ref) and ref != request['ref'])
            or (type(revision) is int and revision != request['revision'])):
        return 'unrelated'
    return 'covered' if text(ref) and type(revision) is int else 'recheck'


def pending_reviews(record, sources):
    requests = reviews(record, sources)
    if not requests:
        return []
    # 当前回执必须能定位。实施许可不能替代验收，只扣除同版产物另有明确确认的事项。
    if not (bound_decisions(record, 'accept', sources) or bound_decisions(record, 'implement', sources)):
        return requests
    answers = list(matches_for(record, 'accept', sources=sources))
    return [r for r in requests if not r['linked'] or not any(coverage(a, r) == 'covered' for a in answers)]


def decided(record, action, sources=()):
    return bool(bound_decisions(record, action, sources)) and (
        action == 'revise' or not pending_reviews(record, sources))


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
    if auth['recheck_sources'] and result in ('decision', 'delivered', 'recovered'):
        raise ValueError('运行方须重核原件与决定的对应关系，不索取审批或放行')
    if result == 'delivered':
        if auth['implementation_source']:
            raise ValueError('仍有已授权的实施阶段，不能按方案结案')
        if auth['human_stop']:
            raise ValueError('实测完成与人工停点冲突，须核实本版本有权人的验收决定')
        if record.get('independent') is not False and not independent_passed(record, observed.get('review')):
            raise ValueError('须核实独立复核结果，不向用户转派')
        if (observed.get('accepted') is not True or not auth['authorized']
                or auth['prerequisite'] or auth['revision_source'] or record.get('remaining')):
            raise ValueError('须核实授权、未完成阶段或验收证据')
    elif auth['human_stop'] and result == 'recovered':
        raise ValueError('查回执行不能解除人工停点，须核实决定')
    impact, action = RESULTS[result]
    ask = '无需用户操作'
    if result == 'decision':
        reasons = pending_reviews(record, sources)
        if not reasons or auth['revision_source'] or actual not in ('in_review', 'blocked'):
            raise ValueError('缺少本版本、本动作的原始审批依据')
        prompts = {(label(r.get('question', '验收当前版本')), label(r['ref'])) for r in reasons}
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


def intake_entry(item, row):
    # 历史原话仍须保真。旧清单只清空了 decisions 时可展示原件，不产生任何动作。
    history = row.get('history', [])
    if (not row['decisions'] and not history) or any(same_action(item, d) for d in history):
        return faithful(item, row)
    return any(matches(item, row, d, 'user') for d in row['decisions'])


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
                or not intake_entry(item, row)):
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
                and any(d['version'] == record.get('version') for d in row['decisions'] + row.get('history', []))}
    if required - blocks.keys():
        raise ValueError('用户来源段漏交了本版原件')
    if any(not r['linked'] for r in reviews(record, sources)):
        raise ValueError('验收依据与原件未对应，运行方须重新核实')
    for ref in required:
        row = indexed[ref]
        for decision in row['decisions']:
            if (decision['version'] == record['version'] and decision['action'] == 'review'
                    and not any(matches(item, row, decision, 'user') for item in record['origins'])):
                raise ValueError('人工停点缺对应的原始决定条目，运行方须重新核实')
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
