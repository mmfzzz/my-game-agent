# PixelPort 系统设计

## 拓扑与取舍

```mermaid
flowchart LR
  B[浏览器] -->|4273| W[FastAPI 静态页面和 API]
  W --> D[(SQLite WAL)]
  W --> Q[异步任务队列]
  Q --> A[Agent 状态机]
  A -->|可选 DeepSeek| M[策划、平衡、编程与修复]
  A --> D
  A --> C[关卡编译与复核]
  C -->|临时卷| T[无网络 Chromium 试玩]
  T -->|诊断| A
  C -->|通过后| V[(对象卷)]
  W -->|原始素材| V
  V -->|只读挂载| O[4274 对象服务]
  B -->|清单| O
  B --> F[独立来源的沙箱 iframe]
  F -->|HTML JS 素材| O
```

- 前端使用浏览器模块、CSS 和 Canvas 2D。四个页面直接使用标准 DOM，游戏包不依赖宿主框架或构建工具。响应式布局支持键盘、鼠标与触屏。前端和 API 共用一个 HTTP 服务，日志分别标为 web 和 api。
- 后端采用 Python 3.12 与 FastAPI，Uvicorn 提供 HTTP 服务。API 和后台线程各自使用短生命周期的 SQLite 连接，WAL 允许并发读取。任务先入库，再由单一消费者线程用短事务认领。HTTPX 模型请求在事务外执行，Pydantic 验证关卡规则。每个数据库只启动一个 web 实例，扩容前需要引入分布式任务租约与幂等提交。
- 选择自研有限状态工作流。规格和程序各有一次修复机会，调度器能直接记录每个节点的输入引用、输出摘要和错误。引入 LangGraph 的收益主要在跨进程检查点、人工审批和并行分支，首版没有这些流程。模型服务通过 HTTP 调用，模型不可访问工具、文件系统或数据库。
- 对象存储采用题目允许的本地 HTTP 模拟。写入和回读收敛到 [backend/store.py](../backend/store.py) 的 put/get，对象键与域名分离。迁移 S3 或 OSS 时改用异步 SDK 并等待上传与回读，配置 PUBLIC_STORE、CORS、内容类型和独立运行域的 CSP。保留相同对象键和清单协议。当前未安装云 SDK。

## 表与不变量

完整建表语句见 [backend/db.py](../backend/db.py)。时间戳采用 Unix 毫秒。

| 表 | 核心约束 |
| --- | --- |
| users | UUID、唯一邮箱、展示名、带盐的密码摘要。种子作者无登录凭证 |
| sessions | 主键是随机会话令牌的 SHA-256，关联 owner 和到期时间 |
| assets | UUID 关联所有者、对象键和字节数。任务仅能引用自己上传的素材 |
| tasks | 关联作者和可选素材。持久化 prompt、mode、state、step、error、created |
| logs | 每行对应 task、agent、detail、at，按写入顺序回放 |
| games | 成功任务 ID 同时是游戏 ID。published 为空表示草稿，非空为发布时间。保存作者、标题、简介、标签、封面索引与加载次数 |
| versions | 联合主键 game 与 version。保存 manifest 对象键和通过校验的规格。同一任务使用最高构建版本，修改创意单独创建任务 |
| revisions | task 指向 parent 和 root，turn 为对话轮次。分支独立，不覆盖已发布作品 |
| checks | 记录每次逻辑检查与浏览器验收结果 |
| usage | 按 task、role、model 保存返回的输入量、输出量与美元估算，可为空 |

## 接口

同源请求，写操作使用 X-Orbit 头且值为 1。除素材外使用 JSON。返回错误的 error 字段用于用户提示。

