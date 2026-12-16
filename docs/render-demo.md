# Render Free 在线作品演示

仅用于作品展示。提供两种独立部署入口：公开的每浏览器临时沙盒，以及密码保护的共享演示。两者均可切换销售、Regional BA 和客户模拟账号，不用于真实业务。不要输入个人资料、真实订单或凭据。

## 推荐选项：Public Interactive Sandbox

使用同一个仓库、Python 3 / Free、空 Root Directory 和原 Build Command：`pip install -r requirements-render.txt`。不增加依赖或基础设施。

**Start Command：**

```sh
gunicorn 'inventory_app.sandbox:create_sandbox_app()' --bind 0.0.0.0:$PORT --workers 1 --worker-class sync --threads 1 --timeout 120 --error-logfile -
```

Health Check Path 为 `/healthz`。Environment 中保留 `PYTHON_VERSION=3.13.18`，配置独立随机 `INVENTORY_SECRET_KEY`（至少 32 字符，建议 `secrets.token_urlsafe(48)`）；公开入口不需要、也不读取 `INVENTORY_DEMO_PASSWORD`。`PORT` 由 Render 提供。不要设置数据库 URL、Demo Mode 或沙盒 ID；公开入口忽略本地数据库环境变量。密钥仅在 Dashboard 管理，不写入 Git。

访客无需密码，首页点击 **Start Interactive Demo** 创建 General Dataset；Start 和 End 均为 CSRF 保护的 POST。普通首页访问、静态资源、健康检查和未知 URL 不创建数据库。独立签名、Secure/HttpOnly/SameSite=Lax 的非持久 Cookie 标识沙盒，另有独立业务 session Cookie。账号切换和个人重置保留沙盒身份；同一浏览器会话的标签页共享沙盒，不同浏览器上下文隔离。浏览器可能恢复会话 Cookie，但服务器 TTL 仍强制执行。

同一 Start 表单的重复提交不会创建第二个沙盒；已有沙盒的 Start 请求引导继续体验。End 的 POST 清除沙盒身份与业务会话，重定向后的首页会建立新的匿名 CSRF 会话，这是正常行为。

### 集中管理的限制

默认值位于 `inventory_app/sandbox_store.py` 的 `SandboxLimits`；首版不提供一组容易误配的 Dashboard 调优开关。调整限制属于后续代码变更。

| 项目 | 默认限制 |
| --- | --- |
| 沙盒数量 | 5；满额拒绝新建，不驱逐有效访客 |
| 空闲 / 最长存活 | 15 分钟 / 1 小时，使用服务器单调真实时间，与 Demo Clock 无关 |
| 全站新建 | 3 次/分钟，清 Cookie 不能绕过此额度 |
| 单沙盒动态请求 | 60 次/分钟，包括会发生到期结算的 GET |
| 全站动态请求 | 180 次/分钟；未知 URL 也计数 |
| 单沙盒 / 全站重置 | 1 次/分钟 / 5 次/分钟 |
| Demo Clock | 每沙盒 6 次/分钟，单次最多推进 24 小时 |
| SQLite 主文件 | 每沙盒 4 MiB，所有连接设置 `max_page_count` 硬上限 |
| 临时目录 | 64 MiB 预算；创建和业务请求前统计，预留一份最大数据库及回滚日志和 64 KiB 余量 |
| 连接资源 | `NullPool`，连接用完即关闭；单连接 512 KiB 建议页面缓存，SQLite 锁等待 3 秒 |

限流返回 429，容量满返回 503，空间不足返回 507；429/503 提供 `Retry-After: 60`。无效提交也可能消耗额度。健康检查和静态资源不计入动态请求额度，也不延长沙盒寿命。End Demo 在全站/个人请求额度或目录空间耗尽时仍可使用，但继续要求有效沙盒、CSRF 和当前 generation。

