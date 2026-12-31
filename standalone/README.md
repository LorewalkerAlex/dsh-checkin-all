# 独立签到脚本

基于 [AIcivilization/dsh-checkin-all](https://github.com/AIcivilization/dsh-checkin-all) 1.5.14，保留 MIT 许可。main 跟踪上游，standalone 分支提供独立入口。上游的其他 provider 源码保留，当前独立入口支持 WorkBuddy 国内版和森空岛游戏签到。

## WorkBuddy 使用

用 Node.js 24.2+，无需安装 npm 依赖。将 CHECKIN_HOME 指向账号独占的私有目录（0700）。由自己的授权程序维护目录内的 auth.json（0600），字段 token、uid 和可选 enterprise。请勿把账号目录放进仓库。脚本不负责登录或刷新令牌。

```sh
node --test standalone/daily.test.mjs
bash standalone/export.sh workbuddy /absolute/new-directory
cd /absolute/new-directory
export CHECKIN_HOME="$HOME/.local/state/checkin/workbuddy"
node standalone/workbuddy.mjs status
node standalone/workbuddy.mjs run
```

status 只查，run 可由 Node-RED 等外部调度器按需执行。每次输出一行 JSON。成功查询、确认本次到账（claimed）或已领（already_claimed，本次计 0）退出码为 0。其他结果退出码为 1。遇到 needs_login 可由授权程序续期后重查。inactive 表示未开放或无资格，query_failed 表示查询失败，unconfirmed 表示领取结果未知，credit_mismatch 表示积分与预期不符。

北京时间每天至多一次提交。提交前写入 workbuddy.attempt.json，之后即使进程中断，再运行也只复查。请保留该文件，切换账号时换目录。复查对照已签标志、今日奖励、累计签到积分差值以及可用的领取回执。延迟到账可再运行 run 复核。单独查询不能追溯领取前的累计值。

## 森空岛使用

森空岛入口支持明日方舟和终末地，SDK 固定为 [AEtherside/skland-kit](https://github.com/AEtherside/skland-kit) 0.3.5，MIT 许可。账号管理、扫码登录、多角色和部署方法见 [standalone/skland/README.md](skland/README.md)。

```sh
node --test standalone/skland/provider.test.mjs standalone/skland/scan.test.mjs
python3 -B -m unittest discover -s standalone/skland -p test_checkin.py
bash standalone/export.sh skland /absolute/new-directory
cd /absolute/new-directory/standalone/skland
npm ci --ignore-scripts
```

森空岛同样复用 daily.mjs 的每日提交保护，每个角色有独立检查点。扫码登记不领取奖励；status 只查，run 才按需签到。未登记账号时批量 run 返回空列表并成功退出，供 Node-RED 空跑。

## 扩展

每家一个入口，按 workbuddy.mjs 实现 id、day、read、claim、already 和 verify。daily.mjs 共用互斥、每日提交记录和只读重查。只返回必要的数值、状态与枚举，原始响应、凭据和异常不得进入记录。为新入口增加离线样例和导出清单，单独接入调度。导出目录不包含 DSH、插件面板、内置调度或批量执行入口。

## 多账号

`accounts.py` 供 Linux 下 Python 3.10+ 的授权与调度程序使用。沿用上游 `lib/providers/buddy.js` 的账号列表、独立显示名称和稳定标识，参考 `lib/checkin-secrets.js` 的加锁与原子写入。每家服务独占一个 0700 私有目录。私有 `accounts.json` 中的每项包含以下字段。

| 字段 | 用途 |
| --- | --- |
| id | 随机生成的本地编号，关联执行结果与告警。不要改动或复用 |
| name | 可修改的显示名称，未命名时为 null，界面显示本地编号 |
| enabled | 是否参与定时任务 |
| credentials | 相对于私有目录的凭据文件路径。新账号用 accounts/编号/auth.json，迁移时沿用原路径 |

令牌、续期数据和供应商用户标识只保存在单独的 auth.json，配置和凭据均为 0600。授权程序获取并验证 uid 后再登记，同一 uid 不重复注册。显示名称不得用敏感信息，不用于选取存储目录或关联历史。

```python
from accounts import Accounts, lock

accounts = Accounts(private_root)
# 已有旧版数据时先单独执行一次 accounts.import_existing()，不覆盖已有配置。
row = accounts.register(display_name, verified_auth)
accounts.update(row.id, name=new_display_name)
for entry in accounts.entries():
    if entry.enabled:
        directory = accounts.directory(entry)
        with lock(directory / 'lock'):
            current = accounts.resolve(entry.id)
            if current.enabled:
                run_provider(current.id, current.alias, directory)
```

上述示例中的 run_provider 由调用方实现。为每次调用单独设置 CHECKIN_HOME，使用 resolve 按编号或名称选择账号。无参数时只允许选中唯一账号。暂停用 update(row.id, enabled=False)。重新授权或续期时，在账号锁内用 save 写回，拒绝换成其他用户。更名不搬动凭据、锁和当日提交记录。读取错误或冲突会终止配置写入。

测试命令为 `python3 -B -m unittest discover -s standalone -p test_accounts.py`。
