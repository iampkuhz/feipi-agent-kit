"""macOS 本机采集。原 Run 只登记一次，用户通知程序只消费终态。"""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import plistlib
import signal
import subprocess
import sys
from time import sleep, time
from uuid import UUID

ROOT = Path(__file__).resolve().parent
LABEL = 'local.multica.collection'
DOMAIN = f'gui/{os.getuid()}'
PYTHON = '/usr/bin/python3'
GRACE = 300


def require(condition, message):
    if not condition:
        raise ValueError(message)


def uid(value):
    require(isinstance(value, str) and str(UUID(value)) == value, '标识必须是完整 UUID')
    return value


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, value):
    tmp = path.with_suffix('.tmp')
    with tmp.open('x', encoding='utf-8') as out:
        json.dump(value, out, ensure_ascii=False)
    tmp.replace(path)


def launch(*args, check=True):
    return subprocess.run(['/bin/launchctl', *args], capture_output=True,
                          timeout=15, check=check).returncode


def service(root, label, action, *args):
    return dict(Label=label, ProgramArguments=[PYTHON, '-IB', str(root / 'collect.py'), action, *args],
                ProcessType='Background', Umask=0o077)


def install(client):
    """只在管理员终端安装。事件目录不含可供通知程序执行的命令。"""
    require(sys.platform == 'darwin', '本机采集需要 macOS 用户登录会话')
    target = Path.home() / '.local/share/multica/collection'
    plist = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
    config = dict(workspace=uid(client.workspace), owner=uid(client('user', 'profile', 'get')['id']),
                  cli=client.command)
    require(Path(config['cli'][0]).is_absolute(), '需要本机官方 CLI 的绝对路径')
    for folder in (target, target / 'queue', target / 'jobs'):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not folder.is_symlink() and folder.stat().st_uid == os.getuid()
                and folder.stat().st_mode & 0o077 == 0, '采集目录必须为本人的私有目录')
    settings = target / 'binding.json'
    script = target / 'collect.py'
    if settings.exists():
        require(config == read(settings), '已绑定其他身份或环境，请先核对原任务')
    else:
        save(settings, config)
    definition = service(target, LABEL, 'relay')
    definition['QueueDirectories'] = [str(target / 'queue')]
    if plist.exists():
        require(plistlib.loads(plist.read_bytes()) == definition, '本机同名服务定义不同')
    else:
        plist.parent.mkdir(parents=True, exist_ok=True)
        with plist.open('xb') as out:
            plistlib.dump(definition, out)
    data = Path(__file__).read_bytes()
    if not script.exists() or script.read_bytes() != data:
        require(not any(not (job / 'delivery.json').exists() for job in (target / 'jobs').iterdir()),
                '仍有未交付的采集，请保留旧版')
        with script.with_suffix('.tmp').open('xb') as out:
            out.write(data)
        script.with_suffix('.tmp').replace(script)
    if launch('print', DOMAIN + '/' + LABEL, check=False):
        launch('bootstrap', DOMAIN, str(plist))
    launch('print', DOMAIN + '/' + LABEL)
    print(f'本机终态通知已就绪。采集入口 {script}')


def call(cli, *args):
    result = subprocess.run([*cli, 'issue', *args, '--output', 'json'], stdin=subprocess.DEVNULL,
                            capture_output=True, check=True, timeout=25)
    return json.loads(result.stdout or b'null')


def instruction(run):
    return (f'本机采集 {run} 已结束或达到时限。读取 ~/.local/share/multica/collection/jobs/'
            f'{run}/result.json。核对原授权、候选、完整采样和清理记录。无结果或异常只排查，'
            '不自动重开、拼接、通过或再次派发。')


def check_card(card, job):
    require(card['workspace_id'] == job['workspace'] and card['id'] == job['issue']
            and card['project_id'] == job['project'] and card['status'] == job['stage']
            and card['assignee_type'] == 'agent' and card['assignee_id'] == job['agent']
            and card['status_category'] not in ('done', 'cancelled', 'closed', 'backlog', 'blocked'),
            '工单已换席、换列或不在执行阶段')


def check_rule(rows, job):
    rules = [r for r in rows if r['enabled']]
    require(len(rules) == 1, '没有唯一可用的接回规则')
    w = rules[0]
    expected = dict(id=job['rule'], workspace_id=job['workspace'], issue_id=job['issue'],
                    source_task_id=job['run'], source_agent_id=job['agent'], agent_id=job['agent'],
                    created_by=job['owner'], created_by_agent=True, kind='at', mode='once',
                    fire_count=0, parent_comment_id=job['parent'], instruction=instruction(job['run']),
                    revision=1)
    require(all(w[k] == v for k, v in expected.items()) and not w.get('last_error')
            and not w.get('paused_reason') and not w.get('disabled_at')
            and datetime.fromisoformat(w['next_fire_at'].replace('Z', '+00:00')).timestamp()
            == job['deadline'] + GRACE, '唤醒已变动、已消费或来源不符')


