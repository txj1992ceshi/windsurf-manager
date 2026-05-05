# Windsurf Automation Toolkit

用于批量注册 Windsurf 账号、保存鉴权产物，并在本地浏览器环境里复用这些会话。


## 功能

- 批量注册 Windsurf 账号并写出鉴权产物
- 自动从 CloudMail 收取验证码并导入服务器 WindsurfAPI 账号池
- 将鉴权产物转换为 Camoufox 可复用的会话格式
- 按账号顺序打开定价页，便于人工处理支付流程

## 脚本说明

- `windsurf_register.py`: 通过 CloudMail API 批量创建邮箱、注册 Windsurf、保存会话文件
- `control_server.py`: 本地控制面板，提供补 1 个 / 补 3 个和日志查看
- `start_windsurf_manager.sh`: 一键启动 SSH 隧道 + 本地控制面板
- `top_up_windsurf.sh`: 一键触发补号任务
- `camoufox_windsurf.py`: 用单个保存的会话在 Camoufox 中打开 Windsurf
- `camoufox_pricing_queue.py`: 依次用多个保存的会话打开定价页
- `playwright_windsurf.py`: 用 Playwright Chromium 复用保存的会话
- `windsurf_session.py`: 浏览器脚本共享的会话归一化与注入工具

## 环境要求

- Python 3.9+
- CloudMail


## 安装

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -r requirements.txt
```

安装完 Python 依赖后，再执行浏览器初始化：

```powershell
python -m camoufox fetch
```


## 配置

把 `.env.example` 复制为 `.env`，并替换成你自己的 CloudMail 与本地服务配置。

必填字段：

- `CLOUDMAIL_BASE_URL`
- `CLOUDMAIL_ADMIN_EMAIL`
- `CLOUDMAIL_ADMIN_PASSWORD`
- `CLOUDMAIL_DOMAIN`

可选字段：

- `EMAIL_PREFIX_LENGTH`
- `REGISTER_PASSWORD_LENGTH`
- `DISPLAY_NAME_LENGTH`
- `CLOUDMAIL_POLL_INTERVAL_SECONDS`
- `CLOUDMAIL_POLL_TIMEOUT_SECONDS`
- `WINDSURF_POOL_API_BASE_URL`
- `WINDSURF_POOL_API_KEY`

当前示例文件见 `.env.example`，其中字段含义如下：

- `CLOUDMAIL_BASE_URL`: CloudMail OpenAPI 地址
- `CLOUDMAIL_ADMIN_EMAIL`: 用于调用 `/api/public/genToken` 的管理员账号
- `CLOUDMAIL_ADMIN_PASSWORD`: 管理员密码
- `CLOUDMAIL_DOMAIN`: 新注册邮箱所使用的域名，不带 `@`
- `EMAIL_PREFIX_LENGTH`: 随机邮箱前缀长度
- `REGISTER_PASSWORD_LENGTH`: 注册账号生成的密码长度
- `DISPLAY_NAME_LENGTH`: 注册账号显示名中的随机串长度
- `CLOUDMAIL_POLL_INTERVAL_SECONDS`: 轮询邮件间隔
- `CLOUDMAIL_POLL_TIMEOUT_SECONDS`: 等待验证码邮件的超时时间
- `WINDSURF_POOL_API_BASE_URL`: WindsurfAPI 导入地址
- `WINDSURF_POOL_API_KEY`: 导入账号到 WindsurfAPI 时使用的 Bearer API Key

## 常用命令

一键启动本地补池栈：

```bash
./start_windsurf_manager.sh
```

一键补 1 个 / 3 个：

```bash
./top_up_windsurf.sh 1
./top_up_windsurf.sh 3
```

Mac 上也可以直接双击：

- `start_windsurf_manager.command`
- `top_up_windsurf_1.command`
- `top_up_windsurf_3.command`

批量注册账号：

```bash
python windsurf_register.py --count 1 --output-dir auth_output
```

如果你还没把 `.env` 改好，也可以直接在命令行一次性传入真实配置：

```bash
python windsurf_register.py \
  --count 1 \
  --output-dir auth_output \
  --cloudmail-base-url 'https://你的真实-cloudmail-地址' \
  --cloudmail-admin-email '你的真实管理员邮箱' \
  --cloudmail-admin-password '你的真实管理员密码' \
  --cloudmail-domain '你的真实收信域名' \
  --windsurf-pool-api-base-url 'http://127.0.0.1:3003' \
  --windsurf-pool-api-key '你的 WindsurfAPI API_KEY'
```

注意：

- 这里的参数会覆盖 `.env`
- 你之前那种只在 zsh 里敲 `CLOUDMAIL_BASE_URL=...` 但不 `export` 的写法，不会传给 Python 子进程


依次打开所有账号的试用页：

```powershell
python camoufox_pricing_queue.py --non-interactive --accounts-root auth_output --url https://windsurf.com/pricing
```

## 本地操作面板（容器版）

如果你不想直接盲敲命令，可以启动一个本地控制面板：

```bash
docker compose up -d --build
```

然后在浏览器打开：

```text
http://127.0.0.1:3310
```

第一版面板支持：

- 检查 `.env` 是否仍是占位符
- 检查 `WindsurfAPI` 池地址是否可达
- 一键补 `1` 个 / `3` 个
- 查看最近任务状态和日志

注意：

- 容器模式会默认把 `WINDSURF_POOL_API_BASE_URL` 覆盖成 `http://host.docker.internal:3003`
- 这要求你先在宿主机建立 SSH 隧道，把本机 `3003` 转发到 Vultr 的 `127.0.0.1:3003`

## 这次修补

`windsurf_register.py` 已补上 `WindsurfPostAuth` 所需的 `X-Devin-Auth1-Token` 请求头。

如果你看到过这类错误：

```text
401 Client Error: Unauthorized for url: https://windsurf.com/_backend/exa.seat_management_pb.SeatManagementService/WindsurfPostAuth
```

现在这个问题已经修掉，完整链路已验证通过：

- CloudMail 收验证码
- 完成 Windsurf 注册
- 导入服务器 WindsurfAPI 池


## 输出目录

- `auth_output/`: 每个账号一份鉴权文件与汇总文件
- `control_state/`: 本地控制面板的任务状态与日志
- `.camoufox-pricing-queue/`: Camoufox 顺序打开定价页时的本地 profile

## 鸣谢

[LINUX DO - 新的理想型社区](https://linux.do)
