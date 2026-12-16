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
- 选择自研有限状态工作流。规格可修正一次，构建阶段最多修复两轮，调度器能直接记录每个节点的输入引用、输出摘要和错误。任务内的并行分支由 Python 线程池执行，暂未实现跨进程检查点与人工审批。模型服务通过 HTTP 调用，模型不可访问工具、文件系统或数据库。
- 对象存储采用题目允许的本地 HTTP 模拟。写入和回读收敛到 [backend/store.py](../backend/store.py) 的 put/get，对象键与域名分离。迁移 S3 或 OSS 时改用异步 SDK 并等待上传与回读，配置 PUBLIC_STORE、CORS、内容类型和独立运行域的 CSP。保留相同对象键和清单协议。当前未安装云 SDK。

## 表与不变量

完整建表语句见 [backend/db.py](../backend/db.py)。时间戳采用 Unix 毫秒。

| 表 | 核心约束 |
| --- | --- |
| users | UUID、唯一邮箱、展示名、带盐的密码摘要。种子作者无登录凭证 |
| sessions | 主键是随机会话令牌的 SHA-256，关联 owner 和到期时间 |
| visual_assets | 所有者从 assets 关联，保存图片参数、色板或视频采样信息 |
| artwork | 按任务保存角色、背景、参考素材选择和美术验收报告 |
| assets | UUID 关联所有者、对象键和字节数。任务仅能引用自己上传或生成的素材 |
| tasks | 关联作者和可选素材。持久化 prompt、mode、state、step、error、created |
| logs | 每行对应 task、agent、detail、at，按写入顺序回放 |
| games | 成功任务 ID 同时是游戏 ID。published 为空表示草稿，非空为发布时间。保存作者、标题、简介、标签、封面索引与加载次数 |
| versions | 联合主键 game 与 version。保存 manifest 对象键和通过校验的规格。同一任务使用最高构建版本，修改创意单独创建任务 |
| revisions | task 指向 parent 和 root，turn 为创建顺序编号，parent 指向实际来源。分支独立，不覆盖已发布作品 |
| evaluations | 按任务保存需求、规格调整、各轮检查结果及试玩证据，旧任务可为空 |
| model_budget | 发起请求前原子占用额度，单任务上限 6 次，含并行和失败请求 |
| studio_ops | 关联参数编辑、版本恢复和 Remix 的源任务、构建号、操作及参数变更 |
| remix_permissions | 按游戏控制其他账号的再创作权限 |
| project_settings | 按根任务记录归档状态 |
| studio_notes | 账号隔离的创意草稿，保存文字、素材引用、父版本及修订号 |
| checks | 记录每次逻辑检查与浏览器验收结果 |
| usage | 按 task、role、model 保存返回的输入量、输出量与美元估算，可为空 |

## 接口

同源请求，写操作使用 X-Orbit 头且值为 1。除素材外使用 JSON。返回错误的 error 字段用于用户提示。

| 方法和路径 | 输入与结果 |
| --- | --- |
| POST /api/register、/api/login | email、password，成功建立 HttpOnly 会话 |
| GET /api/me、POST /api/logout | 返回当前身份、规划模式、存储源，或撤销会话 |
| POST /api/assets | 二进制请求体，返回 asset ID 和解析结果 |
| GET /api/assets | 本人的视觉素材，before 游标翻页，每页最多 24 项 |
| GET /api/assets/:id/preview | 仅本人可读取的 PNG 预览 |
| POST /api/tasks | prompt、可选 parent、asset 与 [art](v23.md)。父任务要求本人拥有且已成功，省略 asset 沿用，显式 null 移除，返回任务 id |
| GET /api/tasks、/api/tasks/:id | 本人最近 30 个未归档任务，或单任务及 logs、manifest、published、conversation、checks、usage、workflow、evaluation、art |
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

## V2.5 公开社区

[社区接口与数据边界](v25.md) 说明创作者资料、关注关系、作品详情和三种全站榜单。SQLite 的 profiles 表保存简介和头像，用户昵称由 users 统一提供。follows 表按关注者和作者联合去重。公开页面使用已发布作品的指定字段，详情页另外查询当前登录用户本人的互动状态。首页推荐与社区榜单各自排序，榜单不使用个人收藏或浏览记录。

