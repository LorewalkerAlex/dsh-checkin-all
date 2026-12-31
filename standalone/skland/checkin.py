#!/usr/bin/python3
"""Standalone Skland game attendance for Arknights and Endfield."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import syslog

HERE = Path(__file__).resolve().parent
CORE = HERE.parent if (HERE.parent / 'accounts.py').exists() else HERE.parents[1] / 'core' / 'standalone'
sys.path.insert(0, str(CORE))
from accounts import Accounts, AccountError, lock, validate, write_private

HOME = Path(os.environ.get('SKLAND_HOME', '/srv/persistent/data/skland-checkin'))
store = Accounts(HOME)
NODE = '/opt/node-v24.22.3-linux-x64/bin/node'
WORKER = CORE / 'skland' / 'worker.mjs'
GAME = {'arknights': '明日方舟', 'endfield': '终末地'}
SUCCESS = {'claimed', 'already_claimed', 'disabled'}
FAILURES = ('needs_login', 'unconfirmed', 'query_failed', 'execution_failed', 'day_changed', 'inactive')


class Failure(Exception):
    pass


def worker(action, directory=None, timeout=230):
    env = {'CHECKIN_HOME': str(directory)} if directory else {}
    try:
        proc = subprocess.run([NODE, str(WORKER), action], env=env, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=None if action == 'login' else subprocess.PIPE,
                              text=True, check=False)
        result = json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise Failure('execution_failed') from None
    if not isinstance(result, dict):
        raise Failure('execution_failed')
    return result


def role_file(account):
    return store.directory(account) / 'roles.json'


def read_roles(account):
    try:
        doc = json.loads(role_file(account).read_text())
        rows = doc['roles']
        if not isinstance(rows, list) or not rows:
            raise ValueError
        ids = set()
        for role in rows:
            if role['kind'] not in GAME or role['gameId'] not in (1, 3) or type(role['enabled']) is not bool:
                raise ValueError
            if not isinstance(role['id'], str) or len(role['id']) != 12 or role['id'] in ids:
                raise ValueError
            int(role['id'], 16)
            ids.add(role['id'])
        return rows
    except (OSError, ValueError, TypeError, KeyError):
        raise AccountError('角色配置异常，请重新登录或恢复 roles.json') from None


def save_roles(account, roles):
    write_private(role_file(account), {'roles': roles})


def role_label(role):
    label = GAME.get(role.get('kind'), '未知游戏')
    detail = role.get('nickname') or role.get('channel') or ''
    return f"{label} · {detail}" if detail else label


def choose_roles(roles):
    for index, role in enumerate(roles, 1):
        print(f"{index}. {role_label(role)}")
    answer = input('选择启用的角色编号（逗号分隔，回车全部启用）：').strip()
    selected = set(range(1, len(roles) + 1)) if not answer else set()
    if answer:
        try:
            selected = {int(item.strip()) for item in answer.split(',')}
        except ValueError:
            raise Failure('角色编号无效') from None
    if not selected or not selected.issubset(set(range(1, len(roles) + 1))):
        raise Failure('至少选择一个有效角色')
    for index, role in enumerate(roles, 1):
        role['enabled'] = index in selected
    return roles


def merge_roles(current, discovered):
    old = {role['id']: role for role in current}
    for role in discovered:
        role['enabled'] = old.get(role['id'], {}).get('enabled', False)
    return discovered


def login_account(name=None):
    if not sys.stdout.isatty():
        raise Failure('请在私人交互终端登录')
    result = worker('login', timeout=330)
    if not isinstance(result.get('auth'), dict) or not isinstance(result.get('roles'), list):
        raise Failure('登录未完成，未修改账号配置')
    return result['auth'], result['roles']


def execute(account, action):
    row = {'id': account.id, 'alias': account.alias}
    try:
        if not account.enabled:
            return dict(row, outcome='disabled', roles=[])
        with lock(store.directory(account) / 'lock'):
            account = store.resolve(account.id)
            row['alias'] = account.alias
            if not account.enabled:
                return dict(row, outcome='disabled', roles=[])
            roles = read_roles(account)
            result = worker(action, store.directory(account))
            if isinstance(result.get('roles'), list):
                outcomes = result['roles']
            else:
                outcome = result.get('outcome') if result.get('outcome') in FAILURES else 'execution_failed'
                outcomes = [{'id': role['id'], 'kind': role['kind'], 'outcome': outcome}
                            for role in roles if role['enabled']]
            safe = []
            known = {role['id']: role['kind'] for role in roles}
            for item in outcomes:
                if item.get('id') not in known:
                    continue
                outcome = item.get('outcome')
                if outcome not in (*SUCCESS, *FAILURES, 'status'):
                    outcome = 'execution_failed'
                safe.append({'id': item['id'], 'kind': known[item['id']], 'outcome': outcome,
                             **({'checked': item['checked']} if action == 'status' and type(item.get('checked')) is bool else {})})
            if not safe:
                raise Failure('execution_failed')
            failed = next((kind for kind in FAILURES if any(role['outcome'] == kind for role in safe)), None)
            aggregate = failed or ('claimed' if any(role['outcome'] == 'claimed' for role in safe) else 'already_claimed')
            if action == 'run':
                for role in safe:
                    syslog.syslog(syslog.LOG_ERR if role['outcome'] not in SUCCESS else syslog.LOG_INFO,
                                  f"account={account.id} role={role['id']} game={role['kind']} outcome={role['outcome']}")
            return dict(row, outcome=aggregate, roles=safe)
    except (Failure, AccountError, OSError) as exc:
        outcome = str(exc) if str(exc) in FAILURES else 'execution_failed'
        if action == 'run':
            syslog.syslog(syslog.LOG_ERR, f'account={account.id} outcome={outcome}')
        return dict(row, outcome=outcome, roles=[])
    except Exception:
        if action == 'run':
            syslog.syslog(syslog.LOG_ERR, f'account={account.id} outcome=execution_failed')
        return dict(row, outcome='execution_failed', roles=[])


def batch(action, accounts):
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda account: execute(account, action), accounts))


def print_roles(account):
    for role in read_roles(account):
        print(account.id, account.alias, role['id'], role_label(role), '启用' if role['enabled'] else '停用')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description='森空岛多账号、多角色游戏签到')
    parser.add_argument('action', choices=['add', 'login', 'list', 'rename', 'enable', 'disable', 'roles',
                                          'discover', 'enable-role', 'disable-role', 'status', 'run'])
    parser.add_argument('values', nargs='*')
    args = parser.parse_args()
    action, values = args.action, args.values
    if action in ('add', 'enable', 'disable', 'discover', 'enable-role', 'disable-role') and not values:
        parser.error('该操作需要账号名称或编号')
    if action in ('list', 'run') and values:
        parser.error('该操作不接受额外参数')
    accounts = store.entries()
    if action == 'add':
        if len(values) != 1:
            parser.error('add 需要一个名称')
        name = validate(values[0])
        if any(name in (row.id, row.alias) for row in accounts):
            raise AccountError('名称已使用，请用 login 更新同一账号')
        auth, roles = login_account()
        roles = choose_roles(roles)
        account = store.register(name, auth)
        save_roles(account, roles)
        print(account.id, account.alias, '已授权，等待定时签到；登记过程未领取奖励')
        return 0
    if action == 'list':
        for row in accounts:
            print(row.id, row.name or '（未命名）', '启用' if row.enabled else '停用')
        if not accounts:
            print('尚未登记账号')
        return 0
    if not accounts:
        if action == 'run':
            print(json.dumps({'accounts': []}, ensure_ascii=False))
            return 0
        raise AccountError('尚未登记账号，请使用 add 指定名称')
    if action == 'rename':
        if len(values) == 1:
            row = store.update(None, name=values[0])
        elif len(values) == 2:
            row = store.update(values[0], name=values[1])
        else:
            parser.error('rename 需要新名称，或账号编号和新名称')
        print(row.id, '名称已更新为', row.alias)
        return 0
    if action == 'login':
        if len(values) > 1:
            parser.error('login 最多接受一个账号')
        account = store.resolve(values[0] if values else None)
        auth, discovered = login_account()
        with lock(store.directory(account) / 'lock'):
            current = store.resolve(account.id)
            store.save(current, auth)
            save_roles(current, merge_roles(read_roles(current), discovered))
        print(current.alias, '已授权，角色开关已保留；未领取奖励')
        return 0
    if action in ('enable', 'disable'):
        if len(values) != 1:
            parser.error('该操作需要一个账号')
        row = store.update(values[0], enabled=action == 'enable')
        print(row.alias, '已启用' if row.enabled else '已停用，保留授权和记录')
        return 0
    if action == 'roles':
        selected = [store.resolve(values[0])] if values else accounts
        for account in selected:
            print_roles(account)
        return 0
    if action == 'discover':
        if len(values) != 1:
            parser.error('discover 需要一个账号')
        account = store.resolve(values[0])
        with lock(store.directory(account) / 'lock'):
            result = worker('bindings', store.directory(account), timeout=60)
            if not isinstance(result.get('roles'), list):
                raise Failure('角色查询失败')
            save_roles(account, merge_roles(read_roles(account), result['roles']))
        print_roles(account)
        return 0
    if action in ('enable-role', 'disable-role'):
        if len(values) != 2:
            parser.error('该操作需要账号和角色编号')
        account = store.resolve(values[0])
        with lock(store.directory(account) / 'lock'):
            roles = read_roles(account)
            matches = [role for role in roles if role['id'] == values[1]]
            if not matches:
                raise AccountError('角色不存在')
            matches[0]['enabled'] = action == 'enable-role'
            save_roles(account, roles)
        print(account.alias, values[1], '已启用' if action == 'enable-role' else '已停用')
        return 0
    selected = [store.resolve(values[0])] if values else accounts
    if len(values) > 1:
        parser.error('该操作最多接受一个账号')
    rows = batch(action, selected)
    if action == 'status':
        for row in rows:
            if not row['roles']:
                print(row['alias'], '停用' if row['outcome'] == 'disabled' else '查询失败')
            for role in row['roles']:
                labels = {'checked': '今日已签' if role.get('checked') else '今日未签', 'disabled': '停用',
                          'needs_login': '需要重新登录'}
                print(row['alias'], role['id'], GAME[role['kind']], labels.get(role['outcome'], '查询失败'))
        return int(any(row['outcome'] not in SUCCESS for row in rows))
    print(json.dumps({'accounts': rows}, ensure_ascii=False))
    return int(any(row['outcome'] not in SUCCESS for row in rows))


if __name__ == '__main__':
    syslog.openlog('skland-checkin', syslog.LOG_PID)
    try:
        sys.exit(main())
    except (Failure, AccountError) as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit('操作未确认，请检查网络、授权或接口格式 ' + type(exc).__name__)