| 方法和路径 | 输入与结果 |
| --- | --- |
| POST /api/register、/api/login | email、password，成功建立 HttpOnly 会话 |
| GET /api/me、POST /api/logout | 返回当前身份、规划模式、存储源，或撤销会话 |
| POST /api/assets | 二进制请求体，返回 asset ID |
| POST /api/tasks | prompt、可选 parent 与 asset。父任务要求本人拥有且已成功，省略 asset 沿用，显式 null 移除，返回任务 id |
| GET /api/tasks、/api/tasks/:id | 本人最近 30 个任务，或单任务及 logs、manifest、published、conversation、checks、usage |
| POST /api/games/:id/publish | 仅作者可将成功产物从草稿变为公开。重复请求返回 409 |
| GET /api/games、/api/games/:id | 公开列表，或单作品信息。详情只向作者额外开放其草稿 |
| POST /api/games/:id/play | 收到 ready 后记录已发布作品的加载次数，非去重人数 |

## 首页互动与排序

SQLite 在启动时增量创建三张表。旧作品无需重新生成，旧版仅有的全站 plays 计数不会被推断为某个用户的浏览历史。

| 表 | 数据与可见性 |
| --- | --- |
| game_reactions | game、owner、kind 联合主键。公开点赞总数，登录用户只获得自己的点赞和收藏状态 |
| game_comments | 自增 id、game、owner、body、created。公开显示作者昵称、时间、文本，只有作者能删除 |
| game_history | owner、game 联合主键，保存登录用户加载成功的次数。仅用于服务端排序 |

以下路径相对于 /api/games/{gid}，仅对已发布作品开放。写请求必须登录并通过同源与 X-Orbit 检查。

| 方法与路径 | 说明 |
| --- | --- |
| POST /reaction | kind 为 like 或 save，enabled 为布尔值。相同请求重复提交不重复计数 |
| GET /comments | 可选 before 为上一页返回的 next。每页最多 20 条，按 id 倒序 |
| POST /comments | text 去除两端空白后为 1 至 500 字，在页面中按纯文本显示 |
| POST /comments/{cid}/delete | 同时验证游戏、评论及当前用户 |
| POST /play | 更新全站 plays，已登录时也更新个人访问计数 |

GET /api/games 仍按发布时间返回完整列表，附带 likes、comments、liked、saved、rank、reason。rank 从 0 开始，前 3 名用于顶部轮播。每款历史作品按收藏 5、点赞 3、是否评论 2、成功加载次数最多 3 分加权。相同玩法乘 4、主题乘 3、作者乘 2、相近玩法类别乘 1。计算候选作品时扣除自身贡献，优先展示有相关性的作品，同组优先未互动作品，再按相似度、社区热度和发布时间排序。热度由全站游玩数、点赞数和评论数计算。取消互动或删除最后一条评论后，相关权重随下一次请求更新。推荐不调用模型。

此实现适合小型目录。大规模上线前可引入分页、互动汇总缓存、时间衰减和评论举报审核。

## 从创意到游戏

1. API 先写 pending，再排队。Asset 读取素材，文本取前 1000 个字符加入创意，图片作为角色并可传给模型，视频仅作为背景。日志与状态独立持久化。前端每 350 ms 查询一次，刷新后可恢复最近任务。
2. Memory 按父链恢复历史，界面最多 30 轮，模型取最近 6 轮和上一版完整规格。Planner 制定规格，Balance 独立复核。两者共享服务，分别使用角色提示和上下文。local 与 seed 模式只解析规则。提示词见 [planner.py](../backend/planner.py) 与 [program.py](../backend/program.py)。
3. Reviewer 约束玩法、时间、数量、速度和目标密度，失败时 Repair 带着反馈再试一次。Designer 编排关卡。Coder 生成不超过 16 条事件规则，触发器、条件、动作均使用枚举。Builder 将有界整数和枚举编译为事件处理函数。标题和提示只作为数据，不插入代码。对明确的每 N 秒护盾指令再做时钟检查。
4. Tester 在断网容器中运行 Chromium，通过 Playwright 路由装载同一组候选文件。检查资源、首帧、开始、键盘输入、时钟、状态、脚本错误和后续绘制。诊断返回 Fixer 后最多复测一次。每次浏览器等待上限 35 秒，模型连接超时 15 秒，读取超时 120 秒。上传回读、生成 SHA-256 清单后写入 games 和 versions，预览 ready 后可发布。内置样例使用可信规则和文件校验，启动时跳过浏览器，另由浏览器套件覆盖。
5. 服务重启后重排未完成任务，重跑可能产生模型费用。SQLite 只支持单个消费者。临时文件在正常退出时清理，进程意外终止的残留需要定期回收。管理员可用 `docker compose exec web python -m backend.recheck 任务ID` 对已有事件程序离线重编译，复测通过后追加构建版本，作品链接不变。此命令会更新已发布作品对外提供的包。
6. Compose 的 QA 容器使用非 root、只读文件系统、无网络、无附加能力和资源上限，只共享临时 jobs 卷，不挂载密钥、SQLite 或对象桶。开发者直接在本机用 Python 启动时只有浏览器级隔离。自动测试是短时检查，不能证明所有输入路径都能通关。