## V2.4 创作工作台

[工作台版本、授权与接口说明](v24.md) 介绍基于 revisions 的作品分组、不可覆盖的创作版本、参数编辑、独立创意草稿与 Remix。所有新表均由启动时的 SQLite 初始化自动创建。

## V2.2 需求验收和自动试玩

1. [RequirementAgent](../backend/quality.py) 在 Planner 之前独立读取本次文字和新增 TXT，用确定性规则提取显式要求。支持书名号标题、玩法关键词、数字时限、生命、目标、阶段、波浪、升级和部分事件机制。每秒周期、反弹次数和效果时长分别匹配。模型和本地路径共用同一验收逻辑。程序不理解所有自然语言，无法验证画风、故事、趣味性或每项未识别的细节。
2. 使用显式要求纠正规划并复核引擎边界。原始要求在 explicit 和 effects 中，有效规格在 fields 中。标明「范围调整」时，检查针对调整后的目标。修改作品时未指定项沿用规划与版本上下文。Builder 比对关卡配置、阶段数、经营操作与事件条件，未通过则跳过该轮浏览器测试。
3. [试玩驱动](../backend/playtest.js) 只由 Playwright 加载。先观察真实时间的启动、首帧和操作，再用游戏自身的更新函数加速三局。策略通过按键或按钮行动，不直接赋分或修改生命。街机按每秒 60 步推进，经营按 10 步，经营策略从当前订单反推缺少的原料。三局检查重开、结算时点与胜负一致性。周期机制通过旁听事件与效果函数核对触发次数，条件未达到时明确标记未覆盖。QA 临时输入不会进入作品清单。
4. 静置局只作对照。主动策略都失败时阻止交付，可能误拒真人能过的关卡。两种策略在部分玩法会采用同一路径，不能视为独立样本。遇到过难的街机关卡先调节速度，明确的机制偏差按规则修正，逻辑或运行错误携带诊断重新编程。首次构建加两轮修复共最多三轮，重复的非难度错误或基础设施异常会提前结束。规格修复和所有生成角色共用模型请求额度。
5. 只有作者可以查询任务报告。失败任务不写入可发布版本。已有任务的重新构建也须通过验收，成功后再更新报告和版本。旧记录无报告时保留原兼容路径，预置六款样例仍跳过生成时的浏览器测试。更新时请同时重建 web 和 qa 容器。

## V2.1 主控规划与代码生成

Planner 调用同时产生玩法规格和 mission（玩家目标、编程要求、阶段数和是否复用）。Balance 单独接收规格进行难度复核。兼容没有 mission 的旧响应，采用单阶段或继承原阶段。模型只能选择受限字段，不能指定要执行的命令、文件或任意函数。主控根据这些决策在后端选择可用任务并构造依赖关系。

```mermaid
flowchart LR
  M[Planner + Balance] --> D[Director]
  D --> L[关卡设计]
  D --> P[按需编排阶段]
  D --> C[事件编程 / 经营编程 / 复用]
  L --> B[汇合并构建]
  P --> B
  C --> B
  B --> T[浏览器检查]
  T -->|失败时至多两轮| F[修复逻辑]
  F --> B
  T -->|成功| S[保存产物]
```

