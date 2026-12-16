# PixelPort 像素港

在浏览器中创作、发布和游玩像素小游戏。首次启动时通过 SQLite 任务队列构建并发布六款作品，账号可自行注册。无需模型 Key 即可体验离线版。

[演示视频](PixelPort-demo.mp4) · [系统设计](docs/design.md) · [验收与协作记录](docs/delivery.md)

![游戏发现页](docs/home.jpg)

## 在本机启动

需要 Docker Desktop（Linux 容器）或 Docker Engine 与 Compose v2。请留出 4173 和 4174 两个端口。首次构建需要拉取 Python 3.12 基础镜像并安装 Python 依赖。在仓库根目录执行

```sh
docker compose up -d --build
```

打开 [首页](http://localhost:4173)，对象服务的[健康检查](http://127.0.0.1:4174/health)应返回 ok。SQLite 随 web 服务初始化，数据库和对象各有自己的持久卷。无需手动建表或键入预置密码。

```sh
docker compose ps
docker compose logs --tail 50 web objects
docker compose down
```

最后一条命令停止服务并保留数据。再次启动会保留既有游戏包，修改 runtime 后新生成的作品才会使用新版。

## 直接用 Python 启动

后端由 Python 3.12、FastAPI、Uvicorn、Pydantic、HTTPX 和 SQLite 组成。静态页面和游戏脚本在浏览器里运行。手动启动前先停止占用相同端口的 Compose 服务。在 Windows PowerShell 中执行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend
```

Linux 和 macOS 用 `.venv/bin/python` 代替上面的解释器路径。`python -m backend` 默认同时启动两个服务，可用 `python -m backend web` 或 `python -m backend objects` 分开运行。手动启动时默认使用 `data/db` 和 `data/objects`，与 Compose 命名卷独立。请勿同时启动多个消费者访问同一个数据库。

原版 Compose 用户在同一目录运行 `docker compose up -d --build` 即可继续使用原数据库、会话、游戏和素材。保留原项目名，不要删除数据卷。

## 现场演示

1. 在首页筛选或搜索，点击卡片后点击“开始游戏”。键盘、鼠标和触屏操作说明会在画面中显示。
2. 点“创作游戏”进入登录，选择注册。使用邮箱和至少 8 位密码，登录态有效期七天。
3. 输入“《极光信使》让企鹅在冰川接住 10 颗冰晶，限时 30 秒，波浪轨迹”。可选一张 PNG、JPEG、WebP 作为角色，或选 MP4 动态背景、TXT 创意补充。单文件最大 5 MiB，文本最大 4096 字节。请仅上传适合公开的素材。
4. 点击“生成游戏”。查看步骤和 manifest 链接，预览加载后可以发布。可重新打开历史任务，修改创意后生成新作品。试试“8 秒接住 100 颗冰晶”，本地规划器将进入 Repair 并调整目标。
5. 退出登录，在首页找到新作并游玩。浏览器网络面板可看到来自 4174 端口的 manifest、HTML、JS 和素材。发布无需重启服务。

![创作与预览](docs/create.jpg)

## 模型与环境

默认使用可解释的本地规则规划，**没有模型推理**。本地及模型两条路径共用校验、关卡编译、存储、预览和发布。支持跳跃、闪避、接物、自由收集，受限于六种场景。视觉封面来自本地原创图集，上传图片可替换角色。

要连接真实模型，将 [.env.example](.env.example) 复制为 `.env`，填入获准用于应用的 Responses 兼容服务与密钥，重新执行启动命令。切勿提交密钥。配置后创建任务会将创意、补充文本和可选图片发送给服务，视频仅作为游戏背景。配置无效会显示失败，不会悄悄降级。

| 变量 | 用途 |
| --- | --- |
| MODEL_KEY | 仅服务端使用，留空使用本地规则 |
| MODEL_BASE | API 根路径，包含 /v1，代码追加 /responses。应使用可信 HTTPS 服务 |
| MODEL_NAME | 支持文本及可选图片输入的模型标识 |
| PUBLIC_STORE | 浏览器访问对象服务的源，不含结尾斜线。本地默认为 http://127.0.0.1:4174 |

## 验证和交付

以下命令使用 Python 3.12 虚拟环境。单元测试自动创建临时数据库，测试结束后清理。浏览器脚本需要本机 Chrome 和正在运行的服务，录制脚本还需要 Docker Compose。浏览器测试会增加游玩计数，媒体测试与录制会创建账号和作品，录制会更新同名视频与证据。建议使用本地规划模式。

```sh
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.browser --media
.\.venv\Scripts\python.exe -m tests.demo
```

视频中的作品由测试账号创建，使用隔离数据库录制，首次运行可按步骤重新生成。