## 运行协议与隔离

游戏清单位于 `games/{uuid}/manifest.json`。protocol=1，entry 固定为 index.html，files 包含 game.js、logic.js、level.js、HTML 和可选 actor 文件，controls 和 goal 是中文玩法提示。Play 读取数据库中的 manifest 键，校验协议和入口，在对应源创建 sandbox 仅允许脚本的 iframe。子页面发送 ready 或 fail，父页面验证消息来源窗口与不透明源。8 秒清单超时或 12 秒初始化超时后提供重试。

模型只能给出 JSON 规格与事件程序，编译器序列化关卡数据并从白名单生成 logic.js，不执行模型返回的 JS。CSP 限制游戏的脚本、图片与视频来源，禁止表单和任意外连。平台表单检查来源，密码使用 scrypt，数据库使用参数绑定。每用户限制三个未完成任务。上传检查大小和文件特征，原始 uploads 路径不对浏览器开放。

**边界**　作品包通过随机 UUID 地址读取，知道草稿产物链接的人也可读取文件。私密素材需先实现私有桶和短期签名 URL。当前不提供媒体病毒扫描、完整内容审核、分布式限流和玩家浏览器的硬 CPU 配额。沙箱不能代替进程隔离。上线需设置 HTTPS、Secure Cookie、独立域、模型配额、文件解码和分辨率限制。日志避免输出密码和 Key，创意原文存在数据库，正式环境需保留期限和删除机制。

## Google 与 GitHub 登录扩展设计

本版执行邮箱登录。第三方接入属于设计交付，未向供应商申请凭据。计划增加下列表。

```sql
CREATE TABLE oauth_accounts (
  provider TEXT NOT NULL,
  subject TEXT NOT NULL,
  owner TEXT NOT NULL REFERENCES users(id),
  verified_email TEXT,
  created INTEGER NOT NULL,
  PRIMARY KEY (provider, subject),
  UNIQUE (owner, provider)
);
CREATE TABLE oauth_flows (
  state_hash TEXT PRIMARY KEY, provider TEXT NOT NULL,
  session_hash TEXT NOT NULL, verifier TEXT NOT NULL, nonce TEXT,
  intent TEXT NOT NULL, expires INTEGER NOT NULL
);
```

1. GET /api/oauth/{provider}/start 区分 login 和 link。后者要求已登录并重新验证。生成一次性 state、PKCE S256 与浏览器临时会话，Google 另建 nonce，服务端保存 5 分钟。预登记精确回调 URL。申请 Google openid/email/profile 或 GitHub read:user/user:email 最小权限。
2. GET /api/oauth/{provider}/callback 校验回调提供方、会话、过期与 state，事务消费一次，服务端用授权码和 verifier 换令牌。Google 验证签名、issuer、audience、exp、nonce 及 email_verified，用 sub 定位。GitHub 查询用户稳定数字 ID 和已验证邮箱。拒绝授权、缺少必要信息或校验失败均返回登录页并提示，不创建半成品账号。
3. 已绑定时旋转站内会话。首次授权可创建独立用户并绑定，若邮箱与已有账号重合，需先登录原账号并明确同意绑定，禁止仅凭相同邮箱自动合并。关联冲突回滚。无持续 API 需求时不保存访问令牌。解绑前再次认证并确保还有可登录方式。测试覆盖回调重放、链接冲突、拒绝授权与撤销登录。