目录默认 `/tmp/vehicle-inventory-public-sandboxes`，与共享密码版及本地数据库路径完全不同。每个沙盒位于随机 ID 对应的专属子目录。只清理自己的已验证生成目录，拒绝链接、越界路径和异常嵌套目录。生命周期注册表和限流记录仅在内存保存，大小有界，销毁时一起释放。

过期清理由请求触发，无心跳、后台线程、cron 或外部存储。清理先关闭会话和连接，活跃请求的资源租约会阻止删除。End Demo 在请求结束时销毁本沙盒并清除身份。worker 持有目录独占锁，启动时先获得锁再清理旧 worker 的临时数据；第二个 owner 会拒绝启动，防止误删运行中的数据库。**必须保持一个 sync worker、一个线程，不使用 `--preload`，不使用多进程/多实例共享此目录。**

重置仅恢复自己的 General Dataset，保留原有确认、事务、CSRF 和 generation 保护，服务端拒绝在线备份与 Controlled Dataset。初始化失败不发布半成品沙盒，重置失败回滚当前事务。过期、存储消失或会话身份不匹配的 POST 返回错误，不自动创建场景或重放操作；访客需回首页主动重新开始。

Render Free 的休眠、重启、重新部署可能在 TTL 到期前丢失全部沙盒。容量、空间和内存限流用于低流量作品展示，并非防 DDoS 或高并发承诺；单同步 worker 会串行处理初始化、报表和重置。64 MiB 是应用层目录预算而非操作系统磁盘配额，回滚日志计入检查和预留空间，宿主机磁盘不足仍可能失败。

### 从密码版切换或回退

1. 将已审核的代码由所有者另行提交并推送到部署分支（本轮没有执行）。
2. 在现有 Render 服务中把 Start Command 改为上述 `create_sandbox_app()`；确认签名密钥和 Health Check Path，手动部署。无需修改 Build Command 或创建新数据库。
3. 使用两个独立浏览器/隐私上下文验收：无需密码进入首页，Start 后各自切换模拟角色；推进一方时钟、下单和重置不影响另一方；End 后旧请求不能继续。不要把同一浏览器的两个普通标签页当作独立沙盒。
4. 如需回退，将 Start Command 恢复为下方 `create_online_app()`，确认 `INVENTORY_DEMO_PASSWORD` 已配置，再手动部署。固定用户名仍为 `demo`。两个入口使用不同 Cookie 名和目录，不迁移体验记录；部署重启可能让两种临时数据都重新初始化。

本地运行仍沿用 README 原命令和原数据库，不调用公开工厂。公开入口与本地/共享入口共用业务函数，但所有请求都只使用请求开始时选定的 engine、session factory 和 clock，不修改全局资源来切库。

### 公开沙盒验证记录

2026-12-16，Windows / Python 3.13.0，使用仓库已有 `.venv-render` 和测试临时数据库：

- `.venv-render/Scripts/python.exe -m pytest -q --tb=short`：**319 passed**，包括 45 项新增沙盒测试与原有 274 项回归；最终运行 52.26 秒。
- `python -m compileall -q inventory_app tests/test_sandbox_lifecycle.py tests/test_sandbox_flows.py`、`pip check`、`git diff --check` 通过。
- 新测试覆盖两个客户端全部表快照隔离、销售/客户/BA 流程、预留/排队/退出/释放、FIFO、订单和报表、个人重置、旧 generation/session、Cookie 篡改与路径输入、CSRF、备份伪造、TTL、主动结束、数量/空间/限流、重复 Start、SQLite 硬页面上限、连接关闭、初始化/重置失败回滚、owner 锁和启动孤儿清理。
- Chromium 真实浏览器抽查：1440×900、390×844、减少动态效果；首页、导航、时钟和重置页面，无所检查页面的横向溢出；键盘 Start 和选账号可用。两个独立 browser context 验证一方重置不改变另一方时钟；客户角色切换、个人重置和 End 正常，控制台无错误。临时测试服务已关闭。
- **未实测 Linux Gunicorn、Render 云端、Python 3.13.18 或云端负载/内存表现**。浏览器使用本机 Flask 测试服务，不是生产 Gunicorn/TLS 验证；本次不是全浏览器兼容性审计。

