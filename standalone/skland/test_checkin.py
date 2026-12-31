import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class Checkin(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'SKLAND_HOME': str(self.root)}))
        spec = importlib.util.spec_from_file_location('skland_checkin', Path(__file__).with_name('checkin.py'))
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.enterContext(patch.object(self.module.sys.stdout, 'isatty', return_value=True))
        self.auth = {'uid': 'user', 'cred': 'private', 'token': 'private', 'did': 'device'}
        self.roles = [
            {'id': '000000000001', 'kind': 'arknights', 'gameId': 1, 'uid': 'ark', 'nickname': '博士', 'enabled': True},
            {'id': '000000000002', 'kind': 'endfield', 'gameId': 3, 'roleId': 'end', 'serverId': '1', 'nickname': '管理员', 'enabled': True},
        ]

    def call(self, *args):
        return self.module.main()

    def add(self):
        with patch.object(self.module, 'worker', return_value={'auth': self.auth, 'roles': self.roles}), \
             patch.object(self.module.sys, 'argv', ['checkin.py', 'add', '测试甲']), \
             patch('builtins.input', return_value=''), \
             contextlib.redirect_stdout(io.StringIO()), patch('sys.stdout.isatty', return_value=True):
            self.assertEqual(self.call(), 0)
        return self.module.store.entries()[0]

    def test_add_rename_and_role_switches_keep_secrets_out_of_registry(self):
        account = self.add()
        registry = self.module.store.config.read_text()
        self.assertNotIn('private', registry)
        self.assertNotIn('user', registry)
        self.assertNotIn('ark', registry)
        self.assertEqual(self.module.store.resolve('测试甲').id, account.id)
        with patch.object(self.module.sys, 'argv', ['checkin.py', 'rename', account.id, '改名后']):
            self.assertEqual(self.call(), 0)
        self.assertEqual(self.module.store.resolve('改名后').id, account.id)
        with patch.object(self.module.sys, 'argv', ['checkin.py', 'disable-role', account.id, '000000000002']):
            self.assertEqual(self.call(), 0)
        roles = self.module.read_roles(account)
        self.assertTrue(roles[0]['enabled'])
        self.assertFalse(roles[1]['enabled'])

    def test_run_returns_separate_role_outcomes_and_partial_failure(self):
        account = self.add()
        result = {'roles': [
            {'id': '000000000001', 'kind': 'arknights', 'outcome': 'claimed'},
            {'id': '000000000002', 'kind': 'endfield', 'outcome': 'needs_login'},
        ]}
        with patch.object(self.module, 'worker', return_value=result), \
             patch.object(self.module.sys, 'argv', ['checkin.py', 'run']), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.call(), 1)
        rows = json.loads(output.getvalue())['accounts']
        self.assertEqual(rows[0]['id'], account.id)
        self.assertEqual(rows[0]['outcome'], 'needs_login')
        self.assertEqual([role['outcome'] for role in rows[0]['roles']], ['claimed', 'needs_login'])
        self.assertNotIn('private', output.getvalue())

    def test_empty_registry_is_a_scheduled_noop(self):
        with patch.object(self.module.sys, 'argv', ['checkin.py', 'run']), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.call(), 0)
        self.assertEqual(json.loads(output.getvalue()), {'accounts': []})

    def test_status_prints_actual_checked_flags(self):
        self.add()
        result = {'roles': [
            {'id': '000000000001', 'kind': 'arknights', 'outcome': 'status', 'checked': True},
            {'id': '000000000002', 'kind': 'endfield', 'outcome': 'status', 'checked': False},
        ]}
        with patch.object(self.module, 'worker', return_value=result), \
             patch.object(self.module.sys, 'argv', ['checkin.py', 'status']), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.call(), 0)
        self.assertIn('今日已签', output.getvalue())
        self.assertIn('今日未签', output.getvalue())
        self.assertNotIn('查询失败', output.getvalue())

    def test_reauth_preserves_role_switches_and_rejects_account_mismatch(self):
        account = self.add()
        roles = self.module.read_roles(account)
        roles[1]['enabled'] = False
        self.module.save_roles(account, roles)
        discovered = [dict(role) for role in self.roles]
        with patch.object(self.module, 'worker', return_value={'auth': self.auth, 'roles': discovered}), \
             patch.object(self.module.sys, 'argv', ['checkin.py', 'login', account.id]), \
             contextlib.redirect_stdout(io.StringIO()), patch('sys.stdout.isatty', return_value=True):
            self.assertEqual(self.call(), 0)
        self.assertFalse(self.module.read_roles(account)[1]['enabled'])
        with self.assertRaises(self.module.AccountError):
            self.module.store.save(account, {**self.auth, 'uid': 'different'})


if __name__ == '__main__':
    unittest.main()
