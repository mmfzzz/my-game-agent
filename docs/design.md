# PixelPort 系统设计

## 拓扑与取舍

```mermaid
flowchart LR
  B[浏览器] -->|4173| W[FastAPI 静态页面和 API]
  W --> D[(SQLite WAL)]
  W --> Q[异步任务队列]
  Q --> A[Agent 状态机]
  A -->|可选 Responses| M[策划和关卡平衡模型]
  A --> D
  A --> C[关卡编译与复核]
  C --> V[(对象卷)]
  W -->|原始素材| V
  V -->|只读挂载| O[4174 对象服务]
  B -->|清单| O
  B --> F[独立来源的沙箱 iframe]
  F -->|HTML JS 素材| O
```

- 前端使用浏览器模块、CSS 和 Canvas 2D。四个页面直接使用标准 DOM，游戏包不依赖宿主框架或构建工具。响应式布局支持键盘、鼠标与触屏。前端和 API 共用一个 HTTP 服务，日志分别标为 web 和 api。
- 后端采用 Python 3.12 与 FastAPI，Uvicorn 提供 HTTP 服务。API 和后台线程各自使用短生命周期的 SQLite 连接，WAL 允许并发读取。任务先入库，再由单一消费者线程用短事务认领。HTTPX 模型请求在事务外执行，Pydantic 验证关卡规则。每个数据库只启动一个 web 实例，扩容前需要引入分布式任务租约与幂等提交。
- 选择自研有限状态工作流。当前只有一次有界回路，调度器能直接记录每个节点的输入引用、输出摘要和错误。引入 LangGraph 的收益主要在跨进程检查点、人工审批和并行分支，首版没有这些流程。模型服务通过 HTTP 调用，模型不可访问工具、文件系统或数据库。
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
| versions | 联合主键 game 与 version。保存 manifest 对象键和通过校验的规格。首版只读取 v1，重新生成另建作品 |

## 接口

同源请求，写操作使用 X-Orbit 头且值为 1。除素材外使用 JSON。返回错误的 error 字段用于用户提示。

| 方法和路径 | 输入与结果 |
| --- | --- |
| POST /api/register、/api/login | email、password，成功建立 HttpOnly 会话 |
| GET /api/me、POST /api/logout | 返回当前身份、规划模式、存储源，或撤销会话 |
| POST /api/assets | 二进制请求体，返回 asset ID |
| POST /api/tasks | prompt 和可选 asset，返回任务 id |
| GET /api/tasks、/api/tasks/:id | 本人最近 30 个任务，或单任务及 logs、manifest、published |
| POST /api/games/:id/publish | 仅作者可将成功产物从草稿变为公开。重复请求返回 409 |
| GET /api/games、/api/games/:id | 公开列表，或单作品信息。详情只向作者额外开放其草稿 |
| POST /api/games/:id/play | 收到 ready 后记录已发布作品的加载次数，非去重人数 |

## 从创意到游戏

1. API 先写 pending，再排队。Asset 读取素材，文本取前 1000 个字符加入创意，图片作为角色并可传给模型，视频仅作为背景。日志与状态独立持久化。前端每 350 ms 查询一次，刷新后可恢复最近任务。
2. Planner 在 model 模式发出结构化任务，Balance 作为第二个角色复核目标和速度。两者共享模型和运行时协议。local 与 seed 模式用规则解析创意，跳过模型调用。实际提示词见 [backend/planner.py](../backend/planner.py) 的 CONTRACT 和 model。
3. Reviewer 校验玩法、时间、数量、速度、生命、颜色、轨迹和目标上限。首次错误反馈给 Repair，本地模式限制参数，模型模式携带原因重新请求。HTTPX 各阶段超时配置为 45 秒，每任务至多三次调用。二次校验失败则落库 failed，可手动重开任务。
4. Designer 将规格编译为目标、操作提示及由任务种子决定的事件序列。Builder 组合受控脚本和关卡数据。Reviewer 回读文件与规格后再写 manifest，最后事务写入游戏、版本并置 succeeded。上传失败不会显示在首页。界面中只有收到预览 ready 后才能点发布。首次启动的六个样例自动走 submit 和 publish。
5. 服务重启后重排 pending 与 running。重跑可能再次产生模型费用，尚无跨实例锁。失败产物可能遗留在磁盘，需要按引用关系定期回收。发布更新失败仍保留草稿，可刷新后重试。

## 运行协议与隔离

游戏清单位于 `games/{uuid}/manifest.json`。protocol=1，entry 固定为 index.html，files 包含 game.js、level.js、HTML 和可选 actor 文件，controls 和 goal 是中文玩法提示。Play 读取数据库中的 manifest 键，校验协议和入口，在对应源创建 sandbox 仅允许脚本的 iframe。子页面发送 ready 或 fail，父页面验证消息来源窗口与不透明源。8 秒清单超时或 12 秒初始化超时后提供重试。

模型只能给出 JSON 规格，编译器抽取白名单字段后序列化到 level.js，不执行模型返回的 JS。CSP 限制游戏的脚本、图片与视频来源，禁止表单和任意外连。平台表单检查来源，密码使用 scrypt，数据库使用参数绑定。每用户限制三个未完成任务。上传检查大小和文件特征，原始 uploads 路径不对浏览器开放。

**边界**　作品包通过随机 UUID 地址读取，知道草稿产物链接的人也可读取文件。私密素材需先实现私有桶和短期签名 URL。当前不提供媒体病毒扫描、完整内容审核、分布式限流和硬 CPU 配额。沙箱不能代替进程隔离。上线需设置 HTTPS、Secure Cookie、独立域、模型配额、文件解码和分辨率限制。日志避免输出密码和 Key，创意原文存在数据库，正式环境需保留期限和删除机制。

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
