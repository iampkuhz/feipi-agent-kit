"""已核实的来源和执行结果。调用方必须先核对原系统，不能以填写字段代替授权。"""
import argparse
import json
from pathlib import Path
import re


def text(value):
    return isinstance(value, str) and bool(value.strip())


def source(record, action, scope=None, kinds=('user',)):
    scope = scope or record.get('scope')
    version = record.get('version')
    if not text(scope) or not text(version):
        return None
    for item in record.get('origins') or []:
        if (isinstance(item, dict) and item.get('kind') in kinds
                and item.get('direct') is True and item.get('verified') is True
                and item.get('action') == action and item.get('scope') == scope
                and item.get('version') == version and text(item.get('ref'))
                and item.get('current') is True):
            return item
    return None


def authority(record):
    permit = source(record, 'authorize')
    review = source(record, 'review', kinds=('user', 'rule'))
    wait = source(record, 'prerequisite', kinds=('fact',))
    return dict(authorized=bool(permit), scope=record.get('scope'), version=record.get('version'),
                authority=permit['ref'] if permit else None,
                human_stop=bool(review), review_source=review['ref'] if review else None,
                prerequisite=wait['ref'] if wait else None)


def decided(record, action):
    decision = record.get('decision') or {}
    origin = source(record, action, 'implement' if action == 'implement' else record.get('scope'))
    return bool(origin and decision.get('action') == action and decision.get('current') is True
                and decision.get('version') == record.get('version')
                and decision.get('actor_type') == 'member' and text(record.get('decider'))
                and decision.get('member') == record['decider']
                and decision.get('comment_id') == origin['ref']
                and text(record.get('artifact')) and decision.get('artifact') == record['artifact'])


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


def report(record):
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
    auth = authority(record)
    if result == 'delivered':
        if auth['human_stop'] and not decided(record, 'accept'):
            raise ValueError('实测完成与人工停点冲突，须核实本版本有权人的验收决定')
        if record.get('independent') is not False and not independent_passed(record, observed.get('review')):
            raise ValueError('须核实独立复核结果，不向用户转派')
        if (observed.get('accepted') is not True or not auth['authorized']
                or auth['prerequisite'] or record.get('remaining')):
            raise ValueError('须核实授权、未完成阶段或验收证据')
    elif auth['human_stop'] and not decided(record, 'accept') and result == 'recovered':
        raise ValueError('查回执行不能解除人工停点，须核实决定')
    impact, action = RESULTS[result]
    ask = '无需用户操作'
    if result == 'decision':
        reason = source(record, 'review', kinds=('user', 'rule'))
        if not reason or decided(record, 'accept') or actual not in ('in_review', 'blocked'):
            raise ValueError('缺少本版本、本动作的原始审批依据')
        ask = '需用户决定是否' + label(reason.get('question')) + '，依据 ' + label(reason['ref'])
    elif record.get('request') or record.get('question'):
        raise ValueError('不能附加审批要求')
    if actual == 'blocked' and observed.get('wait'):
        wait = observed['wait']
        fields = [label(wait[k]) for k in ('missing', 'impact', 'provider', 'source', 'condition', 'stage')]
        missing, effect, provider, entry, trigger, stage = fields
        return (f'**blocked · 缺{missing}，{effect}。** {provider}在{entry}提供依据。'
                f'{owner}在{trigger}时核对，符合后恢复 {stage}。{ask}。')
    return f'**{impact}。** 原卡为 {actual}。{owner}负责{action}。{ask}。'


def verify(record, body):
    if body != report(record):
        raise ValueError('首屏与已核实执行记录不一致')
    return body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('authority', 'report', 'verify'))
    parser.add_argument('record', type=Path)
    parser.add_argument('--body', type=Path)
    args = parser.parse_args()
    data = json.loads(args.record.read_text(encoding='utf-8'))
    if args.action == 'authority':
        print(json.dumps(authority(data), ensure_ascii=False))
    elif args.action == 'report':
        print(report(data))
    else:
        if not args.body:
            parser.error('verify 需要 --body')
        verify(data, args.body.read_text(encoding='utf-8').removesuffix('\n'))


if __name__ == '__main__':
    main()
