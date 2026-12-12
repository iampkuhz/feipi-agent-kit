"""workbench multica feitato。"""
import json
from pathlib import Path


def run(args):
    from lib.bootstrap import prepare

    result = prepare(args.launch.absolute(), args.checkout.absolute())
    print(json.dumps(result, ensure_ascii=False))


def register(commands):
    entry = commands.add_parser('feitato', help='准备 Multica 工单的 Feitato Mode')
    parser = entry.add_subparsers(dest='operation', required=True).add_parser('prepare', help='按项目固定版本装配目标 Git checkout')
    parser.add_argument('--launch', type=Path, required=True, help='Multica 注入项目上下文的启动目录')
    parser.add_argument('--checkout', type=Path, required=True, help='本轮原生检出或 in_place 的 Git 根')
    parser.set_defaults(run=run)
