# PixelPort 像素港

在浏览器中创作、发布和游玩像素小游戏。首次启动时通过 SQLite 任务队列构建并发布六款作品，账号可自行注册。无需模型 Key 即可体验离线版。

[演示视频](PixelPort-demo.mp4) · [系统设计](docs/design.md) · [验收与协作记录](docs/delivery.md)

![游戏发现页](docs/home.jpg)

## V2.5 个人主页、游戏详情与排行榜

从[排行榜](http://127.0.0.1:4273/rankings)切换热门、新作和点赞榜，按玩法筛选。首页保留点击封面直接游玩，也可点「详情」查看操作、参与讨论、分享游戏和 Remix。点击作者进入主页，登录后可关注作者、修改自己的资料、浏览关注动态。

[主页](docs/v25-profile.png) · [游戏详情](docs/v25-detail.png) · [排行榜](docs/v25-rankings.png) · [计分、接口与离线复测](docs/v25.md)

## V2.4 创作工作台、版本管理与 Remix

登录进入[工作台](http://127.0.0.1:4273/studio)，按作品查看草稿、已发布版本与历史记录。在创作页可先保存文字和素材选择，稍后返回继续。生成后点「参数与版本」即可调整玩法参数、比较版本、从旧版本恢复出新草稿，或管理发布状态。

内置样例支持一键 Remix。自己的版本可在工作台复制，其他人的作品须已发布并由作者开启 Remix。参数编辑、恢复和 Remix 均使用本地构建与浏览器试玩，不调用付费模型。

[工作台截图](docs/v24-projects.png) · [版本对比](docs/v24-editor.png) · [操作说明、接口与测试](docs/v24.md)

## V2.3 多模态参考与像素美术

1. 登录进入创作工作室。输入「《云端邮局》粉色兔子在晨光花园，40 秒接住 8 颗星星，3 条命」。
2. 在「像素美术」区分别选择角色和背景的「AI 生成」。无模型时按钮显示「本地绘制」。不点按钮则使用内置素材。
3. 可先将上传用途改为「仅作参考」，上传图片或 MP4。生成后查看画面、色板、分镜和验收记录。参考文件不会进入游戏包。选作背景的 MP4 会随作品完整打包。
4. 在「我的素材库」里选择已上传或生成的图片替换角色、背景，或跨作品复用。修改版本时默认沿用原图，需要重绘时重新选择生成。

[素材库](docs/v23-library.png) · [试玩画面](docs/v23-stage.png) · [实现与测试边界](docs/v23.md)

本地分析提取尺寸、色板、主体比例、视频变化和简单位移。文本模型设计像素矩阵和场景参数，Python 渲染 PNG。物体识别和场景语义分析需要接入支持图像的模型、启用 MODEL_VISION 并在每次提交前明确勾选。默认不向模型发送画面。

## V2.2 自动试玩、需求验收与智能修复

登录后进入创作页，输入「《极光接力》企鹅接住冰晶，40 秒接住 8 颗，3 条命，每 6 秒触发 2 秒护盾」。生成后在预览下方查看「需求验收与试玩」。点击轮次可展开失败原因、下一轮修复方式、配置对照、实际触发次数和三局成绩。刷新后可在「我的作品」中重新打开记录。

8 种玩法都使用真实浏览器，先验证启动和操作，再以静置、普通和进阶策略加速试玩。至少一个主动策略通关才能交付新作品。静置获胜会提示难度偏低。报告中的三局只对应当前关卡，不能推算真实玩家胜率。系统核对可识别的结构化要求，超出引擎范围的数值调整会单独展示。

[验收界面](docs/v22-quality.jpg) · [三组 DeepSeek 回归记录](docs/v22-deepseek.json) · [实现与边界](docs/design.md)

## V2.1 创作引擎

在创作页选「经营咖啡店」，或输入「《晨光咖啡》经营咖啡店，采豆、萃取、加奶，交付订单赚金币升级，60 秒完成 6 单，分 3 阶段」。执行计划展示目标、阶段、任务状态和耗时。预览后可说「改成 75 秒」观察逻辑复用。首页可按模拟经营筛选已发布作品。

[执行计划截图](docs/agent-plan.jpg) · [经营游戏截图](docs/workshop.jpg) · [任务规划与编译协议](docs/design.md)

本地模式提供咖啡、农场、工厂的示例配方。模型模式通过有界的资源变化、奖励与升级操作生成不同的配方，编译成独立的 logic.js。多阶段作品最多 4 个等时阶段，街机游戏按阶段变速，经营游戏调整每单收益。默认的上传、预览、发布与独立对象存储协议保持兼容。

## 首页互动与推荐

- “探索游戏”支持关键词、玩法筛选，按最新、热门或最多点赞排序。点击封面进入游戏，点击卡片底部按钮可独立点赞、评论、收藏。
- 登录后点“我的收藏”查看个人列表，再次点“已收藏”即可移除。评论公开展示，限 500 字，作者可以删除自己的评论。
- “为你推荐”和顶部轮播根据登录后的收藏、点赞、评论及游戏加载记录推荐相似玩法、主题和作者。推荐理由显示在卡片上。游客和新账号先看到热门作品。推荐在 Python 后端计算，不消耗模型 Token。
- 登录后收藏《深海拾光》，再打开“为你推荐”，查看收集玩法的《花田快递》及其推荐理由。

## 在本机启动

需要 Docker Desktop（Linux 容器）或 Docker Engine 与 Compose v2。请留出 4273 和 4274 两个端口。首次构建需要拉取 Python 3.12 基础镜像并安装 Python 依赖和 Chromium。在仓库根目录执行

```sh
docker compose up -d --build
```

打开 [首页](http://127.0.0.1:4273)，对象服务的[健康检查](http://127.0.0.1:4274/health)应返回 ok。SQLite 随 web 服务初始化，数据库和对象各有自己的持久卷。无需手动建表或键入预置密码。

```sh
docker compose ps
docker compose logs --tail 50 web objects qa
docker compose down
```

最后一条命令停止服务并保留数据。再次启动会保留既有游戏包，修改 runtime 后新生成的作品才会使用新版。

## 直接用 Python 启动

直接运行还需要本机安装 Chrome，也可用 CHROMIUM 指向本地 Chromium。此时自动试玩使用本机浏览器，建议优先使用 Compose 的断网容器。后端由 Python 3.12、FastAPI、Uvicorn、Pydantic、HTTPX 和 SQLite 组成。静态页面和游戏脚本在浏览器里运行。手动启动前先停止占用相同端口的 Compose 服务。在 Windows PowerShell 中执行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m backend
```

Linux 和 macOS 用 `.venv/bin/python` 代替上面的解释器路径。`python -m backend` 默认同时启动两个服务，可用 `python -m backend web` 或 `python -m backend objects` 分开运行。手动启动时默认使用 `data/db` 和 `data/objects`，与 Compose 命名卷独立。请勿同时启动多个消费者访问同一个数据库。

原版 Compose 用户在同一目录运行 `docker compose up -d --build` 即可继续使用原数据库、会话、游戏和素材。保留原项目名，不要删除数据卷。

## 现场演示

1. 在首页筛选或搜索，点击卡片后点击“开始游戏”。键盘、鼠标和触屏操作说明会在画面中显示。
2. 点“创作游戏”进入登录，选择注册。使用邮箱和至少 8 位密码，登录态有效期七天。
3. 输入“《极光信使》让企鹅在冰川接住 10 颗冰晶，限时 30 秒，波浪轨迹”。可用 PNG、JPEG、WebP 作为角色或背景，MP4 作为动态背景，TXT 补充创意。单文件最大 5 MiB，文本最大 4096 字节。请仅上传适合公开的素材。
4. 点击“生成游戏”。查看步骤和 manifest 链接，预览加载后可以发布。选中成功版本后输入“改成 55 秒，每 6 秒触发 2 秒护盾”。每次修改保留原作并创建新草稿，旧发布链接不变。点“新建”可以清空上下文。试试“8 秒接住 100 颗冰晶”，本地规划器将进入 Repair 并调整目标。
5. 退出登录，在首页找到新作并游玩。浏览器网络面板可看到来自 4274 端口的 manifest、HTML、JS 和素材。发布无需重启服务。

![创作与预览](docs/create.jpg)

## 模型与环境

无密钥时使用本地规则。模型模式默认接入 [DeepSeek Chat Completions](https://api-docs.deepseek.com/zh-cn/)，无效配置会报错，不会自动改用本地规则。两种模式都支持跳跃、闪避、接物、自由收集、打砖块、贪吃蛇、自由挑战和模拟经营。自由挑战的星星、追踪者、磁铁、清屏与计时事件由独立规则组合。支持键鼠和触屏、暂停、重玩、可选音效。

首次配置可复制 [.env.example](.env.example) 为 .env，已有文件只修改对应条目。密钥仅在本机保存。修改后运行 `docker compose up -d --build`。模型模式下多轮创意、TXT 及素材的色彩和运动统计可发往配置的服务，默认不发送图片或视频。常规生成使用 3 次模型调用，选择 AI 绘制或视觉理解共增加 1 次设计请求，生成多阶段曲线可能另加 1 次。规格可修正一次，构建阶段最多修复两轮。单任务含所有角色和重试最多请求模型 6 次，本地规则修正和浏览器试玩不调用模型。复用既有程序时可省去代码生成调用。不要在公开环境无鉴权开放计费服务。

| 变量 | 用途 |
| --- | --- |
| DEEPSEEK_API_KEY | 仅 web 后端读取。兼容旧变量 MODEL_KEY，两者都留空时使用本地规则 |
| MODEL_BASE / MODEL_NAME | 默认 https://api.deepseek.com 和 deepseek-flash |
| MODEL_API / MODEL_VISION | 默认 chat 和 0。支持 responses。设为 1 后允许逐任务选择向兼容的模型发送缩略图及关键帧 |
| INPUT_USD_PER_M / OUTPUT_USD_PER_M | 可同时指定每百万输入、输出 Token 的美元单价。默认按 [DeepSeek 价格表](https://api-docs.deepseek.com/quick_start/pricing) 的 Flash / V4 Pro 缓存命中和时段估算，未扣除节假日、折扣。其他模型未填单价时显示未知 |
| WEB_PORT / OBJECT_PORT / PUBLIC_STORE | 本地端口 4273 / 4274 与浏览器可访问的对象源 http://127.0.0.1:4274。更改对象端口需同步调整源 |

[真实模型调用明细](docs/deepseek.json) 和 [浏览器与修复验证](docs/delivery.md) 记录了这次两轮实测。作品包包含独立 logic.js、引擎、关卡、页面、清单和可选素材，旧包继续兼容。

## 验证和交付

以下命令使用 Python 3.12 虚拟环境。单元测试自动创建临时数据库，测试结束后清理。浏览器脚本需要本机 Chrome 和正在运行的服务，录制脚本还需要 Docker Compose。浏览器测试会增加游玩计数，媒体测试与录制会创建账号和作品，录制会更新同名视频与证据。连接模型时 --media 和 tests.demo 将产生实际 API 费用。普通 tests.browser 和单元测试无需模型费用。

```sh
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.community_browser
.\.venv\Scripts\python.exe -m tests.browser --media
.\.venv\Scripts\python.exe -m tests.demo
```

视频中的作品由测试账号在本次本地部署中创建。全新卷初始化六个样例，不附带个人数据库。录制脚本生成主流程，当前交付视频另外附有计时修正后的实机片段。
