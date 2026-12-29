# 独立签到脚本

基于 [AIcivilization/dsh-checkin-all](https://github.com/AIcivilization/dsh-checkin-all) 1.5.14，保留 MIT 许可。main 跟踪上游，standalone 分支提供独立入口。上游的其他 provider 源码保留，当前独立入口只支持 WorkBuddy 国内版。

## 使用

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

## 扩展

每家一个入口，按 workbuddy.mjs 实现 id、day、read、claim、already 和 verify。daily.mjs 共用互斥、每日提交记录和只读重查。只返回必要的数值、状态与枚举，原始响应、凭据和异常不得进入记录。为新入口增加离线样例和导出清单，单独接入调度。导出目录不包含 DSH、插件面板、内置调度或批量执行入口。
