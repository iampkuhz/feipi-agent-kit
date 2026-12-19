"""普通账号跟随阿里云 OS 和 updates 的已签名 RPM，不修改系统软件库。"""
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import rpm

HERE = Path(__file__).resolve().parent
HOME = Path.home()
BIN = HOME/'.local/bin'
ROOT = HOME/'.local/share/feipi-workbench'
ARCH = os.uname().machine
# 一期 zip/unzip 直接复制到 bin。仅凭原文件内容识别归属，不能替换用户的同名文件。
LEGACY = {
    'zip': {'8df98283d31511ac725867575c07c968fb4aff03115faafaf0683e8d18ec18ac',
            '26b48e4e730a5ea73c864af870c198c5b7ae793fdc026a37244d6602e2ef82e9'},
    'unzip': {'db06622840d055bd5c62064bd805ec6f33afae73ed6f06df475704e15f9f9ead',
              'ea71685c44adabc6dece238265bf8f590754943f6ea91df6dfb19d9b846407db'},
}


def owned(name):
    path = BIN/name
    if path.is_symlink():
        target = Path(os.readlink(str(path)))
        return (target.parent.parent == ROOT and target.name == name
                and target.parent.name.startswith(name+'-') and not target.parent.is_symlink())
    return (name in LEGACY and path.is_file() and path.stat().st_size < 2000000
            and hashlib.sha256(path.read_bytes()).hexdigest() in LEGACY[name])


def fetch(url, dest):
    subprocess.run(['curl', '-fL', '--proto', '=https', '--connect-timeout', '8',
                    '--max-time', '55', '--retry', '1', '--progress-bar', '-o', str(dest), url], check=True)


def latest(channel, tmp, names):
    base = 'https://mirrors.aliyun.com/alinux/3/{}/{}/'.format(channel, ARCH)
    index = tmp/'repomd.xml'
    fetch(base+'repodata/repomd.xml', index)
    primary = ET.parse(str(index)).find("{http://linux.duke.edu/metadata/repo}data[@type='primary']")
    fields = {e.tag.split('}')[-1]: e for e in primary}
    path = fields['location'].get('href')
    if not re.fullmatch(r'repodata/[\w.-]+\.xml\.gz', path):
        raise ValueError('无法识别 RPM 索引')
    data = tmp/'primary.gz'
    fetch(base+path, data)
    if hashlib.sha256(data.read_bytes()).hexdigest() != fields['checksum'].text:
        raise ValueError('RPM 索引摘要不一致')
    # updates 索引展开后近百 MB，只读取目标包的文件名。解包前独立核对 RPM 签名和包身份。
    pattern = re.compile(rb'<location href="Packages/((?:zsh|zip|unzip)-[\w.+~-]+\.rpm)"')
    with gzip.open(str(data)) as stream:
        for line in stream:
            if b'<location ' not in line:
                continue
            m = pattern.search(line)
            if m:
                file = m.group(1).decode('ascii')
                name = file.split('-')[0]
                if name in names and file.endswith('.'+ARCH+'.rpm'):
                    yield name, file, base+'Packages/'+file


def evr(filename):
    version, release = filename.split('-', 1)[1].split('-')
    return ('0', version, release.split('.'+ARCH+'.rpm')[0])


def publish(name, file, url, tmp):
    link = BIN/name
    dest = ROOT/file[:-4]
    if link.is_symlink() and owned(name) and link.is_file():
        old = Path(os.readlink(str(link))).parent.name
        if old == dest.name or (old.endswith('.'+ARCH) and rpm.labelCompare(evr(old+'.rpm'), evr(file)) >= 0):
            return
    print('安装用户目录软件包 '+file, flush=True)
    package = tmp/file
    fetch(url, package)
    result = subprocess.check_output(['rpmkeys', '-Kv', file], cwd=str(tmp),
                                     env=dict(os.environ, LC_ALL='C'))
    if not re.search(rb'Signature, key ID [0-9a-fA-F]+: OK', result):
        raise ValueError('软件包缺少可信签名：'+file)
    actual = subprocess.check_output(['rpm', '-qp', '--qf', '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm', file],
                                     cwd=str(tmp)).decode()
    if actual != file:
        raise ValueError('软件包身份不符：'+file)
    subprocess.run(['rpm2archive', file], cwd=str(tmp), check=True)
    stage = tmp/name
    stage.mkdir()
    members = ['./usr/bin/'+name]
    if name == 'zsh':
        members += ['./usr/lib64/zsh', './usr/share/zsh']
    subprocess.run(['tar', '-xzf', str(package)+'.tgz', *members], cwd=str(stage), check=True)
    if name == 'zsh':
        subprocess.run(['bash', str(HERE/'home-zsh.sh')], cwd=str(stage), check=True)
    else:
        (stage/'usr/bin'/name).rename(stage/name)
        subprocess.run([str(stage/name), '-v'], stdout=subprocess.DEVNULL, check=True)
    if os.path.lexists(dest):
        raise ValueError('版本目录已存在，请核对 '+str(dest))
    stage.rename(dest)
    with tempfile.TemporaryDirectory(dir=str(BIN)) as scratch:
        new = Path(scratch)/name
        new.symlink_to(dest/name)
        if os.path.lexists(link) and not owned(name):
            raise ValueError('保留已有入口 '+str(link))
        os.replace(str(new), str(link))


def main():
    os.umask(0o077)
    for directory in (HOME/'.local', BIN, HOME/'.local/share', ROOT):
        if directory.is_symlink():
            raise ValueError('保留外部链接：'+str(directory))
    names = [name for name in ('zsh', 'zip', 'unzip') if owned(name) or
             (not shutil.which(name) and not os.access(str(BIN/name), os.X_OK))]
    if not names:
        return
    for name in names:
        if os.path.lexists(BIN/name) and not owned(name):
            raise ValueError('保留已有入口 '+str(BIN/name))
    BIN.mkdir(parents=True, exist_ok=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    print('检查阿里云 Linux 3 软件仓库：'+' '.join(names), flush=True)
    with tempfile.TemporaryDirectory(dir=str(ROOT)) as d:
        tmp = Path(d)
        found = {}
        try:
            for channel in ('os', 'updates'):
                for name, file, url in latest(channel, tmp, names):
                    if name not in found or rpm.labelCompare(evr(file), evr(found[name][0])) > 0:
                        found[name] = file, url
        except subprocess.CalledProcessError:
            if all(os.access(str(BIN/name), os.X_OK) for name in names):
                print('阿里云仓库不可达，暂用本机已安装版本。', file=sys.stderr)
                return
            raise
        for name in names:
            if name not in found:
                raise ValueError('未找到适用的 RPM：'+name)
            publish(name, *found[name], tmp)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit('阿里云用户目录软件安装失败：'+str(error))
