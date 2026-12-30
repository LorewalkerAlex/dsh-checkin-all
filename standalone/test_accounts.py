from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from accounts import AccountError, Accounts, lock


class TestAccounts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Accounts(self.root)
        self.store.register('main', {'uid': 'one'}, add=False)

    def test_existing_and_new(self):
        self.store.register('小号', {'uid':'two'}, add=True)
        self.assertEqual(self.store.names(), ['main', '小号'])
        self.assertEqual(self.store.directory('main'), self.root)
        child = self.store.directory('小号')
        self.assertEqual(child.stat().st_mode & 0o777, 0o700)
        self.assertEqual((child / 'auth.json').stat().st_mode & 0o777, 0o600)
        self.store.set_enabled('小号', False)
        self.store.register('小号', {'uid':'two','token':'renewed'}, add=False)
        self.assertFalse(self.store.enabled('小号'))
        self.assertTrue(self.store.enabled('main'))
        self.store.set_enabled('小号', True)
        self.assertTrue(self.store.enabled('小号'))

    def test_no_duplicate_or_overwrite(self):
        for name, uid, add in [('main','two',True),('main','two',False),('second','one',True),
                               ('ghost','two',False),('extra','',True)]:
            with self.assertRaises(AccountError):
                self.store.register(name, {'uid': uid}, add=add)
        self.assertEqual(self.store.names(), ['main'])
        self.assertEqual(self.store.read('main'), {'uid':'one'})

    def test_independent_locks_and_paths(self):
        with lock(self.root/'lock'):
            with self.assertRaises(AccountError):
                self.store.register('main', {'uid':'one'}, add=False)
            self.store.register('test-02', {'uid':'two'}, add=True)
        for bad in ('', '../main', 'main\n', 'x/y', '@here', '-flag', 'a'*25):
            with self.assertRaises(AccountError):
                self.store.directory(bad)
        (self.root/'accounts'/'link').symlink_to(self.root)
        with self.assertRaises(AccountError):
            self.store.directory('link')
