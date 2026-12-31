from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from accounts import AccountError, Accounts, lock, write_private


class TestAccounts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Accounts(self.root)
        self.original = {'uid': 'one', 'token': 'private'}
        write_private(self.root / 'auth.json', self.original)

    def test_import_rename_and_reuse_name(self):
        path = self.root / 'workbuddy.attempt.json'
        path.write_text('history')
        first, = self.store.import_existing()
        self.assertIsNone(first.name)
        self.assertEqual(first.alias, first.id)
        old = (self.root / 'auth.json').stat().st_ino
        renamed = self.store.update(None, name='测试甲')
        self.assertEqual(renamed.id, first.id)
        self.assertEqual(self.store.resolve('测试甲'), self.store.resolve(first.id))
        self.assertEqual(self.store.read(renamed), self.original)
        self.assertEqual((self.root / 'auth.json').stat().st_ino, old)
        self.assertEqual((self.store.directory(renamed) / path.name).read_text(), 'history')
        self.store.update(first.id, name='测试乙')
        other = self.store.register('测试甲', {'uid': 'two'})
        self.assertNotEqual(other.id, first.id)
        self.assertNotIn('测试甲', other.credentials)
        self.assertEqual(self.store.directory(other).stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.store.directory(other)/'auth.json').stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.store.config.stat().st_mode & 0o777, 0o600)
        self.assertNotIn('private', self.store.config.read_text())
        self.assertNotIn('one', self.store.config.read_text())
        with self.assertRaises(AccountError):
            self.store.resolve()

    def test_import_preserves_disabled_and_atomic_updates(self):
        folder = self.root/'accounts'/'old'
        folder.mkdir(parents=True)
        write_private(folder/'auth.json', {'uid':'two'})
        (folder/'disabled').touch()
        a, b = self.store.import_existing()
        self.assertEqual(b.name, 'old')
        self.assertFalse(b.enabled)
        with lock(self.root/'lock'):
            with self.assertRaises(AccountError):
                self.store.update(a.id, enabled=False)
            self.store.update('old', name='new')
        self.assertFalse(self.store.resolve('new').enabled)
        self.store.update('new', enabled=True)
        self.assertTrue(self.store.resolve(b.id).enabled)
        self.store.save(b, {'uid':'two','token':'renewed'})
        self.assertEqual(self.store.read(b)['token'], 'renewed')
        with self.assertRaises(AccountError):
            self.store.import_existing()

    def test_no_duplicate_or_overwrite(self):
        row, = self.store.import_existing()
        second = self.store.register('example', {'uid':'two'})
        before = self.store.config.read_bytes()
        with self.assertRaises(AccountError):
            self.store.save(row, {'uid':'two'})
        for name,uid in [('example','three'),('other','one'),('extra',''),(row.id,'three')]:
            with self.assertRaises(AccountError):
                self.store.register(name, {'uid':uid})
        for name in ('', '../other', 'a\n', 'x/y', '@here', '-flag', 'a'*25, 'example', second.id):
            with self.assertRaises(AccountError):
                self.store.update(row.id, name=name)
        self.assertEqual(self.store.config.read_bytes(), before)
        self.assertEqual(self.store.read(row), self.original)

    def test_malformed_registry_never_overwritten(self):
        self.store.import_existing()
        doc = json.loads(self.store.config.read_text())
        for ref in ('../auth.json','/auth.json','accounts/../auth.json','accounts/link/auth.json'):
            doc['accounts'][0]['credentials'] = ref
            (self.root/'accounts').mkdir(exist_ok=True)
            if ref.endswith('link/auth.json'):
                (self.root/'accounts/link').symlink_to(self.root)
            write_private(self.store.config,doc)
            with self.assertRaises(AccountError):
                self.store.entries()
        self.store.config.write_text('{')
        with self.assertRaises(AccountError):
            self.store.register('test',{'uid':'two'})
        self.assertEqual(self.store.config.read_text(),'{')

    def test_new_provider_and_config_driven_names(self):
        (self.root/'auth.json').unlink()
        row = self.store.register('example', self.original)
        doc = json.loads(self.store.config.read_text())
        doc['accounts'][0].update(name='changed',enabled=False)
        write_private(self.store.config, doc)
        loaded = Accounts(self.root).resolve('changed')
        self.assertEqual(loaded.id,row.id)
        self.assertFalse(loaded.enabled)
        self.assertEqual(self.store.read(loaded),self.original)
