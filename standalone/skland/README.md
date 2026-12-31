# 森空岛游戏每日签到

支持明日方舟和终末地，使用 [AEtherside/skland-kit](https://github.com/AEtherside/skland-kit) 0.3.5。脚本独立于 DSH，由 Node-RED 每天北京时间 18:10 调用受限 SSH 命令 `skland-checkin`。未登记账号时计划空跑成功，不产生异常告警。

## 扫码登记和账号管理

在 home-server 私人交互终端运行：

```sh
sudo -u skland-checkin /srv/apps/checkin/skland/checkin.py add 名称
```

用森空岛 App 打开终端显示的链接，扫码并确认。随后选择要启用的游戏角色，回车全部启用。登记只获取授权和角色绑定，不执行签到。链接和凭据不要转发或发到工单。

- `list`：查看账号本地编号、名称和开关。
- `rename 编号 新名称`：修改显示名称，不影响授权、角色和历史。
- `login 编号`：重新扫码授权，保留已存在角色的开关；拒绝覆盖成另一个森空岛账号。
- `disable 编号` / `enable 编号`：停用或恢复整个账号。
- `roles [编号]`：列出游戏角色；`discover 编号` 重新读取绑定，新发现的角色默认停用。
- `disable-role 账号 角色编号` / `enable-role 账号 角色编号`：调整单个角色。
- `status [账号]`：只查询今日状态，不领取；`run` 由调度使用，会按需签到。

账号或角色停用时保留授权和提交记录。多个账号并行执行，同一账号的多个角色顺序执行，避免共享 token 刷新互相覆盖。

## 私有数据

工作目录为 `/srv/persistent/data/skland-checkin/`，属主为 `skland-checkin`，目录 0700、文件 0600。

- `accounts.json` 保存本地随机 ID、显示名称、启用状态和凭据相对路径，不含供应商用户 ID 或令牌。
- 各账号 `auth.json` 保存森空岛 `uid/cred/token/did`，由 skland-kit 的账号独占存储适配器更新。
- 各账号 `roles.json` 保存游戏、角色参数、显示资料和启用状态。角色结果使用稳定本地编号，不把游戏 UID 送入 Node-RED 或 Discord。
- 每个角色的 `skland-角色编号.attempt.json` 保存当天提交前检查点。不要删除它来重试。

## 判断和告警

先查询，已签不提交；明确未签才写入检查点并提交一次。响应丢失只复查。明日方舟按服务端 `currentTs` 和当天 records 判断，终末地使用 `hasToday`。签到状态从未签变为已签即确认成功；没有回执时奖励明细标为未确认，不虚构积分变化。token 鉴权失败时最多刷新一次，cred 失效需要重新扫码。

Node-RED 的 `loginWatch/lastCheckin` 只保存账号本地编号、显示名称、角色本地编号、游戏类型和结果。授权失效走 `credential-alerts`，漏跑、查询失败、结果未确认和恢复走 `automation-alerts`，按账号和角色分别去重。森空岛不是模型 Provider，不进入 Provider Center。

## 测试和恢复

在导出的 `standalone/skland/` 运行：

```sh
npm ci --ignore-scripts
node --test provider.test.mjs scan.test.mjs
python3 -B -m unittest -v test_checkin.py
```

测试不访问真实账号、不发起签到或 Discord 消息。`flow.json` 是 Node-RED 单页导出，权威运行流程在 `/srv/persistent/data/node-red/flows.json`。

恢复时先安装共用的 `core/standalone` 和本目录，运行 `npm ci --ignore-scripts`，再将 `checkin.py`、`README.md`、`flow.json` 安装到 `/srv/apps/checkin/skland/`。配置独立系统账号、固定 sudoers、login-watch 命令和巡检后，恢复私有账号目录。缺少账号时计划为空操作；有未决提交时先按检查点复查，不要重发。