主代理负责后端实现、集成与最终验证；worker 完成模板与业务流程测试文件，后续因会话额度中止，由主代理完成测试调试；explorer 完成独立静态审查，发现的请求时钟兼容性和错误处理问题已修正。没有新增依赖、改变部署配置文件或修改本地数据库，没有 commit、push 或云端部署。

## 密码保护共享演示（保留兼容）

## Dashboard 配置

本轮只准备文件，不创建服务、不提交或推送。后续由仓库所有者将这些文件提供给 Render 后，在 **New → Web Service** 中选择仓库及部署分支：

| 字段 | 值 |
| --- | --- |
| Language / Runtime | Python 3 |
| Instance Type | Free |
| Root Directory | 留空（仓库根目录） |
| Build Command | `pip install -r requirements-render.txt` |
| Start Command | `gunicorn 'inventory_app.online:create_online_app()' --bind 0.0.0.0:$PORT --workers 1 --worker-class sync --threads 1 --timeout 120 --error-logfile -` |
| Health Check Path | `/healthz` |
| Auto-Deploy | 建议 Disabled，手动控制作品演示更新 |

在 Environment 中设置：

| 环境变量 | 配置 |
| --- | --- |
| `PYTHON_VERSION` | `3.13.18`（完整版本号） |
| `INVENTORY_DEMO_PASSWORD` | 独立随机密码，至少 16 字符，建议随机生成 32 字节以上 |
| `INVENTORY_SECRET_KEY` | 与密码不同的随机签名密钥，至少 32 字符，建议随机生成 48 字节以上 |