def start(args):
    require(sys.platform == 'darwin' and args.timeout > 0, '需要 macOS 和正的超时秒数')
    require(args.command and Path(args.command[0]).is_absolute()
            and os.access(args.command[0], os.X_OK), '请在 -- 后给出采集程序绝对路径及其参数')
    work = Path(args.workdir).resolve(strict=True)
    require(work.is_dir(), '请提供独立持久目录')
    env = os.environ
    config = read(ROOT / 'binding.json')
    require(env.get('MULTICA_WORKSPACE_ID') == config['workspace']
            and (env.get('MULTICA_TASK_ID') or env.get('MULTICA_TASK_ENV_FILE')), '需要本轮工作区任务身份')
    agent = uid(env.get('MULTICA_AGENT_ID'))
    cli = [env.get('MULTICA_CLI_PATH') or 'multica']
    launch('print', DOMAIN + '/' + LABEL)
    issue = uid(args.issue)
    with (ROOT / (issue + '.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        card = call(cli, 'get', issue)
        active = call(cli, 'runs', issue, '--active')
        require(len(active) == 1 and active[0]['agent_id'] == agent and active[0]['status'] == 'running',
                '未确认原席独占执行')
        run = uid(active[0]['id'])
        require(env.get('MULTICA_TASK_ENV_FILE') or env['MULTICA_TASK_ID'] == run, '当前 Run 不匹配')
        for other in (ROOT / 'jobs').iterdir():
            if (other / 'job.json').is_file() and not (other / 'result.json').exists():
                require(read(other / 'job.json')['issue'] != issue, '本机已有未结束的采集，请核实原回执')
        require(not any(w['enabled'] for w in call(cli, 'wakeup', 'list', issue)), '已有接回入口')
        job = dict(issue=issue, project=uid(card['project_id']), workspace=config['workspace'],
                   owner=config['owner'], agent=agent, run=run, parent=args.parent,
                   stage=card['status'], deadline=int(time()) + args.timeout)
        check_card(card, job)
        folder = ROOT / 'jobs' / run
        folder.mkdir(mode=0o700)
        due = datetime.fromtimestamp(job['deadline'] + GRACE, timezone.utc).isoformat()
        flags = ['--parent', uid(args.parent)] if args.parent else []
        saved = call(cli, 'wakeup', 'create', issue, '--kind', 'at', '--mode', 'once',
                     '--at', due, '--agent-id', agent, '--instruction', instruction(run), *flags)
        job['rule'] = uid(saved['id'])
        save(folder / 'job.json', job)
        check_rule(call(cli, 'wakeup', 'list', issue), job)
        check_card(call(cli, 'get', issue), job)
        spec = service(ROOT, LABEL + '.' + run, 'worker', run, str(work), *args.command)
        spec['RunAtLoad'] = True
        path = folder / 'worker.plist'
        with path.open('xb') as out:
            plistlib.dump(spec, out)
        launch('bootstrap', DOMAIN, str(path))
        for _ in range(100):
            if (folder / 'started.json').exists() or (folder / 'result.json').exists():
                print(json.dumps(dict(run=run, rule=job['rule'], due=due, receipt=str(folder),
                                      state='结束' if (folder / 'result.json').exists() else '已启动'),
                                 ensure_ascii=False))
                return
            sleep(.1)
        raise ValueError('启动回执未知，保留唯一兜底规则，查原目录，禁止补发')


def worker(run, directory, command):
    """不读取工作区配置，不向采集程序转交身份。"""
    folder = ROOT / 'jobs' / uid(run)
    job = read(folder / 'job.json')
    (folder / 'claimed').touch(exist_ok=False)
    result = dict(run=run, state='启动失败', started=time())
    home = folder / 'home'
    env = dict(HOME=str(home), PATH='/usr/bin:/bin:/usr/sbin:/sbin', LANG='en_US.UTF-8')
    process = None
    try:
        home.mkdir(mode=0o700)
        require(job['deadline'] > time(), '启动已超时')
        with (folder / 'output.log').open('xb') as log:
            process = subprocess.Popen(command, cwd=directory, env=env, start_new_session=True,
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            save(folder / 'started.json', dict(run=run, pid=process.pid, started=result['started']))
            result['code'] = process.wait(timeout=max(0, job['deadline'] - time()))
            result['state'] = '正常退出' if result['code'] == 0 else '异常退出'
    except subprocess.TimeoutExpired:
        result['state'] = '超时'
    except (ValueError, OSError) as exc:
        result['error'] = type(exc).__name__
    finally:
        if process is not None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                if result['state'] == '正常退出':
                    result['state'] = '子进程未清理'
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        result['ended'] = time()
        save(folder / 'result.json', result)
        (ROOT / 'queue' / run).touch(exist_ok=False)
        # 临时卷未必产生目录事件。主动投递，不打断已在消费的通知程序。
        launch('kickstart', DOMAIN + '/' + LABEL, check=False)


def notify(cli, job, folder):
    """只允许原任务已注册的单次定时规则提前触发。丢回执只查回。"""
    issue, run, rule = map(uid, (job['issue'], job['run'], job['rule']))
    require(folder.name == run and read(folder / 'result.json')['run'] == run, '回执归属不同')
    require(time() < job['deadline'] + GRACE - 60, '已接近兜底时刻')
    check_card(call(cli, 'get', issue), job)
    active = call(cli, 'runs', issue, '--active')
    if len(active) == 1 and active[0]['id'] == run:
        # 快速失败可能早于启动席退出。保留队列项，不占用 Agent。
        return None
    require(not active, '已有接手，保留原规则')
    rows = call(cli, 'runs', issue)
    require(rows and rows[0]['id'] == run and rows[0]['agent_id'] == job['agent']
            and rows[0]['status'] == 'completed', '原任务未正常交出或已有更新运行')
    check_rule(call(cli, 'wakeup', 'list', issue), job)
    require(time() < job['deadline'] + GRACE - 60, '已接近兜底时刻')
    (folder / 'sending').touch(exist_ok=False)
    try:
        call(cli, 'wakeup', 'trigger', issue, rule)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    after = call(cli, 'wakeup', 'get', issue, rule)
    require(after['id'] == rule and after['fire_count'] == 1 and not after['enabled']
            and after.get('last_task_id'), '尚未确认唤醒，禁止重复发送')
    return dict(state='已接回', task=after['last_task_id'])


def relay():
    require(not any(os.getenv(k) for k in ('MULTICA_TASK_ID', 'MULTICA_TASK_ENV_FILE',
                                           'MULTICA_TOKEN', 'MULTICA_AGENT_ID')), '通知程序仅由用户服务运行')
    config = read(ROOT / 'binding.json')
    delay = 10
    while True:
        events = list((ROOT / 'queue').iterdir())
        if not events:
            return
        pending = False
        for event in events:
            if not dispatch(event, config):
                pending = True
        if pending:
            sleep(delay)
            delay = min(300, delay * 2)


def dispatch(event, config):
    try:
        run = uid(event.name)
        require(not event.is_dir(), '无效的通知文件')
    except ValueError:
        event.rename(ROOT / ('invalid-' + event.name))
        return True
    folder = ROOT / 'jobs' / run
    if folder.is_symlink() or not folder.is_dir() or (folder / 'delivery.json').exists():
        event.unlink()
        return True
    try:
        job = read(folder / 'job.json')
        require(job['workspace'] == config['workspace'] and job['owner'] == config['owner'],
                '未绑定该工作区或发起人')
        receipt = notify(config['cli'], job, folder)
        if receipt is None:
            return False
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        receipt = dict(state='未确认，不补发', error=type(exc).__name__)
    save(folder / 'delivery.json', receipt)
    event.unlink()
    launch('bootout', DOMAIN + '/' + LABEL + '.' + run, check=False)
    return True


def main():
    os.umask(0o077)
    if sys.argv[1:2] == ['worker']:
        return worker(sys.argv[2], sys.argv[3], sys.argv[4:])
    if sys.argv[1:] == ['relay']:
        return relay()
    parser = argparse.ArgumentParser(description='长时采集。成功登记后立即交出运行，禁止在原位等待。')
    parser.add_argument('action', choices=['start'])
    parser.add_argument('--issue', required=True, help='原工单 UUID')
    parser.add_argument('--parent', help='原评论 UUID')
    parser.add_argument('--timeout', type=int, required=True, help='含准备和清理的最长秒数，超时终止本轮')
    parser.add_argument('--workdir', required=True, help='持久隔离目录')
    parser.add_argument('command', nargs='+', help='-- 后传入绝对路径及参数，禁止凭据')
    start(parser.parse_args())


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        sys.exit(f'本机采集未确认（{detail}），请核对原规则和本轮回执，不重发。')
