"""Private per-provider registry. Display names never select a filesystem path."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile

ALIAS = re.compile(r'[A-Za-z0-9一-鿿][A-Za-z0-9一-鿿_-]{0,23}')
LOCAL_ID = re.compile(r'[0-9a-f]{12}')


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


def write_private(path, data):
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        try:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


@dataclass(frozen=True)
class Account:
    id: str
    name: str | None
    enabled: bool
    credentials: str

    @property
    def alias(self):
        return self.name or self.id


class Accounts:
    def __init__(self, root):
        self.root = Path(root)
        self.config = self.root / 'accounts.json'
        self.mutex = self.root / 'registration.lock'

    def directory(self, account):
        # Accept only the original root file or one direct child of accounts/.
        ref = account.credentials
        if ref == 'auth.json':
            return self.root
        parts = ref.split('/')
        if len(parts) != 3 or parts[0] != 'accounts' or parts[2] != 'auth.json':
            raise AccountError('凭据路径无效')
        base = self.root / 'accounts'
        path = base / validate(parts[1])
        if base.is_symlink() or path.is_symlink():
            raise AccountError('账号目录不能使用符号链接')
        return path

    def _validate(self, rows):
        keys, paths = set(), set()
        for row in rows:
            if not LOCAL_ID.fullmatch(row.id) or type(row.enabled) is not bool:
                raise AccountError('账号编号或开关无效')
            if row.name is not None:
                validate(row.name)
            self.directory(row)
            if keys.intersection((row.id, row.alias)) or row.credentials in paths:
                raise AccountError('账号编号、别名或凭据引用重复')
            keys.update((row.id, row.alias))
            paths.add(row.credentials)
        return rows

    def entries(self):
        if self.config.is_symlink():
            raise AccountError('账号配置不能使用符号链接')
        if not self.config.exists():
            if (self.root/'auth.json').exists() or (self.root/'accounts').exists():
                raise AccountError('缺少 accounts.json，请先导入或恢复账号配置')
            return []
        try:
            doc = json.loads(self.config.read_text())
            if set(doc) != {'accounts'} or not isinstance(doc['accounts'], list):
                raise ValueError
            return self._validate([Account(**item) for item in doc['accounts']])
        except (OSError, AttributeError, TypeError, KeyError, ValueError):
            raise AccountError('accounts.json 无法读取，原配置已保留') from None

    def _write(self, rows):
        write_private(self.config, {'accounts': [asdict(row) for row in self._validate(rows)]})

    def resolve(self, key=None):
        rows = self.entries()
        if key is None:
            if len(rows) == 1:
                return rows[0]
            raise AccountError('请指定账号别名或本地编号')
        for row in rows:
            if key in (row.id, row.alias):
                return row
        raise AccountError('账号不存在')

    def read(self, row):
        path = self.directory(row) / 'auth.json'
        if path.is_symlink() or not path.is_file():
            raise AccountError('缺少账号授权文件')
        try:
            auth = json.loads(path.read_text())
            if not isinstance(auth, dict) or not auth.get('uid'):
                raise ValueError
            return auth
        except (OSError, ValueError):
            raise AccountError('账号授权文件异常') from None

    def update(self, key, *, name=None, enabled=None):
        with lock(self.mutex):
            rows = self.entries()
            old = self.resolve(key)
            with lock(self.directory(old) / 'lock'):
                new = replace(old, name=validate(name) if name is not None else old.name,
                              enabled=old.enabled if enabled is None else enabled)
                rows[rows.index(old)] = new
                self._write(rows)
                return new

    def save(self, row, auth):
        """Refresh under the account lock. Never replace a different provider identity."""
        if self.read(row)['uid'] != auth.get('uid'):
            raise AccountError('登录账号不符，原授权已保留')
        write_private(self.directory(row) / 'auth.json', auth)

    def register(self, name, auth):
        validate(name)
        if not auth.get('uid'):
            raise AccountError('未确认账号')
        with lock(self.mutex):
            rows = self.entries()
            for other in rows:
                if self.read(other)['uid'] == auth['uid']:
                    raise AccountError(f'该账号已登记为 {other.alias}，没有重复添加')
            key = secrets.token_hex(6)
            row = Account(key, name, True, f'accounts/{key}/auth.json')
            self._validate(rows + [row])
            path = self.directory(row)
            path.parent.mkdir(mode=0o700, exist_ok=True)
            path.mkdir(mode=0o700)
            try:
                write_private(path / 'auth.json', auth)
                self._write(rows + [row])
            except Exception:
                (path / 'auth.json').unlink(missing_ok=True)
                path.rmdir()
                if not rows and not any(path.parent.iterdir()):
                    path.parent.rmdir()
                raise
            return row

    def import_existing(self):
        """Explicit one-time import. Preserve credentials, locks and check-in journals in place."""
        with lock(self.mutex):
            if self.config.exists() or self.config.is_symlink():
                raise AccountError('已有账号配置，拒绝覆盖')
            base = self.root / 'accounts'
            if base.is_symlink():
                raise AccountError('账号目录不能使用符号链接')
            folders = [self.root] + (sorted(base.iterdir()) if base.exists() else [])
            rows, users = [], set()
            for path in folders:
                if path.is_symlink():
                    raise AccountError('账号目录不能使用符号链接')
                if not (path / 'auth.json').is_file():
                    continue
                name = None if path == self.root else validate(path.name)
                ref = str((path / 'auth.json').relative_to(self.root))
                row = Account(secrets.token_hex(6), name, not (path / 'disabled').exists(), ref)
                uid = self.read(row)['uid']
                if uid in users:
                    raise AccountError('存在重复账号，未导入')
                users.add(uid)
                rows.append(row)
            if not rows:
                raise AccountError('没有可导入的账号')
            self._write(rows)
            return rows
