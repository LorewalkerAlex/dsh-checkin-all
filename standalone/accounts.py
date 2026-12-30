"""Local account directories shared by provider adapters (Linux, Python 3.10+)."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

# Aliases are also displayed in dashboards, logs and notifications.
ALIAS = re.compile(r'[A-Za-z0-9一-鿿][A-Za-z0-9一-鿿_-]{0,23}')


class AccountError(Exception):
    pass


def validate(name):
    if not isinstance(name, str) or not ALIAS.fullmatch(name):
        raise AccountError('别名限 1 至 24 个汉字、字母、数字、下划线或短横线，首位须为汉字或字母数字')
    return name


@contextmanager
def lock(path):
    with path.open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AccountError('账号忙，请稍后再试') from None
        yield


class Accounts:
    """One root per provider. Keep the original single-account directory as main."""
    def __init__(self, root):
        self.root = Path(root)
        self.extra = self.root / 'accounts'

    def directory(self, name):
        validate(name)
        path = self.root if name == 'main' else self.extra / name
        if self.extra.is_symlink() or path.is_symlink():
            raise AccountError('账号目录不能使用符号链接')
        return path

    def names(self):
        names = ['main'] if (self.root / 'auth.json').exists() else []
        if self.extra.is_symlink():
            raise AccountError('账号目录不能使用符号链接')
        if self.extra.exists():
            names.extend(sorted(p.name for p in self.extra.iterdir()
                                if p.name != 'main' and ALIAS.fullmatch(p.name)
                                and not p.is_symlink() and (p / 'auth.json').is_file()))
        return names

    def read(self, name):
        path = self.directory(name) / 'auth.json'
        if path.is_symlink() or not path.is_file():
            raise AccountError('账号不存在')
        try:
            auth = json.loads(path.read_text())
            if not isinstance(auth, dict) or not auth.get('uid'):
                raise ValueError
            return auth
        except (OSError, ValueError):
            raise AccountError('账号授权文件异常') from None

    def enabled(self, name):
        return not (self.directory(name) / 'disabled').exists()

    def set_enabled(self, name, enabled):
        path = self.directory(name)
        if name not in self.names():
            raise AccountError('账号不存在')
        with lock(path / 'lock'):
            marker = path / 'disabled'
            if enabled:
                marker.unlink(missing_ok=True)
            else:
                marker.touch(mode=0o600)

    def save(self, name, auth):
        """Caller holds the account lock. A refresh cannot reassign an alias."""
        path = self.directory(name)
        if (path / 'auth.json').exists() and self.read(name)['uid'] != auth['uid']:
            raise AccountError('登录账号与别名不符，原授权已保留')
        with NamedTemporaryFile('w', dir=path, delete=False) as f:
            try:
                json.dump(auth, f)
                f.flush()
                os.fsync(f.fileno())
                os.replace(f.name, path / 'auth.json')
            finally:
                Path(f.name).unlink(missing_ok=True)

    def register(self, name, auth, *, add):
        path = self.directory(name)
        if not auth.get('uid'):
            raise AccountError('未确认账号')
        # Don't hold a lock during interactive login. Check again before committing.
        with lock(self.root / 'registration.lock'):
            names = self.names()
            if add and name in names:
                raise AccountError('别名已存在，请用 login 更新原账号')
            if not add and name != 'main' and name not in names:
                raise AccountError('新增账号请使用 add')
            for other in names:
                if other != name and self.read(other)['uid'] == auth['uid']:
                    raise AccountError(f'该账号已登记为 {other}，没有重复添加')
            if name != 'main':
                self.extra.mkdir(mode=0o700, exist_ok=True)
                path.mkdir(mode=0o700, exist_ok=True)
            with lock(path / 'lock'):
                self.save(name, auth)