- [任务调度](../backend/orchestration.py) 只注册已知依赖，最多 3 个线程。上游失败后跳过未开始节点，等待已执行的任务结束。整个服务仍由单个消费者领取生成任务。运行状态、依赖、目标与时间戳存入 workflows，作者通过 GET /api/tasks/{id} 的 workflow 字段查看。旧任务返回 null。
- [街机事件](../backend/program.py) 支持 after 和 minScore 守卫，只有时钟和得分达标才执行相应动作。生存游戏禁止使用分数条件。旧游戏包未被重写。
- [经营编译器](../backend/economy.py) 支持 1 至 4 种资源和 2 至 6 项操作。每种资源只能有一项生产操作，成本只能引用先前可生产的资源。校验订单消耗、金币和升级边界。逻辑代码只使用经过校验的数字和固定分支，模型文本只作为展示数据。库存不足时整笔操作失败。交付匹配的订单获得金币和订单进度，升级最多 3 次。可生产不等于一定能在时限内通关。
- 多轮编辑按玩法兼容性及主控决策复用程序，玩法转换时丢弃不适用的程序和节奏数据。Pacing 独立规划等时阶段。只有引擎产物通过原有测试门槛才写入对象存储和版本记录。重编译工具也支持读取经营规则和阶段配置。
- V2.1 的经营游戏检查首个生产动作、库存变化和时钟。标准测试使用模拟模型响应、真实浏览器和线程同步屏障验证并行调度。V2.2 在此基础上增加了完整对局检查。

## 从创意到游戏

1. API 先写 pending，再排队。Asset 读取素材，文本取前 1000 个字符加入创意，图片与视频通过[美术流程](v23.md)解析，用作角色、背景或视觉参考。日志与状态独立持久化。前端每 350 ms 查询一次，刷新后可恢复最近任务。
2. Memory 按父链恢复历史，界面最多 30 轮，模型取最近 6 轮和上一版完整规格。Planner 制定规格，Balance 独立复核。两者共享服务，分别使用角色提示和上下文。local 与 seed 模式只解析规则。提示词见 [planner.py](../backend/planner.py) 与 [program.py](../backend/program.py)。
3. Reviewer 约束玩法、时间、数量、速度和目标密度，失败时 Repair 带着反馈再试一次。Designer 编排关卡。Coder 生成不超过 16 条事件规则，触发器、条件、动作均使用枚举。Builder 将有界整数和枚举编译为事件处理函数。标题和提示只作为数据，不插入代码。对明确的每 N 秒护盾指令再做时钟检查。
4. Tester 在断网容器中运行 Chromium，通过 Playwright 路由装载同一组候选文件。检查资源、首帧、开始、键盘输入、时钟、状态、脚本错误和后续绘制。诊断返回 Fixer 后最多修复并复测两次。每次浏览器等待上限 35 秒，模型连接超时 15 秒，读取超时 120 秒。上传回读、生成 SHA-256 清单后写入 games 和 versions，预览 ready 后可发布。内置样例使用可信规则和文件校验，启动时跳过浏览器，另由浏览器套件覆盖。
5. 服务重启后重排未完成任务，重跑可能产生模型费用。SQLite 只支持单个消费者。临时文件在正常退出时清理，进程意外终止的残留需要定期回收。管理员可用 `docker compose exec web python -m backend.recheck 任务ID` 对已有事件程序离线重编译，复测通过后追加构建版本，作品链接不变。此命令会更新已发布作品对外提供的包。
6. Compose 的 QA 容器使用非 root、只读文件系统、无网络、无附加能力和资源上限，只共享临时 jobs 卷，不挂载密钥、SQLite 或对象桶。开发者直接在本机用 Python 启动时只有浏览器级隔离。自动测试是短时检查，不能证明所有输入路径都能通关。

## 运行协议与隔离

游戏清单位于 `games/{uuid}/manifest.json`。protocol=1，entry 固定为 index.html，files 包含 game.js、logic.js、level.js、HTML 和可选 actor 文件，controls 和 goal 是中文玩法提示。Play 读取数据库中的 manifest 键，校验协议和入口，在对应源创建 sandbox 仅允许脚本的 iframe。子页面发送 ready 或 fail，父页面验证消息来源窗口与不透明源。8 秒清单超时或 12 秒初始化超时后提供重试。

模型只能给出 JSON 规格与事件程序，编译器序列化关卡数据并从白名单生成 logic.js，不执行模型返回的 JS。CSP 限制游戏的脚本、图片与视频来源，禁止表单和任意外连。平台表单检查来源，密码使用 scrypt，数据库使用参数绑定。每用户限制三个未完成任务。上传检查大小、文件特征和媒体解码，原始 uploads 路径不对浏览器开放。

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
