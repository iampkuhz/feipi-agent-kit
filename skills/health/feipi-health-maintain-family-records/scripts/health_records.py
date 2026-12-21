#!/usr/bin/env python3
"""家庭健康资料的定位、原件归档与完整性核查；只依赖 Python 标准库。"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from uuid import uuid4
from urllib.parse import unquote, urlsplit, parse_qsl


DEFAULT_ROOT = Path.home() / 'Documents/life/家庭健康'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def inside(root, path):
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError('路径超出资料库：' + str(path))
    return resolved


def component(value):
    if not value or value in ('.', '..') or '/' in value or '\\' in value or any(ord(c) < 32 for c in value):
        raise ValueError('必须是单个安全目录名或文件名')
    return value


def library(value):
    root = Path(value).expanduser().resolve()
    for name in ('AGENTS.md', 'README.md', '家庭健康总览.md', '家庭成员', '模板'):
        if not (root / name).exists():
            raise ValueError('资料库入口缺失：' + str(root / name))
    return root


def context(root, member=None):
    members = []
    for p in sorted((root / '家庭成员').iterdir()):
        if not p.is_dir() or p.is_symlink():
            continue
        profile = p / '健康概况.md'
        text = profile.read_text() if profile.is_file() else ''
        match = re.search(r'^- 家庭称呼[：:]\s*([^；;。\n]+)', text, re.M)
        aliases = re.split(r'[、,，/]', match[1]) if match else []
        aliases = [x.strip() for x in aliases if x.strip() and x.strip() not in ('未提供', '待确认')]
        folders = sorted(d for d in (p / '健康记录').glob('*') if d.is_dir() and not d.is_symlink())
        events = []
        for folder in folders:
            for name in ('记录.md', '附件清单.json'):
                entry = folder / name
                if entry.is_file() and not entry.is_symlink():
                    events.append(str(entry.relative_to(root)))
                    break
        item = {'name': p.name, 'aliases': aliases, 'profile': str(profile.relative_to(root)),
                'events': events,
                'tracking': sorted(str(x.relative_to(root)) for x in (p / '问题跟踪').glob('*/跟踪.md'))}
        members.append(item)
    candidates = [x for x in members if member in [x['name'], *x['aliases']]] if member else []
    return {'root': str(root), 'members': members if not member else [],
            'query': member, 'matches': candidates,
            'status': ('unique' if len(candidates) == 1 else 'ambiguous' if candidates else 'unresolved') if member else 'listed',
            'instructions': '先读取库规则和候选记录；称呼只做精确匹配，不能猜亲属关系。'}


def stable_source(value):
    if not value.strip():
        raise ValueError('来源不能为空')
    for raw in re.findall(r'[a-zA-Z][a-zA-Z0-9+.-]*://[^\s<>]+', value):
        url = urlsplit(raw)
        keys = {k.lower() for k, _ in parse_qsl(url.query)}
        if url.username or url.password or any(k.startswith('x-amz-') or k in
                ('token', 'access_token', 'signature', 'sig', 'expires', 'key-pair-id', 'policy') for k in keys):
            raise ValueError('来源含访问凭证或临时签名，请使用稳定页面/附件引用')
    return value.strip()


def load_manifest(path):
    if not path.exists():
        return {'files': []}
    value = json.loads(path.read_text())
    if not isinstance(value, dict) or not isinstance(value.get('files'), list):
        raise ValueError('清单结构未知，未修改：' + str(path))
    for item in value['files']:
        if not isinstance(item, dict) or not all(k in item for k in ('local_path', 'sha256')):
            raise ValueError('清单条目结构未知，未修改：' + str(path))
    return value


def atomic_json(path, data):
    fd, name = tempfile.mkstemp(prefix='.manifest-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def registered_path(root, path, item):
    relative = Path(item['local_path'])
    if not relative.parts or relative.is_absolute() or '..' in relative.parts:
        raise ValueError('清单路径必须相对资料库或清单目录')
    base = root if relative.parts[0] in ('家庭成员', '待整理', '共用资料') else path.parent
    original = inside(root, base / relative)
    if original != base / relative:
        raise ValueError('清单原件不得重定向')
    return original


def archive_inventory(root):
    events = {}
    owners = {}
    member_ids = {}
    items = []
    paths = list((root / '家庭成员').glob('*/健康记录/*/附件清单.json'))
    paths.extend((root / '共用资料/来源记录').glob('*.json'))
    for path in sorted(paths):
        if path.resolve() != path:
            raise ValueError('拒绝重定向的清单')
        is_event = path.relative_to(root).parts[0] == '家庭成员'
        if not is_event:
            header = json.loads(path.read_text())
            if isinstance(header, dict) and header.get('format') == 'health-batch/1' and 'files' not in header:
                continue
        data = load_manifest(path)
        if is_event:
            events[path] = data
            if data.get('format') == 'health-event/1':
                name = path.parents[2].name
                mid = data.get('member_id')
                if (data.get('member') != name or not isinstance(mid, str) or not mid.strip()
                        or owners.setdefault(mid, name) != name or member_ids.setdefault(name, mid) != mid):
                    raise ValueError('成员与编号不一致，请核对归属')
        for item in data['files']:
            original = registered_path(root, path, item)
            if is_event and not original.is_relative_to(path.parent / '原始资料'):
                raise ValueError('事件清单与原件路径不一致')
            items.append((path, original, item))
    return events, member_ids, items


def compact_event(member, manifest, events, member_ids):
    if manifest in events:
        data = events[manifest]
        if (data.get('format') != 'health-event/1' or not data.get('event_id')
                or not isinstance(data.get('reports', {}), dict)):
            raise ValueError('请按资料库规则核对并转换旧事件清单，未改动原件')
        for item in data['files']:
            if not item.get('receipts') or not item.get('attachment_id'):
                raise ValueError('事件清单缺少收件依据')
        return data
    return dict(format='health-event/1', member=member.name,
                member_id=member_ids.get(member.name) or 'M-' + uuid4().hex,
                event_id='E-' + uuid4().hex, files=[])


def archive(root, args):
    source = stable_source(args.source)
    # 核验说明同样不能混入签名 URL。
    verification = stable_source(args.verification)
    incoming = Path(args.file).expanduser().resolve(strict=True)
    if not incoming.is_file() or incoming.stat().st_size == 0:
        raise ValueError('原件必须是非空本地文件')
    member = root / '家庭成员' / component(args.member)
    event = member / '健康记录' / component(args.event)
    if inside(root, event) != event or (member / '健康概况.md').is_symlink():
        raise ValueError('成员及事件目录不能重定向')
    if not (member / '健康概况.md').is_file() or not event.is_dir():
        raise ValueError('先确认成员并创建事件目录，再归档附件')
    name = component(args.name or incoming.name)
    original_hash = digest(incoming)
    original_size = incoming.stat().st_size
    # 全库串行化去重与清单追加，避免跨事件并发产生两份原件。
    lock_path = root / '.health-archive.lock'
    if lock_path.is_symlink():
        raise ValueError('归档锁不得是符号链接')
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manifest = event / '附件清单.json'
        if manifest.is_symlink():
            raise ValueError('清单不得是符号链接')
        events, member_ids, items = archive_inventory(root)
        data = compact_event(member, manifest, events, member_ids)
        raw_dir = inside(root, event / '原始资料')
        target = inside(root, raw_dir / name)
        if target != event / '原始资料' / name:
            raise ValueError('原件不得经符号链接重定向')
        if target.exists() and (not target.is_file() or digest(target) != original_hash):
            raise ValueError('同名异内容，拒绝覆盖：' + str(target))
        requested = target
        matches = set()
        for p in (root / '家庭成员').glob('*/健康记录/*/原始资料/*'):
            if inside(root, p) != p:
                raise ValueError('原件不得经符号链接重定向')
            if p.is_file() and p.stat().st_size == original_size and digest(p) == original_hash:
                if not p.is_relative_to(member):
                    raise ValueError('相同原件已属于另一成员，请核查归属：' + str(p.relative_to(root)))
                matches.add(p)
        if len(matches) > 1:
            raise ValueError('同一原件出现多个位置，请核对归属')
        existing = next(iter(matches), None)
        if existing and existing.is_relative_to(event):
            target = existing
        key = str(target.relative_to(event))
        report = stable_source(args.report_id) if args.report_id else None
        same = next((x for x in data['files'] if x['sha256'] == original_hash), None)
        if any(x['local_path'] == key and x is not same for x in data['files']):
            raise ValueError('清单已有不同内容，不能覆盖或替代缺件')
        if same:
            if same['local_path'] != key or same.get('bytes') != original_size:
                raise ValueError('请按原清单路径和大小恢复，不能另存一份')
            if report and same.get('report_id') != report:
                raise ValueError('该原件的报告归属不一致')
        stamp = None
        if args.received_at:
            timestamp = dt.datetime.fromisoformat(args.received_at.replace('Z', '+00:00'))
            if timestamp.tzinfo is None:
                raise ValueError('接收时间需要带时区')
            stamp = timestamp.isoformat()
        delivery = args.receipt_id or 'I-' + hashlib.sha256(
            json.dumps([data['event_id'], original_hash, source, incoming.name, stamp]).encode()
        ).hexdigest()
        delivery = stable_source(delivery)
        receipt = dict(id=delivery, source=source, archive_date=dt.date.today().isoformat())
        if stamp:
            receipt['received_at'] = stamp
        if same and same['original_filename'] != incoming.name:
            receipt['original_name'] = incoming.name
        known = False
        for path, original, item in items:
            if original in (requested, target, existing) and item['sha256'] != original_hash:
                raise ValueError('清单已有不同内容，不能覆盖或替代缺件')
            if item['sha256'] == original_hash:
                if not original.is_relative_to(member) or item.get('member', member.name) != member.name:
                    raise ValueError('相同原件已属于另一成员，请核查归属')
                if original != (existing or target) or item.get('bytes', original_size) != original_size:
                    raise ValueError('请按原清单路径和大小恢复，不能另存一份')
            for old in item.get('receipts', []):
                if not isinstance(old, dict):
                    raise ValueError('清单收件依据格式错误')
                if old.get('id') != delivery:
                    continue
                if path != manifest or item['sha256'] != original_hash or any(
                        receipt.get(k) != old.get(k) for k in ('source', 'original_name', 'received_at')):
                    raise ValueError('收件编号已绑定其他投递')
                known = True
        if existing and not existing.is_relative_to(event):
            return {'status': 'duplicate', 'local_path': str(existing.relative_to(root)),
                    'sha256': original_hash, 'next': '引用原事件，在原清单追加实际新来源。'}
        if not known:
            if not same:
                same = dict(attachment_id='A-' + uuid4().hex, local_path=key,
                            original_filename=incoming.name, bytes=original_size, sha256=original_hash,
                            verification_scope='none', verified_fields=verification, receipts=[])
                if report:
                    data.setdefault('reports', {}).setdefault(report, {})
                    same['report_id'] = report
                data['files'].append(same)
            elif verification != same.get('verified_fields'):
                receipt['note'] = verification
            same['receipts'].append(receipt)
        raw_dir.mkdir(exist_ok=True)
        copied = not target.exists()
        if copied:
            with incoming.open('rb') as src, target.open('xb') as dst:
                try:
                    shutil.copyfileobj(src, dst)
                    dst.flush()
                    if digest(target) != original_hash:
                        raise ValueError('复制后哈希不符')
                except BaseException:
                    target.unlink(missing_ok=True)
                    raise
        if not known:
            atomic_json(manifest, data)
        return {'status': 'archived' if copied else ('already_archived' if known else 'receipt_added'),
                'local_path': str(target.relative_to(root)), 'sha256': original_hash,
                'manifest': str(manifest.relative_to(root)), 'bytes': original_size,
                'receipt_id': delivery, 'placement': 'nas' if original_size >= 20 * 1024**2 else 'git',
                'next': '按证据补日期和核验页，刷新入口。独有人工内容才写记录。未上传或暂存。'}


def check(root):
    errors = []
    files = manifests = links = 0
    for path in sorted(root.rglob('*.json')):
        if path.is_symlink() or any(p.startswith('.') for p in path.relative_to(root).parts):
            continue
        try:
            data = json.loads(path.read_text())
            if not isinstance(data, dict) or 'files' not in data:
                continue
            data = load_manifest(path)
            manifests += 1
            for item in data['files']:
                relative = item['local_path']
                original = registered_path(root, path, item)
                files += 1
                if not original.is_file() or digest(original) != item['sha256']:
                    errors.append(f'{path.relative_to(root)}: 原件缺失或哈希不符 {relative}')
                elif 'bytes' in item and original.stat().st_size != item['bytes']:
                    errors.append(f'{path.relative_to(root)}: 大小不符 {relative}')
        except (OSError, ValueError, TypeError) as e:
            errors.append(f'{path.relative_to(root)}: {e}')
    for path in sorted(root.rglob('*.md')):
        if path.is_symlink() or any(p.startswith('.') for p in path.relative_to(root).parts):
            continue
        # 只识别实际 Markdown 链接，不检查代码块中的示例。
        content = re.sub(r'```.*?```', '', path.read_text(), flags=re.S)
        for match in re.finditer(r'\]\((?:<([^>]+)>|([^\s)]+))\)', content):
            ref = match[1] or match[2]
            if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', ref) or ref.startswith('#'):
                continue
            relative = unquote(ref.split('#')[0])
            links += 1
            if not (path.parent / relative).exists():
                errors.append(f'{path.relative_to(root)}: 链接缺失 {ref}')
    return {'ok': not errors, 'manifest_count': manifests, 'file_entries_checked': files,
            'local_links_checked': links, 'errors': errors,
            'scope': '本地链接存在性及清单大小/哈希；不验证身份、日期和医学内容，不覆盖未入清单原件。'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for name in ('context', 'archive', 'check'):
        p = sub.add_parser(name)
        p.add_argument('--root', default=str(DEFAULT_ROOT))
        if name == 'context':
            p.add_argument('--member')
        if name == 'archive':
            for field in ('member', 'event', 'file', 'source', 'verification'):
                p.add_argument('--' + field, required=True)
            p.add_argument('--name')
            p.add_argument('--report-id')
            p.add_argument('--receipt-id')
            p.add_argument('--received-at')
    args = parser.parse_args()
    try:
        root = library(args.root)
        result = context(root, args.member) if args.action == 'context' else archive(root, args) if args.action == 'archive' else check(root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result.get('ok') is False else 0
    except (OSError, ValueError, TypeError) as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