密码和密钥只填入 Dashboard，不写入源码、文档、URL 或提交记录。可在自己的可信终端运行 `python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成密码，另运行 `python -c "import secrets; print(secrets.token_urlsafe(48))"` 生成签名密钥。不要复用本地应用密钥。`PORT` 由 Render 提供；不要另设 `INVENTORY_DATABASE_URL` 或 `INVENTORY_DEMO_MODE`，在线入口固定使用独立 SQLite 和 Demo Mode，并忽略这两个本地选项。

访问 HTTPS 地址时，浏览器弹出 HTTP Basic 登录框：用户名 **`demo`**，密码为 `INVENTORY_DEMO_PASSWORD`。授权后进入 Simulated accounts 选择模拟身份；切换身份不需要重新输入共享密码。浏览器可能缓存 Basic 凭据，结束演示请关闭专用隐私窗口；没有应用内 Basic 注销功能。换密码需更新环境变量并重新部署，旧密码随后失效。

## 启动与数据生命周期

- 云端工厂 `inventory_app.online:create_online_app()` 在 worker 启动时调用现有事务式初始化，缺失/空数据库自动创建 **General Demo Dataset**（120 辆车）。不在 Build 阶段 seed，不需要额外 init-db、定时任务或磁盘服务。
- Render Linux 默认路径为 `/tmp/vehicle-inventory-render-demo/online.sqlite`。数据库和备份不来自仓库；本地默认 `instance/inventory.sqlite`、Ordinary Mode 数据库及原有 `flask --app inventory_app run` 方式不变。
- 已初始化数据库保留业务修改、数据集和 generation；不会在每次启动重置。无法读取、损坏或模式不匹配时启动失败，不删除文件后重试。现有初始化函数仍执行必要的兼容性升级。
- 文件丢失后的下次启动会重新生成 General 数据。Render Free 的文件系统是临时的，重启、重新部署或休眠后数据可能消失；这属于演示预期，不能承诺保留订单。Free 服务空闲 15 分钟后会休眠，首次唤醒有等待时间，且有月度免费时数限制。
- 保持 **一个服务实例、一个 sync worker、一个线程**。限流是单进程有界内存窗口，进程重启会清空；多 worker 会分散计数并增加 SQLite 写竞争。此方案适合低流量、受邀作品演示，不提供 DDoS 防护或持久审计服务。不要添加 `--preload` 或自行扩容。

## 在线访问与共享状态保护

- 除无业务信息的 `/healthz` GET/HEAD 外，页面、静态资源、CSV 和业务 POST 均需正确密码；门禁先于数据库请求上下文运行。密码/密钥缺失或过短会拒绝启动。
- 密码使用恒定时间摘要比较。全站一分钟内累计 20 次失败认证后，在校验密码前返回 `429` 和 `Retry-After: 60`；冷却期间正确密码也暂时受限，最多等待 60 秒后重试。此最小实现采用全局窗口，不信任访客可伪造的 IP 转发头；有意刷错密码仍可影响其他访客的可用性。
- 所有授权写请求共享每分钟 60 次额度，时钟请求另限每分钟 6 次；达到限制等待 60 秒后重试。账号切换不能重置额度。无效提交也计数。
- 通过密码门禁后，`/demo/reset` GET/POST 均返回 `403`（匿名先返回 `401`，认证冷却期先返回 `429`），在线隐藏重置链接，同时禁止通过该入口生成备份。业务 CSV 导出保留，仍受密码门禁及模拟 BA 角色权限控制。
- Demo Clock 保留以演示到期、冷却及 FIFO；单次最多向前 24 小时。时间和业务操作会影响其他访客，建议协调演示时段。持有共享密码的访客可以选择任何模拟角色，这不是用户间数据隔离。
- 继续使用现有 CSRF 校验、模拟角色权限、事务和业务限制。在线 cookie 使用独立名称、Secure、HttpOnly、SameSite=Lax；响应禁止缓存并声明 HSTS。只通过 Render HTTPS 地址访问，不能把 Basic 密码放在 URL 中。
- 数据恢复由所有者控制：需要全新场景时，由所有者在 Render 手动重新部署；文件系统被重建后自动初始化。网页不提供重置或备份管理功能。

## 验证和验收

隔离虚拟环境中运行：

```text
python -m pytest tests/test_online.py -q
python -m pytest -q
```

测试覆盖 General 首次初始化、重复启动保留修改、丢失存储重建、损坏数据库拒绝覆盖、环境隔离、认证/限流、账号切换、销售预留 → 客户预览/下单 → 销售历史 → BA 报表/CSV，以及到期 FIFO、时钟边界、CSRF 和重置/备份禁用。

正式部署后的验收：匿名访问业务 URL 应弹出密码框；`/healthz` 返回 `ok`；登录后看到 ONLINE PORTFOLIO DEMO 和共享模拟数据提示；切换三种角色完成流程；重置 URL 为 403。重新部署后检查 General 数据可用。不要把本地 Flask 测试客户端通过视为 Render 或 Linux Gunicorn 实际启动成功。

本轮验证记录（Windows / Python 3.13.0）：新增专项 **11 passed**，全量 **274 passed**；`pip check` 和 `git diff --check` 通过。使用独立临时数据库和随机测试凭据启动本机 Flask HTTP 服务，检查了 1440×900 与 390×844 页面、键盘账号选择、时钟推进、客户切换和重置 403；无所检查页面的横向溢出或控制台错误。该浏览器抽查不等同于全部路由/浏览器兼容性审计，也没有验证 Render TLS。Gunicorn 23.0.0 已安装，但 Windows 执行时报 `ModuleNotFoundError: fcntl`，本机无可用 WSL；**Linux Gunicorn、指定 Python 3.13.18 和 Render 实际部署尚未实测**。依赖装于 `.venv-render`，未改变系统 Python。主代理实施与验证，explorer 代理完成独立静态审查。

官方依据：[Flask 部署](https://render.com/docs/deploy-flask)、[Python 版本设置](https://render.com/docs/python-version)、[Free 限制与临时文件系统](https://render.com/docs/free)、[Python 3.13.18](https://www.python.org/downloads/release/python-31318/)。
