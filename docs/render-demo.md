# Render Free 在线作品演示

仅用于作品展示。访客共享同一份模拟业务数据，可以切换销售、Regional BA 和客户账号；这不是生产系统或真实身份认证。不要输入个人资料、真实订单或凭据。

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
