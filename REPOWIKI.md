# pyxianyu

> 闲鱼 Web 端 HTTP / WebSocket 能力库：以纯 Python 复刻 mtop 签名与 IM 协议，向上提供可安装、可测试、可发布的 SDK。

## 目的与范围

pyxianyu 面向希望在闲鱼上构建自动化能力的开发者。闲鱼官方没有开放 IM 消息接口，也没有公开商品、交易相关 API 的稳定文档。项目通过逆向 Web 端，把登录态校验、mtop 请求签名、商品管理、交易下单、私信收发、消息撤回等能力封装为 Python 包，使上层应用只需要面对方法调用与结构化返回，而不必重复处理 Cookie、签名、分页与协议细节。

它的核心价值有两点。第一是**协议层的可复用性**：mtop 签名、`_m_h5_tk` 选择、请求参数模板、错误码归一化都被收敛进少量类里，新增接口只需要按既有模式补一个方法。第二是**面向工程化的完成度**：与同类的单文件脚本不同，pyxianyu 提供 `pyproject.toml` 打包、CPython 3.9–3.13 与 PyPy 的 CI、Trusted Publishing 发布流程、单元测试与冒烟 harness，并维护了 14 份 mtop 接口抓包文档和一套 OpenSpec 规格资产。

目标用户是构建 AI 客服、自动回复、自动上下架、订单自动化、MCP Server 等上层系统的开发者。项目本身不包含 AI 推理、Web 管理界面或账号池，也不提供扫码登录；登录态需要由调用方以 Cookie 字符串的形式注入。README 明确了使用边界与平台风险，代码层面则对“会产生真实未付款订单”的接口做了显著的风险标注与测试开关。

从规模看，这是一个**中等偏小的库**：约 120 个文件，其中核心 Python 源码约 2,350 行，文档与规格文件占了大半。真正复杂的不是代码量，而是协议理解与错误分支的建模。

## 技术栈

| 类别 | 技术 | 用途 |
|------|------|------|
| 语言 | Python 3.9+ | 核心实现，纯 Python，无编译扩展 |
| HTTP 客户端 | requests | mtop 网关、媒体上传 |
| WebSocket 客户端 | websockets ≥12 | 闲鱼 IM 长连接，兼容新旧 header 参数 |
| 序列化 | msgpack | 解码 IM 推送中的二进制消息体 |
| 兼容层 | typing_extensions | `TypedDict` 在旧版本 Python 上的支持 |
| 日志 | loguru | 运行日志与错误输出 |
| 构建后端 | hatchling | sdist / wheel 构建 |
| 包管理 | pip / uv | 发布与安装 |
| 测试 | unittest + 自建 smoke harness | 单测、端到端冒烟 |
| CI | GitHub Actions | 多版本矩阵、PyPy 验证 |
| 发布 | Trusted Publishing | tag 触发的 PyPI 发布 |
| 规格流程 | OpenSpec | 变更提案、设计、任务与规格归档 |

## 仓库结构

```mermaid
graph TD
    Root["pyxianyu-main/"]
    Root --> Src["src/pyxianyu/"]
    Root --> Tests["tests/"]
    Root --> Scripts["scripts/"]
    Root --> Docs["docs/"]
    Root --> OpenSpec["openspec/"]
    Root --> Trae[".trae/"]
    Root --> GitHub[".github/workflows/"]
    Root --> Packaging["pyproject.toml / requirements.txt"]
    Root --> Docker["Dockerfile"]

    Src --> Apis["apis/ - 六类 HTTP 接口"]
    Src --> Core["core/ - 客户端与异常"]
    Src --> Message["message/ - 消息 DTO 与回执"]
    Src --> Utils["utils/ - 签名与解码"]
    Src --> Entry["xianyu_apis.py / xianyu_live.py"]

    Scripts --> Smoke["smoke_1_0.py"]
    Docs --> Protocol["协议文档与接口记录"]
    OpenSpec --> Specs["specs/ 与 changes/archive/"]
    GitHub --> CI["ci.yml / release.yml"]
```

| 路径 | 性质 | 说明 |
|------|------|------|
| `src/pyxianyu/core/` | 传输核心 | HTTP 会话、mtop 参数与签名、异常体系 |
| `src/pyxianyu/apis/` | 能力模块 | 认证、商品、搜索、用户、媒体、交易 |
| `src/pyxianyu/xianyu_apis.py` | 门面 | 聚合所有 HTTP 能力，保持扁平调用面 |
| `src/pyxianyu/xianyu_live.py` | IM 层 | WebSocket 建连、收发、撤回、历史消息 |
| `src/pyxianyu/message/` | 模型层 | 消息 TypedDict、回执、撤回结果、lwp 异常 |
| `src/pyxianyu/utils/` | 工具层 | Cookie 转换、ID 生成、签名、msgpack 解码 |
| `tests/` | 单测 | 导入冒烟与发布就绪性测试 |
| `scripts/` | 验证工具 | 六用例端到端 smoke harness 与环境模板 |
| `docs/` | 知识资产 | mtop / WS 协议说明、逐接口抓包记录、排障手册 |
| `openspec/` | 过程资产 | 12 份能力规格与 8 个已归档变更 |
| `.trae/` | 过程工具 | OpenSpec 命令与 Skill 说明 |
| `.github/workflows/` | CI/CD | 多运行时验证与 PyPI 发布 |

## 核心系统总览

```mermaid
graph LR
    Upstream["上层应用<br/>AI 客服 / MCP / 自动化任务"] --> Facade["XianyuApis 门面"]
    Upstream --> Live["XianyuLive"]
    Facade --> Auth["AuthApi"]
    Facade --> Item["ItemApi"]
    Facade --> Search["SearchApi"]
    Facade --> User["UserApi"]
    Facade --> Media["MediaApi"]
    Facade --> Trade["TradeApi"]
    Auth --> Client["XianyuClient"]
    Item --> Client
    Search --> Client
    User --> Client
    Media --> Client
    Trade --> Client
    Client --> Mtop["h5api.m.goofish.com"]
    Client --> Upload["stream-upload.goofish.com"]
    Client --> Utils["xianyu_utils<br/>Cookie / 签名 / 解码"]
    Live --> Client2["内部 XianyuApis 实例"]
    Live --> Wss["wss-goofish.dingtalk.com"]
    Live --> Message["message/types"]
    Live --> Utils
```

系统可以理解为四层：`XianyuClient` 负责“怎么发”，`apis/*` 负责“发什么”，`XianyuApis` 负责“对外叫什么”，`XianyuLive` 负责“另一条实时通道”。异常体系横跨这四层，把网络错误、响应格式错误、业务错误与验货宝专属信号区分开。

## 设计理念与关键决策

### 核心概念

这个项目最核心的设计判断是：**把协议知识压缩进“客户端 + API 模块 + 门面”的三段式结构，并把业务语义从原始响应中提取为稳定的返回形状**。

很多逆向库的做法是每个接口一个函数、每个函数自己拼参数、自己解析 `ret`、自己抛字符串异常。这样写起来快，但一旦 Cookie 选择、签名、错误处理需要统一修改，就要改几十处。pyxianyu 把所有 mtop 请求的共同部分抽到 `XianyuClient`：URL 常量集中在构造函数，请求头由 `build_json_headers()` 生成，公共 query 由 `build_mtop_params()` 生成，`_m_h5_tk` 的挑选与 MD5 签名由 `build_signed_form()` 完成，HTTP 与 JSON 错误由 `post_json()` 和 `parse_json_response()` 归一化，业务 `ret` 由 `ensure_api_success()` 判定。具体 API 模块因此只剩下“参数组装”与“结果裁剪”两件事。

第二个核心判断是：**对抗平台的不确定性，优先用“能力探测 + 降级”而不是硬编码假设**。`_ws_connect()` 在运行时检查 `websockets.connect` 的参数签名，自动选择 `additional_headers`、`extra_headers` 或 `headers`，并只在支持时传 `proxy=None`。验货宝渲染失败时，只要不是账号失效，就用默认版本与数量继续下单。消息 ID 的解析准备了四条路径并保留本地 uuid 兜底。这类设计承认协议会变，把兼容逻辑集中在边界处。

第三个判断是**把“危险操作”与“普通读取”在工程上分开**。交易接口会生成真实未付款订单，因此 README、方法 docstring、smoke harness 的开关都在反复强调风险；冒烟脚本默认不执行写操作，必须两层环境变量显式开启。这不是安全机制，但能显著降低误操作概率。

### 关键技术决策

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 签名实现 | Python 原生 MD5 | 执行站点 JS | 算法已稳定，纯 Python 更轻、无 Node 依赖 |
| 消息解码 | msgpack + JSON 兜底 | 复刻站点自定义解码器 | 减少跨语言边界，覆盖当前消息形态 |
| HTTP 封装 | 统一 Client + 六个 API 模块 | 单文件大类 | 集中横切逻辑，按领域拆分 |
| 对外门面 | 扁平转发方法 | 强制调用方理解子模块 | 降低使用门槛，便于后续替换实现 |
| 返回形状 | 裸 dict + 少量 dataclass | 全量 Result 模型 | 兼容 1.x，避免过早抽象 |
| 错误处理 | 分层异常 + 业务状态码 | 统一抛 RuntimeError | 调用方可区分网络、签名、业务、验货宝 |
| WebSocket 收发 | lwp + mid 关联 | 顺序假设 | 并发请求下必须按 mid 匹配 |
| 验证策略 | 单测 + 可选真实账号 smoke | 纯 mock 或纯真机 | 空环境可跑，真实账号可深测 |
| 发布方式 | tag + Trusted Publishing | 手动 twine | 版本校验自动化，减少凭证管理 |
| 规划方式 | OpenSpec 规格驱动 | 直接改代码 | 变更留痕，规格可验收 |

### 架构原则

- **横切逻辑只写一次**：URL、Header、签名、Cookie 选择、响应校验都只存在于 `core/client.py`，API 模块不得自行拼 `sign`。
- **业务错误转结构化返回**：交易链路不靠异常驱动正常分支，`place_order` 用 `status` 六态表达最终结果，异常只在渲染/创建内部用于识别特殊信号。
- **协议兼容逻辑集中在连接与解析边界**：`_ws_connect`、`_parse_message_id`、`_send_lwp_and_wait` 是兼容性的唯一入口，其他代码假设它们可用。
- **文档与代码同仓演进**：每个 mtop 接口在 `docs/` 有对应记录，新增流程写在 `how_to_add_api.md`，规格写在 `openspec/specs/`。
- **危险操作需要显式同意**：下单类 smoke 用例必须同时满足商品 ID 与 `XY_RUN_ORDER_TESTS=1`，WS 用例必须显式开启。

## 模块清单

| 模块 | 路径 | 职责 | 关键依赖 |
|------|------|------|----------|
| 传输核心 | `src/pyxianyu/core/client.py` | 会话、URL、mtop 参数、签名、请求与校验 | requests、utils |
| 异常体系 | `src/pyxianyu/core/exceptions.py` | 配置、请求、响应、业务、验货宝异常 | 无 |
| 认证接口 | `src/pyxianyu/apis/auth_api.py` | 获取与刷新 accessToken | client |
| 商品接口 | `src/pyxianyu/apis/item_api.py` | 详情、列表、擦亮、下架、编辑、发布、重上架 | client、exceptions、uuid |
| 搜索接口 | `src/pyxianyu/apis/search_api.py` | 关键词搜索与分页排序 | client、json |
| 用户接口 | `src/pyxianyu/apis/user_api.py` | 个人页导航数据 | client |
| 媒体接口 | `src/pyxianyu/apis/media_api.py` | 图片/视频上传，MIME 推断 | client、requests |
| 交易接口 | `src/pyxianyu/apis/trade_api.py` | 地址、渲染、下单、验货宝回退 | client、exceptions |
| 门面 | `src/pyxianyu/xianyu_apis.py` | 聚合 HTTP 能力并转发 | 全部 apis |
| IM 层 | `src/pyxianyu/xianyu_live.py` | 长连接、收发、撤回、历史消息 | websockets、门面、message、utils |
| 消息模型 | `src/pyxianyu/message/types.py` | 消息 DTO、回执、撤回结果、lwp 异常 | typing_extensions |
| 工具函数 | `src/pyxianyu/utils/xianyu_utils.py` | Cookie、ID、签名、msgpack 解码 | msgpack、hashlib |
| 冒烟脚本 | `scripts/smoke_1_0.py` | 六用例端到端验证 | 包自身、unittest.mock |
| 单测 | `tests/*.py` | 导入与关键分支测试 | unittest |
| 接口文档 | `docs/*.md` | 协议、抓包、排障、扩展指南 | 无 |
| 规格资产 | `openspec/**` | 能力规格与变更归档 | 无 |

## 模块依赖架构

```mermaid
graph LR
    Facade["xianyu_apis.py"] --> Auth["auth_api.py"]
    Facade --> Item["item_api.py"]
    Facade --> Search["search_api.py"]
    Facade --> User["user_api.py"]
    Facade --> Media["media_api.py"]
    Facade --> Trade["trade_api.py"]
    Facade --> Client["core/client.py"]

    Auth --> Client
    Item --> Client
    Search --> Client
    User --> Client
    Media --> Client
    Trade --> Client

    Client --> Exceptions["core/exceptions.py"]
    Client --> Utils["utils/xianyu_utils.py"]
    Item --> Exceptions
    Trade --> Exceptions
    Live["xianyu_live.py"] --> Facade
    Live --> Message["message/types.py"]
    Live --> Utils
    Message --> Ext["typing_extensions"]
    Utils --> MsgPack["msgpack"]
    Utils --> Crypto["hashlib / base64 / json"]
    Client --> Requests["requests"]
    Live --> WebSockets["websockets"]
```

依赖是严格单向的：`apis` 依赖 `core`，`core` 依赖 `utils`，门面依赖 `apis`，IM 层依赖门面与消息模型。没有任何模块反向依赖 IM 层，因此 HTTP 能力可以独立于 WebSocket 使用。

## 传输核心模块

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/core/client.py` - 请求构造、签名、响应校验、Cookie 选择
- `src/pyxianyu/core/exceptions.py` - 五类异常及上下文字段
- `src/pyxianyu/core/__init__.py` - 导出面
- `docs/protocol_mtop.md` - mtop 协议说明
- `src/pyxianyu/utils/xianyu_utils.py` - 签名函数来源
</details>

### 职责与边界

`XianyuClient` 是唯一的 HTTP 出口。它持有 `requests.Session`、设备 ID、所有接口 URL，并负责：构造浏览器风格 Header、构造 mtop 公共参数、从 Cookie 中挑选 `_m_h5_tk`、计算 `sign`、发送请求、把网络失败转为 `XianyuRequestError`、把非 JSON 响应转为 `XianyuResponseError`、把 `ret` 失败转为 `XianyuApiError`、清理冲突 Cookie。

它不负责：业务参数拼装（交给 API 模块）、业务状态归一化（如验货宝回退）、重试策略（只由调用方或 smoke harness 控制）、Cookie 持久化。

### 内部架构

```mermaid
graph TD
    Client["XianyuClient"]
    Client --> Init["__init__: URL 表 + Session"]
    Client --> Headers["build_json_headers"]
    Client --> Params["build_mtop_params"]
    Client --> CookiePick["get_cookie_value"]
    Client --> Signed["build_signed_form"]
    Client --> Post["post_json"]
    Client --> Parse["parse_json_response"]
    Client --> Ensure["ensure_api_success"]
    Client --> Clear["clear_conflicting_cookies"]
    Signed --> Sign["generate_sign"]
    CookiePick --> Session["requests.Session.cookies"]
    Post --> Session
    Post --> Exceptions["XianyuRequestError"]
    Parse --> Exceptions2["XianyuResponseError"]
    Ensure --> Exceptions3["XianyuApiError"]
```

### 关键接口

```python
class XianyuClient:
    def __init__(self, cookies, device_id)
    def build_json_headers(self, include_host=False) -> dict
    def build_mtop_params(self, api, spm_cnt, spm_pre, log_id, v="1.0") -> dict
    def get_cookie_value(self, cookie_name) -> str
    def build_signed_form(self, params, data_val) -> dict
    def post_json(self, url, params, data_val, headers=None, verify=None)
    def parse_json_response(self, response, *, api_name=None) -> dict
    def ensure_api_success(self, payload, *, api_name=None) -> dict
    def clear_conflicting_cookies(self, response) -> None
```

`get_cookie_value()` 的实现值得单独说明：同一个 Cookie 名可能在多个 domain/path 下存在，它先按 domain 是否包含 `goofish.com` 打分，再按 path 长度和 domain 长度排序，取最高分项。这解决了从浏览器复制 Cookie 后，旧值覆盖新值导致签名失败的常见问题。

### 数据流

```mermaid
flowchart LR
    Api["API 模块"] --> Params["build_mtop_params"]
    Api --> Data["构造 data JSON 字符串"]
    Api --> Post["post_json"]
    Post --> Sign["build_signed_form"]
    Sign --> Cookie["get_cookie_value 读取 _m_h5_tk"]
    Cookie --> Md5["generate_sign"]
    Md5 --> Sign
    Sign --> Request["Session.post"]
    Request --> Status["raise_for_status"]
    Status --> Parse["parse_json_response"]
    Parse --> Ensure["ensure_api_success"]
    Ensure --> Result["返回 dict"]
```

请求失败有三种出口：网络层异常进入 `XianyuRequestError`，响应体不是 JSON 进入 `XianyuResponseError`，业务 `ret[0]` 不是成功进入 `XianyuApiError`。这三种异常都携带 `api_name` 等定位信息，便于上层分类处理。

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| URL 管理 | 构造函数统一声明 | 每个 API 模块自带常量 | 便于审计与替换域名 |
| 签名 | `token & t & appKey & data` 的 MD5 | 浏览器 JS 执行 | 无 Node 依赖，性能更好 |
| Cookie 选择 | 按 domain/path 评分 | 直接取第一个同名项 | 规避浏览器导出 Cookie 的重复项 |
| 错误处理 | 异常带结构化字段 | 只抛字符串 | 调用方可按 `ret`、状态码分支 |
| Header | 固定浏览器模板 | 允许调用方任意覆盖 | 降低风控概率 |
| 媒体上传 | `verify=False` | 严格 TLS 校验 | 兼容上传网关证书，但牺牲验证 |

### 配置与扩展点

```python
client = XianyuClient(cookies, device_id)
params = client.build_mtop_params(
    api="mtop.example.api",
    spm_cnt="a21ybx.home.0.0",
    spm_pre="a21ybx.home.0.0",
    log_id="example_log",
    v="1.0",
)
data_val = '{"key":"value"}'
response = client.post_json("https://h5api.m.goofish.com/h5/mtop.example.api/1.0/", params, data_val)
result = client.parse_json_response(response)
return client.ensure_api_success(result)
```

新增 URL 应加到 `__init__`，新增 API 模块应只依赖 `client`，不要直接 `requests.post`，否则会绕过签名与错误归一化。

## API 能力模块

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/apis/auth_api.py` - Token 获取与刷新
- `src/pyxianyu/apis/item_api.py` - 商品全生命周期
- `src/pyxianyu/apis/search_api.py` - 搜索
- `src/pyxianyu/apis/user_api.py` - 用户页
- `src/pyxianyu/apis/media_api.py` - 媒体上传
- `src/pyxianyu/apis/trade_api.py` - 下单与验货宝
- `src/pyxianyu/apis/__init__.py` - 导出面
</details>

### 职责与边界

API 模块是“接口知识的容器”。每个模块知道自己的 `api` 名、版本号、`spm` 埋点、`data` 结构、返回中哪些字段需要提取。它们不持有会话，不计算签名，不处理重试，也不做跨模块编排——唯一的例外是 `TradeApi`，因为它需要把 render、create、address、yhb 串成完整链路。

### 内部架构

```mermaid
graph TD
    Auth["AuthApi"] --> GetToken["get_token"]
    Auth --> Refresh["refresh_token"]
    Item["ItemApi"] --> Detail["get_item_info"]
    Item --> List["get_user_items"]
    Item --> All["get_all_user_items"]
    Item --> Polish["polish_item"]
    Item --> Down["downshelf_item"]
    Item --> Pre["prepublish_check / preget"]
    Item --> Edit["get_item_edit_detail / edit_item"]
    Item --> Publish["publish_item"]
    Item --> Reshelf["build_reshelf_payload / reshelf_item"]
    Search["SearchApi"] --> SearchItems["search_items"]
    User["UserApi"] --> Nav["get_user_page_nav"]
    Media["MediaApi"] --> Upload["upload_media"]
    Trade["TradeApi"] --> Address["get_address_list"]
    Trade --> Render["order_render"]
    Trade --> Create["order_create"]
    Trade --> Place["place_order"]
    Trade --> Yhb["yhb_order_render / yhb_order_create / place_order_yhb"]
```

### 关键接口

```python
class AuthApi:
    def get_token(self, *, max_attempts=1) -> dict
    def refresh_token(self) -> dict

class ItemApi:
    def get_item_info(self, item_id) -> dict
    def get_user_items(self, user_id, page_number=1, page_size=20, **filters) -> dict
    def get_all_user_items(self, user_id, page_size=20) -> dict
    def polish_item(self, item_id) -> dict
    def downshelf_item(self, item_id) -> dict
    def edit_item(self, payload) -> dict
    def publish_item(self, payload) -> dict
    def reshelf_item(self, item_id, source_id=None) -> dict

class TradeApi:
    def get_address_list(self) -> dict
    def order_render(self, item_id) -> dict
    def order_create(self, item_buy_info) -> dict
    def place_order(self, item_id) -> dict
    def place_order_yhb(self, item_id, *, buyer_address_id=None) -> dict
```

### 数据流

```mermaid
flowchart LR
    Caller["XianyuApis 门面"] --> Api["具体 API 模块"]
    Api --> Params["构造 api 名与业务 data"]
    Params --> Client["XianyuClient.post_json"]
    Client --> Raw["原始响应 dict"]
    Raw --> Ensure["ensure_api_success"]
    Ensure --> Shape["裁剪为业务返回形状"]
    Shape --> Caller
```

不同模块的“裁剪”程度不同。搜索与详情直接返回原始成功响应；擦亮、地址、下单会裁剪成带 `success`、`error`、业务字段的字典；编辑与发布允许调用方传完整 payload，只补默认字段。

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 模块划分 | 按业务域拆六个文件 | 一个巨型 Api 类 | 可读性与可维护性 |
| 返回值 | 原始 dict 或裁剪 dict | 强类型模型 | 降低适配成本，保留上游字段 |
| 分页 | 提供单页与自动聚合两种 | 只提供单页 | 兼顾控制力与易用性 |
| 默认参数 | 尽量给出可运行默认值 | 全部必填 | 减少调用样板 |
| 写操作 | 不做二次确认 | 内置确认机制 | 库层不应阻塞调用方 |
| 下单编排 | 放在 TradeApi | 放在门面或调用方 | 编排依赖业务语义，属于交易域 |

### 配置与扩展点

商品、搜索、用户的 `spm` 埋点值目前硬编码在各方法内。若平台对埋点校验变严，建议把 `spm_cnt`、`spm_pre`、`log_id` 提升为模块级常量或可注入配置，避免散落在多个方法中。

## 门面模块

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/xianyu_apis.py` - 门面类与全部方法
- `src/pyxianyu/__init__.py` - 顶层导出与版本
- `src/pyxianyu/apis/__init__.py` - API 导出
- `tests/test_release_readiness.py` - 门面转发测试
</details>

### 职责与边界

`XianyuApis` 是兼容层。它构造 `XianyuClient`，实例化六个 API 模块，并把客户端上的 URL 常量复制到自身属性上，保证早期按属性访问 URL 的代码仍然可用。随后它为每个能力提供一个同名转发方法。

它不增加业务逻辑，也不改变返回形状。这种“薄门面”让调用方可以既用 `api.polish_item(...)`，也可以用 `api.item_api.polish_item(...)`，前者更简洁，后者更适合按领域组织代码。

### 内部架构

```mermaid
graph TD
    Facade["XianyuApis"]
    Facade --> Client["XianyuClient"]
    Facade --> Auth["auth_api"]
    Facade --> Item["item_api"]
    Facade --> Media["media_api"]
    Facade --> Search["search_api"]
    Facade --> Trade["trade_api"]
    Facade --> User["user_api"]
    Facade --> Session["session 别名"]
    Facade --> URLs["URL 属性兼容层"]
```

### 关键接口

```python
class XianyuApis:
    def __init__(self, cookies, device_id)
    def get_token(self)
    def refresh_token(self)
    def search_items(self, keyword, *, page_number=1, rows_per_page=20, sort_field="", sort_value="")
    def get_all_user_items(self, user_id, page_size=20)
    def polish_item(self, item_id)
    def place_order(self, item_id)
    def place_order_yhb(self, item_id, *, buyer_address_id=None)
```

### 数据流

```mermaid
sequenceDiagram
    participant App as 调用方
    participant Facade as XianyuApis
    participant Api as ItemApi
    participant Client as XianyuClient
    App->>Facade: polish_item(item_id)
    Facade->>Api: polish_item(item_id)
    Api->>Client: post_json
    Client-->>Api: 原始响应
    Api-->>Facade: 业务字典
    Facade-->>App: 原样返回
```

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 门面厚度 | 纯转发 | 聚合业务逻辑 | 保持层间职责清晰 |
| 子模块暴露 | 公开 `item_api` 等 | 完全隐藏 | 满足高级调用与测试替换 |
| URL 属性 | 复制到门面 | 只保留在 client | 兼容历史调用 |
| 初始化 | 构造全部 Api | 懒加载 | 结构简单，开销可忽略 |
| 返回类型 | 与子模块一致 | 门面再次包装 | 避免双份返回契约 |

### 配置与扩展点

新增能力时，需要同时修改三处：`core/client.py` 加 URL、`apis/*` 加实现、`xianyu_apis.py` 加转发方法。`tests/test_release_readiness.py` 通过 mock 子模块验证门面转发，可作为新增方法的测试模板。

## IM 层模块

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/xianyu_live.py` - 长连接、收发、撤回、历史
- `src/pyxianyu/message/types.py` - 消息、回执、撤回结果
- `docs/protocol_ws_im.md` - WebSocket 协议说明
- `docs/protocol_ws_im_recall.md` - 撤回协议与解析规则
- `src/pyxianyu/utils/xianyu_utils.py` - 解密与 ID 生成
</details>

### 职责与边界

`XianyuLive` 负责实时通道。它用 Cookie 字符串初始化，解析出 `unb` 作为本人 ID，派生设备 ID，内部构造一个 `XianyuApis` 用于 HTTP 换取 accessToken，随后通过 `websockets` 连接 `wss-goofish.dingtalk.com`。

它提供七类能力：注册握手、心跳、历史消息、创建会话、发送消息、发送回执、撤回。它不负责消息持久化、去重、重连、业务回复策略；`handle_message` 中的 echo 回复只是示例。

### 内部架构

```mermaid
graph TD
    Live["XianyuLive"]
    Live --> Conn["_ws_connect 兼容连接"]
    Live --> Init["init: /reg + ackDiff"]
    Live --> Heart["heart_beat"]
    Live --> Alive["user_alive 线程"]
    Live --> Main["main 主循环"]
    Live --> History["list_all_conversations"]
    Live --> Chat["create_chat"]
    Live --> Send["send_msg"]
    Live --> SendOnce["send_msg_once"]
    Live --> Recall["recall_message"]
    Live --> Wait["_send_lwp_and_wait / _wait_for_mid"]
    Live --> Ack["_ack_message"]
    Live --> Handle["handle_message"]
    Live --> Parse["_parse_message_id"]
```

### 关键接口

```python
class XianyuLive:
    def __init__(self, cookies_str)
    async def list_all_conversations(self, cid) -> list[dict]
    async def create_chat(self, ws, toid, item_id="891198795482")
    async def send_msg(self, ws, cid, toid, message) -> SentMessageReceipt
    async def send_msg_once(self, toid, item_id, send_message)
    async def recall_message(self, ws, message_id) -> RecallResult
    async def init(self, ws)
    async def heart_beat(self, ws)
    async def main(self)
    async def handle_message(self, message, websocket)
```

### 数据流

```mermaid
flowchart LR
    Cookies["Cookie 字符串"] --> Parse["trans_cookies"]
    Parse --> MyId["unb 本人 ID"]
    MyId --> Device["generate_device_id"]
    Device --> Api["XianyuApis"]
    Api --> Token["get_token"]
    Token --> Reg["/reg 注册"]
    Reg --> Loop["消息循环"]
    Loop --> Ack["ACK 回执"]
    Loop --> Handle["handle_message"]
    Handle --> Reply["send_msg"]
    Reply --> Receipt["SentMessageReceipt"]
    Receipt --> Recall["recall_message"]
```

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 连接 header | 运行时探测 websockets 版本 | 锁定单一参数名 | 兼容 12.x 到 15.x |
| 请求响应匹配 | 按 mid 匹配 | 按到达顺序 | 支持并发 lwp 请求 |
| 流控处理 | 3 次指数退避 | 立即失败 | 400600001 常见且可恢复 |
| 发送回执 | 结构化 dataclass | 原始 dict | 支持撤回与兼容访问 |
| 撤回错误 | 结果对象 | 抛异常 | 调用方只做分支判断 |
| 心跳 | 15 秒 | 依赖服务端保活 | 降低被动断开 |
| Token 保活 | 守护线程每 600 秒 | 纯异步定时器 | 与阻塞的 requests 解耦 |

### 配置与扩展点

```python
live = XianyuLive(cookies_str)
async with _ws_connect(live.base_url, headers) as ws:
    await live.init(ws)
    receipt = await live.send_msg(ws, cid, toid, make_text("你好"))
    if receipt:
        result = await live.recall_message(ws, receipt.messageId)
```

新增 lwp 路由时，应优先复用 `_send_lwp_and_wait()`：它已经处理了 `/s/vulcan` 触发、ACK、mid 匹配、超时与流控重试。不要在新方法里手写消息循环。

## 消息模型模块

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/message/types.py` - 全部模型与异常
- `src/pyxianyu/message/__init__.py` - 导出面
- `src/pyxianyu/xianyu_live.py` - 模型的生产与消费
- `docs/protocol_ws_im_recall.md` - 回执与撤回语义
</details>

### 职责与边界

这个模块定义业务层消息与结果对象。消息使用 `TypedDict`，在静态层面约束 `type`、`text`、`image_url`、`width`、`height` 等字段；运行时没有校验。回执与撤回结果使用 `dataclass`，因为它们需要方法和默认字段。

`SentMessageReceipt` 同时实现 `__bool__` 与 `__getitem__`。前者让旧代码的 `if receipt:` 仍然表示“messageId 非空”，后者让 `receipt["messageId"]` 这种字典式访问继续工作。这是一次典型的向后兼容设计。

### 内部架构

```mermaid
graph TD
    Types["message/types.py"]
    Types --> Msg["Message<br/>Text / Image / Audio"]
    Types --> Errors["LwpResponseError<br/>LwpTimeout"]
    Types --> Receipt["SentMessageReceipt"]
    Types --> Recall["RecallResult"]
    Receipt --> Fields["cid / messageId / uuid / parse_path / mid"]
    Recall --> States["success / timeout / not_mine / rate_limit / unknown_error"]
```

### 关键接口

```python
Message = Union[TextContent, ImageContent, AudioContent]

@dataclass
class SentMessageReceipt:
    cid: str
    messageId: str
    uuid: str
    status_code: Optional[int]
    raw: Any
    parse_path: str
    mid: str
    created_at_ms: int

@dataclass
class RecallResult:
    success: bool
    status: Literal["success", "timeout", "not_mine", "rate_limit", "unknown_error"]
    code: Any = None
    reason: Optional[str] = None
    raw: Any = None
```

### 数据流

```mermaid
flowchart LR
    Text["make_text"] --> DTO["Message DTO"]
    Image["make_image"] --> DTO
    DTO --> Send["send_msg"]
    Send --> Payload["base64 JSON 载荷"]
    Payload --> Lwp["lwp 发送"]
    Lwp --> Body["响应 body"]
    Body --> Parser["_parse_message_id"]
    Parser --> Receipt["SentMessageReceipt"]
    Receipt --> Recall["recall_message"]
    Recall --> Result["RecallResult"]
```

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 消息定义 | TypedDict | dataclass + 校验 | 可直接作为字典传给协议层 |
| 音频能力 | 定义模型但发送拒绝 | 静默忽略 | 明确失败，避免误判成功 |
| 回执兼容 | dataclass + 双协议方法 | 纯 dataclass | 不破坏旧调用方 |
| 撤回结果 | 五态字符串 | 布尔值 | 上层可精细化处理 |
| 异常模型 | lwp 专属异常 | 复用 HTTP 异常 | WS 与 HTTP 错误语义不同 |

### 配置与扩展点

新增消息类型时，需要同步修改四处：`types.py` 增加 TypedDict 与工厂、`message/__init__.py` 导出、`xianyu_live.send_msg` 增加编码分支、`docs/protocol_ws_im.md` 记录 `contentType`。当前音频类型就停留在“已定义未实现”状态，可作为扩展参照。

## 工具与文档资产

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/utils/xianyu_utils.py` - 签名、Cookie、解码
- `docs/api_gap_analysis.md` - 能力差距与排期
- `docs/how_to_add_api.md` - 扩展流程
- `docs/troubleshooting.md` - 排障手册
- `openspec/specs/*` - 能力规格
- `openspec/changes/archive/*` - 已归档变更
</details>

### 职责与边界

`xianyu_utils` 是纯函数集合，没有状态。`generate_sign` 与 `generate_device_id` 是协议关键算法；`trans_cookies` 把浏览器 Cookie 字符串转字典；`get_session_cookies_str` 反向把 Session 的 Cookie 拼回 Header；`decrypt` 用 msgpack 解 base64 数据。

`docs/` 与 `openspec/` 不是运行时代码，但它们是这个项目区别于同类脚本的核心资产。`docs/` 记录了每个 mtop 接口的请求参数、响应要点与注意事项；`openspec/` 记录了每个能力的验收场景和设计权衡，已归档 8 个变更（发布就绪、GitHub Actions、PyPI 打包、PyPy 支持、smoke harness、消息撤回、交易/擦亮、验货宝全链路）。

### 内部架构

```mermaid
graph TD
    Utils["xianyu_utils.py"]
    Utils --> Cookies["trans_cookies / trans_cookies_str"]
    Utils --> Session["get_session_cookies / get_session_cookies_str"]
    Utils --> Ids["generate_mid / generate_uuid / generate_device_id"]
    Utils --> Sign["generate_sign"]
    Utils --> Dec["decrypt"]
    Docs["docs/"] --> Protocol["protocol_mtop / protocol_ws_im"]
    Docs --> ApiDoc["14 份 mtop 接口记录"]
    Docs --> Guide["how_to_add_api / troubleshooting"]
    Specs["openspec/"] --> Spec["12 份能力规格"]
    Specs --> Archive["8 个归档变更"]
```

### 关键接口

```python
def trans_cookies(cookies_str: str) -> dict
def trans_cookies_str(cookies_dict: dict) -> str
def get_session_cookies_str(session) -> str
def generate_mid() -> str
def generate_uuid() -> str
def generate_device_id(user_id) -> str
def generate_sign(t, token, data) -> str
def decrypt(data) -> str
```

### 数据流

```mermaid
sequenceDiagram
    participant Api as API 模块
    participant Client as XianyuClient
    participant Utils as xianyu_utils
    Api->>Client: post_json
    Client->>Utils: generate_sign(t, token, data)
    Utils->>Utils: md5(token & t & salt & data)
    Utils-->>Client: hex
    Client-->>Api: response
    Note over Utils: Live 侧 decrypt 使用 msgpack
```

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 签名算法 | Python 重实现 | 执行站点 JS | 稳定性已足够，依赖更少 |
| 设备 ID | 用户 ID 的 MD5 派生 | 随机 UUID | 同一账号同一设备，减少风控信号 |
| Cookie 解析 | `"; "` 分隔 | 完整 RFC 解析 | 覆盖浏览器导出格式 |
| 消息解密 | msgpack | Protobuf | 当前消息体更接近 msgpack 形态 |
| 文档组织 | 一接口一文档 | 单一长文档 | 便于检索与增量维护 |
| 规格组织 | OpenSpec | 自由笔记 | 变更有验收场景，可追溯 |

### 配置与扩展点

`generate_sign` 中的盐值 `34839810` 是 Web 端 appKey，如果平台更换 appKey，需要同时修改 `core/client.py` 的 `build_mtop_params` 与 `utils` 中的盐值。`decrypt` 目前直接假定 msgpack，如果未来出现其他编码，应在这里增加格式探测而不是在调用方分支。

## MTop HTTP 与签名系统

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/core/client.py` - 全部横切逻辑
- `src/pyxianyu/utils/xianyu_utils.py:57` - 签名实现
- `docs/protocol_mtop.md` - 协议形态与常见错误
- `src/pyxianyu/apis/auth_api.py` - 最典型的调用样例
- `tests/test_release_readiness.py` - 签名相关测试的 mock 基础
</details>

### 问题与方法

闲鱼 Web 的所有业务操作都经 mtop 网关，请求必须带 `sign`。`sign` 由 URL 中的 `t`、Cookie 中的 `_m_h5_tk` token、固定 appKey 与表单里的 `data` 字符串共同决定。直接拼参数但不签名，会被网关拒绝；签名时 `data` 的序列化方式与请求体不一致，也会失败。

项目的做法是**把“参数构造”和“签名”绑定在同一个入口**：`build_mtop_params` 生成含 `t` 的参数字典，`build_signed_form` 从会话中挑 token、调用 `generate_sign`、把 `sign` 写回参数，并返回表单体 `{"data": data_val}`。业务层永远不需要看见 token 或 MD5。这个约束通过“API 模块只调用 `post_json`”在代码层面维持。

### 系统架构

```mermaid
graph TD
    Api["业务方法"] --> Params["build_mtop_params<br/>api / v / t / spm"]
    Api --> Data["data_val JSON 字符串"]
    Params --> Signed["build_signed_form"]
    Data --> Signed
    Signed --> Token["get_cookie_value<br/>_m_h5_tk"]
    Token --> Split["取 _ 前 token"]
    Split --> Sign["generate_sign"]
    Sign --> Post["Session.post"]
    Post --> Status["raise_for_status"]
    Status --> Json["parse_json_response"]
    Json --> Ensure["ensure_api_success"]
    Ensure --> Caller["业务返回"]
```

### 核心工作流

```mermaid
sequenceDiagram
    participant Api as API 模块
    participant Client as XianyuClient
    participant Cookie as Session Cookie
    participant Sign as generate_sign
    participant Mtop as mtop 网关
    Api->>Client: build_mtop_params
    Client-->>Api: params 含 t
    Api->>Client: post_json(url, params, data_val)
    Client->>Cookie: 按评分挑选 _m_h5_tk
    Cookie-->>Client: token_timestamp
    Client->>Sign: token, t, data_val
    Sign-->>Client: md5 hex
    Client->>Mtop: POST form data
    Mtop-->>Client: JSON 或 HTTP 错误
    Client->>Client: raise_for_status
    Client->>Client: parse_json_response
    Client->>Client: ensure_api_success
    Client-->>Api: 成功 payload
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| URL 表 | `core/client.py:18-41` | 20 个接口地址集中声明 |
| Header 模板 | `core/client.py:46` | 浏览器风格请求头 |
| mtop 参数 | `core/client.py:68` | 公共 query 参数 |
| Cookie 评分 | `core/client.py:86` | 处理同名 Cookie 冲突 |
| 签名表单 | `core/client.py:104` | token 提取、签名、表单体 |
| 请求发送 | `core/client.py:111` | 网络错误归一化 |
| 响应解析 | `core/client.py:132` | 非 JSON 响应归一化 |
| 业务校验 | `core/client.py:142` | `ret[0]` 成功判定 |
| 签名算法 | `utils/xianyu_utils.py:57` | MD5 拼接 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 签名入口 | 单一 `build_signed_form` | 各 API 自行计算 | 避免 data 与 sign 不一致 |
| token 提取 | 评分后取第一个 | 固定 `cookies.get` | 解决重复 Cookie 问题 |
| 错误边界 | 三层异常 | 统一异常 | 便于上层分别重试或刷新 |
| 成功判定 | 只看 `ret[0]` | 解析全部 ret | 与平台实际语义一致，但可能漏掉后续警告 |
| TLS | 默认校验，上传关闭 | 全部关闭 | 兼顾安全与兼容 |
| 重试 | 交给调用方 | 客户端内置重试 | 避免写操作被自动重复执行 |

### 配置与扩展点

```python
APP_KEY = "34839810"
DEFAULT_USER_AGENT = "Mozilla/5.0 ... Chrome/146.0.0.0 ..."
MTOP_GATEWAY = "https://h5api.m.goofish.com/h5/{api}/{version}/"
```

若平台更换 UA 或 `sec-ch-ua`，只需修改 `client.py`；若更换签名盐值，则必须同步修改 `xianyu_utils.py`。新增版本号时，在 `build_mtop_params` 的 `v` 参数中传入，不要修改默认值。

## 登录态与 Token 生命周期

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/apis/auth_api.py` - `get_token` 与 `refresh_token`
- `src/pyxianyu/core/client.py` - Cookie 清理与签名
- `src/pyxianyu/xianyu_live.py:340` - 注册时调用 Token
- `src/pyxianyu/xianyu_live.py:418` - 后台刷新线程
- `docs/protocol_mtop.md` - `_m_h5_tk` 与 token 错误
- `docs/troubleshooting.md` - 登录态排障
</details>

### 问题与方法

pyxianyu 不负责扫码登录，登录态完全来自调用方注入的 Cookie。但 Cookie 不是静态的：`_m_h5_tk` 有有效期，过期后所有签名请求都会失败；服务端还会通过 `Set-Cookie` 下发新的同名 Cookie，如果旧值残留在 Session 中，后续请求可能继续使用旧 token。

项目用三个机制处理：`get_token()` 用账号与设备 ID 换取 IM accessToken，并清理冲突 Cookie；`refresh_token()` 主动刷新登录用户信息；`XianyuLive` 在后台线程每 600 秒调用一次刷新，保证常驻进程不掉线。`get_token` 还提供了 `max_attempts` 参数，检测到“令牌过期”时可以重试。

### 生命周期状态

```mermaid
stateDiagram-v2
    [*] --> Injected: 注入 Cookie
    Injected --> Valid: get_token 成功
    Injected --> Expired: 缺少 _m_h5_tk
    Valid --> Valid: 正常请求
    Valid --> RefreshNeeded: 令牌过期或 600 秒定时
    RefreshNeeded --> Valid: refresh_token 成功
    RefreshNeeded --> Expired: 刷新失败
    Expired --> [*]: 需重新注入 Cookie
```

### 核心工作流

```mermaid
sequenceDiagram
    participant Live as XianyuLive
    participant Auth as AuthApi
    participant Client as XianyuClient
    participant Mtop as mtop
    Live->>Auth: get_token()
    Auth->>Client: build_mtop_params
    Auth->>Client: post_json with appKey deviceId
    Client->>Client: 读取 _m_h5_tk 并签名
    Client->>Mtop: login.token
    Mtop-->>Client: accessToken 或 令牌过期
    alt 令牌过期且还有重试
        Auth->>Auth: 再试一次
    else 成功
        Auth->>Client: clear_conflicting_cookies
        Auth-->>Live: data.accessToken
    end
    Note over Live: 后台线程每 600 秒 refresh_token
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| Token 获取 | `apis/auth_api.py:8` | 换取 accessToken，处理过期重试 |
| Token 刷新 | `apis/auth_api.py:51` | 刷新登录态 |
| Cookie 清理 | `core/client.py:156` | 删除冲突的域空 Cookie |
| 注册使用 | `xianyu_live.py:340` | 用 accessToken 发 `/reg` |
| 后台保活 | `xianyu_live.py:418` | 每 600 秒刷新 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 登录方式 | 外部注入 Cookie | 内置扫码 | 库保持无状态，登录交给上层 |
| 重试 | 显式 `max_attempts` 参数 | 无限递归重试 | 避免栈溢出与不可控循环 |
| Cookie 清理 | 只清理域空且路径根的同名项 | 全量重置 | 减少误删有效 Cookie |
| 保活 | 固定 600 秒 | 解析 token 过期时间 | 实现简单，但可能过于频繁或不足 |
| 刷新失败 | 由异常向上抛 | 静默忽略 | 让调用方感知登录态失效 |

### 配置与扩展点

```python
api = XianyuApis(cookies, device_id)
token = api.get_token()["data"]["accessToken"]
api.refresh_token()
```

`XianyuLive.init()` 调用的是默认 `max_attempts=1`。如果希望注册阶段自动重试，应显式改为 `self.xianyu.auth_api.get_token(max_attempts=2)`，否则“令牌过期”会直接失败。

## 商品管理系统

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/apis/item_api.py` - 全部商品能力
- `src/pyxianyu/xianyu_apis.py` - 门面转发
- `docs/mtop_taobao_idle_item_polish.md` - 擦亮接口记录
- `docs/mtop_idle_pc_idleitem_edit_detail.md` - 编辑详情
- `docs/mtop_idle_pc_idleitem_edit.md` - 编辑与重发布
- `openspec/specs/item-polish/spec.md` - 擦亮规格
</details>

### 问题与方法

商品管理覆盖了从查询到写入的完整生命周期：详情、按用户分页、全量聚合、擦亮、下架、发布前校验、预取参数、编辑详情、编辑、全新发布、基于编辑详情重上架。每个接口的 `data` 结构不同，有些接口还有幂等语义与平台限制。

项目的策略是**把“读”和“写”分开处理**。读操作直接透传原始响应；写操作则在接口之上补一层业务语义：擦亮把“今日已擦亮”视为幂等成功；编辑与发布补 `uniqueCode`、`bizcode`、`publishScene` 等默认字段；重上架先从编辑详情构造白名单 payload，再做类型归一化。

### 系统架构

```mermaid
graph TD
    Item["ItemApi"]
    Item --> Read["读能力"]
    Item --> Write["写能力"]
    Read --> Detail["get_item_info"]
    Read --> Page["get_user_items"]
    Read --> All["get_all_user_items"]
    Read --> EditDetail["get_item_edit_detail"]
    Write --> Polish["polish_item 幂等"]
    Write --> Down["downshelf_item"]
    Write --> Pre["prepublish_check / preget"]
    Write --> Edit["edit_item 默认字段"]
    Write --> Publish["publish_item 默认字段"]
    Write --> Reshelf["reshelf_item 组合"]
    Reshelf --> Build["build_reshelf_payload 白名单 + 归一化"]
    All --> Loop["nextPage 循环聚合"]
```

### 核心工作流

```mermaid
sequenceDiagram
    participant Caller as 调用方
    participant Api as ItemApi
    participant Client as XianyuClient
    participant Mtop as mtop
    Caller->>Api: get_all_user_items(user_id)
    Api->>Client: item.list 第 1 页
    Client->>Mtop: 请求
    Mtop-->>Client: cardList + nextPage
    loop nextPage 为真
        Api->>Client: item.list 下一页
        Client->>Mtop: 请求
        Mtop-->>Client: 新一页
    end
    Api-->>Caller: 聚合 cardList + pages

    Caller->>Api: reshelf_item(item_id)
    Api->>Client: editDetail
    Client->>Mtop: 请求
    Mtop-->>Api: 编辑详情
    Api->>Api: build_reshelf_payload
    Api->>Client: idleitem.edit
    Client->>Mtop: 请求
    Mtop-->>Caller: 编辑结果
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| 擦亮 | `apis/item_api.py:20` | 每日一次，重复视为成功 |
| 商品详情 | `apis/item_api.py:80` | 单商品查询 |
| 用户商品分页 | `apis/item_api.py:97` | 分组与翻页参数 |
| 全量聚合 | `apis/item_api.py:149` | 按 nextPage 循环 |
| 下架 | `apis/item_api.py:209` | 写操作 |
| 发布前校验 | `apis/item_api.py:227` | 可选 itemId |
| 预取参数 | `apis/item_api.py:247` | sourceId / scene / bizcode |
| 编辑详情 | `apis/item_api.py:273` | 读取可编辑字段 |
| 编辑 | `apis/item_api.py:290` | 补默认字段 |
| 发布 | `apis/item_api.py:313` | 补默认字段 |
| 重上架 payload | `apis/item_api.py:335` | 白名单复制与布尔归一化 |
| 重上架组合 | `apis/item_api.py:434` | 读详情 → 构造 → 编辑 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 擦亮重复 | 幂等成功 | 抛异常 | 每日一次限制是平台行为，不应视为失败 |
| 分页 | 单页 + 自动聚合 | 只自动聚合 | 兼顾精确控制与便利 |
| 编辑 payload | 白名单复制 | 原样透传整个详情 | 避免把只读字段提交回去 |
| 默认字段 | uuid4 + pcMainPublish | 要求调用方填写 | 降低使用门槛 |
| 布尔值 | 兼容 bool/str/number | 只接受 bool | 适配详情接口返回的字符串布尔 |
| 重上架 | 组合方法 | 只给底层原语 | 覆盖最常见场景 |

### 配置与扩展点

```python
payload = api.build_reshelf_payload(edit_detail_result, item_id=item_id)
result = api.edit_item(payload)
# 或者一步完成
result = api.reshelf_item(item_id, source_id=None)
```

`build_reshelf_payload` 的 `scalar_keys`、`object_keys`、`list_keys` 是新增字段时必须维护的白名单。平台新增可编辑字段而代码未收录时，重上架会静默丢失该字段，这是该设计的主要风险。

## 交易与验货宝回退系统

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/apis/trade_api.py` - 全部交易逻辑
- `src/pyxianyu/core/exceptions.py:31` - `XianyuYhbRequiredError`
- `openspec/specs/trade-order/spec.md` - 六态验收规格
- `openspec/changes/archive/2026-08-23-pyxianyu-yhb-full-pipeline/design.md` - 设计权衡
- `docs/mtop_taobao_idle_trade_order_render.md` - 渲染接口
- `docs/mtop_alibaba_idle_pc_yhb_order_create.md` - 验货宝创建
</details>

### 问题与方法

闲鱼下单有两条链路：普通商品走 `trade.order.render → trade.order.create`；验货宝商品走 `address.list.query → yhb.order.create.render → yhb.order.create`。问题在于，调用方在渲染前通常无法可靠判断商品属于哪条链路，平台可能在 render 阶段就拒绝，也可能拖到 create 阶段才返回“必走验货宝”。

项目的方案是**普通链路优先 + 两处信号捕获 + 自动回退**。`order_render` 与 `order_create` 都会把命中验货宝标记的异常转换成 `XianyuYhbRequiredError`；`place_order` 捕获后调用 `place_order_yhb`；后者自动查地址、渲染、创建，并把结果映射为六态 `status`。验货宝渲染失败时，只要不是账号失效，就用默认版本与数量继续，把最终判定交给 create。

### 系统架构

```mermaid
graph TD
    Place["place_order"]
    Place --> Normal["普通链路"]
    Normal --> Render["order_render"]
    Normal --> Create["order_create"]
    Render --> YhbSignal["YhbRequired 信号"]
    Create --> YhbSignal
    YhbSignal --> Fallback["place_order_yhb"]
    Fallback --> Address["get_address_list"]
    Fallback --> YhbRender["yhb_order_render<br/>best-effort"]
    Fallback --> YhbCreate["yhb_order_create"]
    Address --> Default["status=1 优先"]
    YhbRender --> Defaults["默认 yhbVersion=3 / qty=1"]
    Create --> Result["status + order_id + pay_url"]
```

### 核心工作流

```mermaid
sequenceDiagram
    participant Caller as 调用方
    participant Trade as TradeApi
    participant Mtop as mtop
    Caller->>Trade: place_order(item_id)
    Trade->>Mtop: trade.order.render
    alt 普通商品
        Mtop-->>Trade: itemBuyInfo
        Trade->>Mtop: trade.order.create
        Mtop-->>Trade: bizOrderId / payUrl
        Trade-->>Caller: status=success
    else 渲染阶段命中验货宝
        Mtop-->>Trade: FAIL_BIZ_ITEM_ONLY_YHB...
        Trade->>Trade: 抛出并捕获 YhbRequired
        Trade->>Mtop: address.list.query
        Mtop-->>Trade: addressList
        Trade->>Mtop: yhb.order.create.render
        Mtop-->>Trade: yhbVersion / buyQuantity
        Trade->>Mtop: yhb.order.create
        Mtop-->>Trade: bizOrderId / payUrl
        Trade-->>Caller: status=yhb_success
    end
```

### 订单状态机

```mermaid
stateDiagram-v2
    [*] --> Rendering
    Rendering --> Creating: itemBuyInfo 存在
    Rendering --> YhbRequired: 命中验货宝标记
    Rendering --> Failed: 其他错误
    Rendering --> AccountInvalid: 登录态失效
    Creating --> Success: 订单创建成功
    Creating --> YhbRequired: create 阶段命中验货宝
    Creating --> Failed: 其他错误
    YhbRequired --> YhbFallback: 地址可用
    YhbRequired --> YhbRequired: 无地址 / 回退失败
    YhbFallback --> YhbSuccess: 验货宝订单创建成功
    YhbFallback --> YhbFailed: 创建失败
    YhbFallback --> AccountInvalid: 登录态失效
    Success --> [*]
    Failed --> [*]
    AccountInvalid --> [*]
    YhbSuccess --> [*]
    YhbFailed --> [*]
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| 验货宝信号转换 | `apis/trade_api.py:41` | 把业务错误转为专属异常 |
| 账号失效识别 | `apis/trade_api.py:53` | 关键词匹配 |
| 地址列表 | `apis/trade_api.py:66` | 默认地址选择 |
| 验货宝渲染 | `apis/trade_api.py:115` | best-effort 降级 |
| 验货宝创建 | `apis/trade_api.py:183` | 六字段 payload |
| 验货宝组合 | `apis/trade_api.py:236` | 地址 → 渲染 → 创建 |
| 普通渲染 | `apis/trade_api.py:362` | 提取 `itemBuyInfo` |
| 普通创建 | `apis/trade_api.py:409` | 包装 `params` 字符串 |
| 统一入口 | `apis/trade_api.py:460` | 两链路编排与状态归一化 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 商品类型判断 | 先普通，失败再回退 | 提前探测 | 平台没有稳定探测接口 |
| 回退信号 | 专属异常 | 返回码字符串 | 异常可跨层传播，语义清晰 |
| 验货宝渲染失败 | 默认值继续 | 立即失败 | 提高下单成功率，真实拦截交给创建 |
| 账号失效 | 关键词识别 | 精确错误码 | 平台错误码不完整，只能文本匹配 |
| 返回结构 | 六态 status | 抛异常 | 调用方无需 try/except 正常分支 |
| 地址选择 | status=1 优先 | 要求显式传地址 | 降低调用成本，同时允许覆盖 |

### 配置与扩展点

```python
result = api.place_order(item_id)
if result["status"] == "yhb_required":
    # 回退未启动（通常是无收货地址）
    ...
elif result["status"] == "account_invalid":
    # 需要刷新 Cookie
    ...
```

新增平台错误标记时，应更新 `_YHB_ONLY_MARKERS` 与 `_ACCOUNT_INVALID_MARKERS`，并同步 `openspec/specs/trade-order/spec.md` 的验收场景。注意 `place_order` 在“非 yhb_required”分支会把 `normal_result` 自身写入 `normal_result["normal_result"]`，形成循环引用，任何 `json.dumps(result)` 都会失败；详见“风险与质量观察”。

## WebSocket IM 系统

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/xianyu_live.py` - 连接、收发、历史、心跳
- `docs/protocol_ws_im.md` - 协议总览
- `docs/api_gap_analysis.md` - 已实现与缺失路由
- `src/pyxianyu/message/types.py` - 消息与回执模型
- `scripts/smoke_1_0.py:418` - WS 冒烟用例
</details>

### 问题与方法

闲鱼私信走 `wss-goofish.dingtalk.com`，协议是钉钉系的 `lwp` JSON 信封。连上不等于可用：必须先通过 HTTP 换取 accessToken，发送 `/reg` 注册帧，再发同步位点确认；此后每条服务端消息都要 ACK，并周期性发送 `/!` 心跳。请求与响应通过 `mid` 关联，服务端会先下发 `/s/vulcan` 作为可以发送业务请求的信号。

项目把这些规则固化在三个基础方法里：`_ws_connect` 处理 websockets 版本差异，`_ack_message` 统一回执，`_send_lwp_and_wait` 负责“发请求、等 mid、处理超时与流控”。上层的发送、撤回、历史消息都构建在它们之上。

### 系统架构

```mermaid
graph TD
    Main["main"]
    Main --> Thread["user_alive 守护线程"]
    Main --> Conn["_ws_connect"]
    Conn --> Init["init: /reg + ackDiff"]
    Conn --> Beat["heart_beat 15s"]
    Conn --> Loop["async for 消息循环"]
    Loop --> Ack["_ack_message"]
    Loop --> Handle["handle_message"]
    Send["send_msg"] --> Wait["_send_lwp_and_wait"]
    Recall["recall_message"] --> Wait
    History["list_all_conversations"] --> Loop2["独立连接消息循环"]
    Once["send_msg_once"] --> Init
    Once --> Chat["create_chat"]
    Wait --> Vulcan["等待 /s/vulcan 后发送"]
    Wait --> Match["按 mid 匹配"]
    Wait --> Backoff["400600001 退避重试"]
```

### 核心工作流

```mermaid
sequenceDiagram
    participant Live as XianyuLive
    participant Api as XianyuApis
    participant Wss as wss-goofish
    participant Peer as 对方用户
    Live->>Api: get_token
    Api-->>Live: accessToken
    Live->>Wss: /reg
    Live->>Wss: /r/SyncStatus/ackDiff
    loop 每 15 秒
        Live->>Wss: /!
    end
    Peer->>Wss: 发送私信
    Wss-->>Live: 推送帧
    Live->>Wss: ACK
    Live->>Live: handle_message
    Live->>Wss: /r/MessageSend/sendByReceiverScope
    Wss-->>Live: body 含 messageId
    Live-->>Live: SentMessageReceipt
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| 兼容连接 | `xianyu_live.py:27` | 自动选择 header 参数 |
| 回执 | `xianyu_live.py:66` | 回传 mid/sid/app-key/ua/dt |
| 历史消息 | `xianyu_live.py:95` | 分页拉取并升序整理 |
| 创建会话 | `xianyu_live.py:159` | 单聊会话 |
| 请求响应 | `xianyu_live.py:178` | mid 匹配、超时、流控退避 |
| 等响应 | `xianyu_live.py:223` | `/s/vulcan` 触发与 deadline |
| 发送 | `xianyu_live.py:242` | 文本/图片编码 |
| 撤回 | `xianyu_live.py:295` | 五态结果 |
| 注册 | `xianyu_live.py:340` | `/reg` 与 ackDiff |
| 一步发送 | `xianyu_live.py:384` | 建连 → 创建会话 → 发送 |
| 心跳 | `xianyu_live.py:412` | 15 秒 |
| 保活 | `xianyu_live.py:418` | 600 秒刷新 |
| 主循环 | `xianyu_live.py:423` | ACK + 分发 |
| 示例回复 | `xianyu_live.py:461` | echo 回复 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| header 参数 | 运行时签名探测 | 固定 `extra_headers` | websockets 12→15 参数改名 |
| 代理 | 支持时显式 `proxy=None` | 继承环境变量 | 避免本地代理干扰 WSS |
| 请求触发 | 等 `/s/vulcan` | 连接后立即发 | 与网页行为一致，成功率更高 |
| 流控 | 3 次 2/4/6 秒退避 | 无限重试 | 平衡成功率与延迟 |
| 历史消息 | 独立短连接 | 复用主连接 | 避免与实时循环争抢消息 |
| 一步发送 | `send_msg_once` | 只提供长连接 API | 适配 MCP 等短调用 |
| 重连 | 无 | 自动重连 | 代码简单，但常驻场景需外部守护 |

### 配置与扩展点

```python
BASE_URL = "wss://wss-goofish.dingtalk.com/"
HEARTBEAT_SECONDS = 15
TOKEN_REFRESH_SECONDS = 600
RATE_LIMIT_CODE = "400600001"
RATE_LIMIT_RETRIES = 3
```

新增路由时，body 结构必须按平台要求精确构造：`listUserMessages` 是五元数组，`recallMessage` 是单元素字符串数组，`sendByReceiverScope` 是两元素数组。这些“位置敏感”的数组无法用命名参数表达，是协议中最容易出错的部分。

## 消息发送、回执与撤回

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/xianyu_live.py:242` - `send_msg`
- `src/pyxianyu/xianyu_live.py:295` - `recall_message`
- `src/pyxianyu/xianyu_live.py:41` - messageId 解析
- `src/pyxianyu/message/types.py:61` - 回执模型
- `docs/protocol_ws_im_recall.md` - 完整协议与解析顺序
- `openspec/specs/im-recall-cap/spec.md` - 撤回规格
</details>

### 问题与方法

发送消息本身只需一个 lwp 请求，但“发出去之后还能撤回”要求拿到服务端分配的 `messageId`。问题是不同版本、不同消息类型的响应结构不一致：`messageId` 可能出现在顶层，也可能嵌套在数字键 `"1"` 下，甚至只是 `"1".1` 的字符串；如果全部解析失败，只能用本地 uuid 兜底。

项目的做法是**固定解析顺序 + 结构化回执 + 状态化撤回**。`_parse_message_id` 依次尝试三条服务端路径，最后回退到调用时生成的 uuid，并把命中的路径记录在 `parse_path`，方便事后判断回执是否“服务端真实 ID”。`recall_message` 把响应的 `code` 与 `reason` 归一化为五态，并在命中流控时由底层自动退避。

### 核心工作流

```mermaid
sequenceDiagram
    participant App as 调用方
    participant Live as XianyuLive
    participant Wss as WebSocket
    App->>Live: send_msg(ws, cid, toid, text)
    Live->>Live: generate_uuid + base64 载荷
    Live->>Wss: sendByReceiverScope
    Wss-->>Live: body
    Live->>Live: _parse_message_id
    alt 命中服务端 ID
        Live-->>App: SentMessageReceipt
    else 全部未命中
        Live-->>App: sent_uuid_fallback
    end
    App->>Live: recall_message(ws, receipt.messageId)
    Live->>Wss: recallMessage [message_id]
    Wss-->>Live: code + reason
    Live->>Live: 状态映射
    Live-->>App: RecallResult
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| 消息 ID 解析 | `xianyu_live.py:41` | 三条服务端路径 + uuid 兜底 |
| 发送编码 | `xianyu_live.py:242` | 文本/图片 base64 |
| 回执 | `message/types.py:61` | 兼容 bool 与字典访问 |
| 撤回 | `xianyu_live.py:295` | 五态映射 |
| 流控退避 | `xianyu_live.py:178` | 3 次指数退避 |
| 撤回规格 | `openspec/specs/im-recall-cap/spec.md` | 验收场景 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 解析顺序 | 固定优先级 | 按消息类型分支 | 响应结构不稳定，统一顺序更稳 |
| 兜底 | 本地 uuid | 直接抛错 | 保证发送结果可追踪 |
| 回执字段 | 保留原始 body/full | 只留 messageId | 便于排查协议变化 |
| 撤回失败 | 返回结果对象 | 抛异常 | 调用方分支更自然 |
| 撤回时限 | 服务端 reason 判定 | 本地计时 | 以平台为准，避免时钟误差 |
| 流控 | 底层自动退避 | 上层重试 | 所有 lwp 调用共享 |

### 配置与扩展点

```python
receipt = await live.send_msg(ws, cid, toid, make_text("hello"))
print(receipt.messageId, receipt.parse_path)
result = await live.recall_message(ws, receipt.messageId)
if result.status == "rate_limit":
    await asyncio.sleep(10)
```

若平台把 `messageId` 移到新的嵌套位置，应扩展 `_parse_message_id` 并更新 `docs/protocol_ws_im_recall.md` 的解析表，而不是在调用方做二次解析。

## 冒烟验证与测试体系

<details>
<summary>Related Source Files</summary>

- `scripts/smoke_1_0.py` - 六用例 harness
- `scripts/smoke_env.example` - 环境变量模板
- `tests/test_smoke.py` - 导入冒烟
- `tests/test_release_readiness.py` - 发布就绪性单测
- `docs/troubleshooting.md` - Harness FAQ
- `.github/workflows/ci.yml` - 单测执行
</details>

### 问题与方法

协议库的难点是测试：单元测试无法验证真实协议，端到端测试又依赖账号、商品与网络，还可能在 CI 中产生真实订单。项目采用**分层验证**：仓库内单测只验证导入与关键分支；另有一套独立 harness，用“可选真实账号 + 可选 mock”的方式验证调用面与返回形状。

harness 的核心思想是**失败安全**。缺少凭证就 SKIP，而不是 FAIL；下单必须两层 opt-in；WS 必须显式开启；流控错误也记为 SKIP。这样空环境跑出来是稳定结果，真实环境又能深测。退出码约定为：全 PASS 或 SKIP 返回 0，存在 FAIL 返回 2，参数错误返回 3。

### 系统架构

```mermaid
graph TD
    Main["smoke_1_0.py main"]
    Main --> Env["_build_env / _load_dotenv_local"]
    Main --> Ctx["_build_ctx: mock 或 real"]
    Main --> Select["_select_cases"]
    Select --> Cases["6 个 Case"]
    Cases --> Token["get_token"]
    Cases --> Search["search_items"]
    Cases --> UserItems["get_user_items"]
    Cases --> Polish["polish_item"]
    Cases --> Order["place_order"]
    Cases --> Ws["ws_list_all_conversations"]
    Ctx --> Apis["XianyuApis"]
    Ctx --> Live["XianyuLive"]
    Cases --> Result["SmokeResult"]
    Result --> Report["终端汇总 / JSON 报告"]
```

### 核心工作流

```mermaid
flowchart LR
    Start["启动"] --> Env["读取 env 与 .env.local"]
    Env --> Mode{"有 XY_COOKIE_STR?"}
    Mode -->|否| Mock["mock 模式"]
    Mode -->|是| Real["real 模式"]
    Mock --> Select["选择用例"]
    Real --> Select
    Select --> Check["检查 requires 与代码属性"]
    Check -->|缺失| Skip["SKIP"]
    Check -->|满足| Run["执行"]
    Run --> Pass{"shape 合法?"}
    Pass -->|是| PASS["PASS"]
    Pass -->|否| FAIL["FAIL"]
    PASS --> Summary["汇总 + 退出码"]
    Skip --> Summary
    FAIL --> Summary
```

### 关键组件

| 组件 | 文件与位置 | 职责 |
|------|-----------|------|
| 结果模型 | `scripts/smoke_1_0.py:68` | 状态、耗时、模式、payload |
| 运行上下文 | `scripts/smoke_1_0.py:90` | 环境、Cookie、apis、live |
| 用例基类 | `scripts/smoke_1_0.py:108` | 依赖检查、异常捕获、计时 |
| Token 用例 | `scripts/smoke_1_0.py:182` | mock 或真实获取 |
| 搜索用例 | `scripts/smoke_1_0.py:218` | 分页与结果 shape |
| 用户商品用例 | `scripts/smoke_1_0.py:246` | 列表返回 |
| 擦亮用例 | `scripts/smoke_1_0.py:302` | 幂等返回 |
| 下单用例 | `scripts/smoke_1_0.py:339` | 两层 opt-in + 六态校验 |
| WS 用例 | `scripts/smoke_1_0.py:418` | 超时与流控 SKIP |
| 环境加载 | `scripts/smoke_1_0.py:559` | 可选 dotenv |
| 主函数 | `scripts/smoke_1_0.py:683` | 编排、汇总、退出码 |

### 设计决策与取舍

| 决策 | 选择了 | 放弃了 | 理由 |
|------|--------|--------|------|
| 测试分层 | 单测 + 独立 harness | 全部 unittest | 真实协议需要账号与网络 |
| 空环境 | mock 模式 | 直接失败 | 保证 CI 与本地可运行 |
| 写操作 | 两层 opt-in | 单开关 | 降低真实下单风险 |
| WS | 显式开启 | 默认连接 | 避免公网依赖 |
| 失败判定 | 调用面 + shape | 业务成功率 | 避免反复产生真实订单 |
| 流控 | 记 SKIP | 记 FAIL | 区分平台抖动与代码缺陷 |

### 配置与扩展点

```bash
python scripts/smoke_1_0.py
python scripts/smoke_1_0.py --case polish_item,place_order
python scripts/smoke_1_0.py --only-http --json report.json
XY_RUN_LIVE_TESTS=1 python scripts/smoke_1_0.py --only-ws
```

新增用例时，继承 `Case` 并声明 `requires` 与 `requires_attrs`，在 `_run` 中返回 `SmokeResult`。不要在用例内直接 `sys.exit`，否则会破坏汇总。

## 构建系统

<details>
<summary>Related Source Files</summary>

- `pyproject.toml` - 包元数据与 hatchling 配置
- `requirements.txt` - 直接依赖清单
- `Dockerfile` - 容器构建
- `.gitignore` - 构建产物与本地环境忽略
- `openspec/specs/packaging/spec.md` - 打包规格
</details>

### 构建流水线

```mermaid
flowchart LR
    Src["src/pyxianyu"] --> Hatch["hatchling"]
    Meta["pyproject.toml"] --> Hatch
    Readme["README.md"] --> Hatch
    License["LICENSE"] --> Hatch
    Hatch --> Sdist["sdist"]
    Hatch --> Wheel["wheel"]
    Sdist --> Twine["twine check"]
    Wheel --> Twine
    Twine --> PyPI["PyPI"]
```

### 构建配置

| 配置项 | 值 | 说明 |
|--------|-----|------|
| 包名 | `pyxianyu` | PyPI 项目名 |
| 版本 | `1.0.0` | 与 release tag 强校验 |
| Python 要求 | `>=3.9` | 元数据声明 |
| 构建后端 | `hatchling` | PEP 517 |
| Wheel 包路径 | `src/pyxianyu` | src 布局 |
| 依赖 | 6 个直接依赖 | 见依赖章节 |
| Docker 基础镜像 | `python:3.12-slim` | 与支持矩阵一致 |
| Docker 入口 | `python -m pyxianyu.xianyu_live` | 当前模块无主函数，容器会立即退出 |

## 测试基础设施

<details>
<summary>Related Source Files</summary>

- `tests/test_smoke.py` - 导入与子模块测试
- `tests/test_release_readiness.py` - 门面与 Token 重试测试
- `scripts/smoke_1_0.py` - 端到端 harness
- `.github/workflows/ci.yml` - CI 执行范围
- `openspec/specs/release-readiness/spec.md` - 发布就绪规格
</details>

### 测试策略

| 测试类型 | 工具 | 覆盖情况 |
|----------|------|----------|
| 导入冒烟 | unittest | 顶层包与全部子模块可导入 |
| 单元测试 | unittest + Mock | 门面转发、Token 重试两条路径 |
| 编译检查 | compileall | CI 中全量编译 `src` |
| 端到端 HTTP | smoke harness | 5 个 HTTP 用例，mock 或真实 |
| 端到端 WS | smoke harness | 1 个 WS 用例，显式开启 |
| 真实下单 | 手动 opt-in | 两层开关，不在 CI 执行 |
| 覆盖率 | 未配置 | 无覆盖率统计 |

### 测试配置

```python
class ReleaseReadinessTest(unittest.TestCase):
    def test_xianyu_apis_exposes_user_page_nav(self):
        api = XianyuApis({"_m_h5_tk": "token_value_123"}, "device-id")
        api.user_api.get_user_page_nav = Mock(return_value={"data": {"userId": "123"}})
        self.assertEqual(api.get_user_page_nav()["data"]["userId"], "123")
```

实际仓库中只有两个测试文件、五个测试方法。文档中提到的 `tests/test_trade_yhb.py`、`tests/test_live_recall.py`、`tests/test_user_profile.py` 并未随仓库提供，属于文档与代码不一致。

## CI/CD 流水线

<details>
<summary>Related Source Files</summary>

- `.github/workflows/ci.yml` - 多版本 CI
- `.github/workflows/release.yml` - 发布流程
- `pyproject.toml` - 版本来源
- `README.md:246` - Trusted Publishing 说明
</details>

### CI 流程

```mermaid
flowchart TD
    Push["push / pull_request"] --> Matrix["CPython 3.9 - 3.13 矩阵"]
    Push --> Pypy["PyPy 3.10 单任务"]
    Matrix --> Install["安装 requirements + editable"]
    Install --> Import["导入冒烟"]
    Import --> Compile["compileall"]
    Compile --> Unit["unittest discover"]
    Pypy --> Build["python -m build"]
    Build --> Wheel["安装 wheel"]
    Wheel --> Import2["导入冒烟"]
    Import2 --> Compile2["compileall src"]
    Compile2 --> Unit2["unittest discover"]
```

### 发布流程

```mermaid
sequenceDiagram
    participant Dev as 开发者
    participant GH as GitHub
    participant CI as Release Workflow
    participant PyPI as PyPI
    Dev->>GH: push tag vX.Y.Z
    GH->>CI: 触发 release.yml
    CI->>CI: 校验 tag 格式
    CI->>CI: 对比 pyproject 版本
    CI->>CI: build + twine check
    CI->>CI: 安装 wheel 并全量导入
    CI->>CI: 检查 __all__ 导出
    CI->>PyPI: Trusted Publishing
```

CI 与发布流程都很完整，但有两个缺口：`scripts/smoke_1_0.py` 没有在 CI 中执行；单测覆盖率极低，交易与 IM 的关键分支没有仓库内测试。发布流程本身是可靠的：tag 与版本不一致会直接失败，wheel 安装后会验证全部导出。

## 依赖管理

<details>
<summary>Related Source Files</summary>

- `pyproject.toml` - 依赖声明
- `requirements.txt` - 直接安装清单
- `.github/workflows/ci.yml` - 矩阵安装
- `src/pyxianyu/utils/xianyu_utils.py` - 第三方导入
- `src/pyxianyu/xianyu_live.py` - websockets 导入
</details>

### 关键依赖

| 依赖 | 声明版本 | 用途 |
|------|----------|------|
| requests | `>=2.31.0` | HTTP 请求 |
| loguru | `>=0.7.2` | 日志 |
| websockets | `>=12.0` | WebSocket 连接 |
| msgpack | `>=1.0.0` | 消息解码 |
| blackboxprotobuf | `>=1.0.1` | 已声明并导入，但当前未使用 |
| typing-extensions | `>=4.0.0` | TypedDict 兼容 |
| hatchling | 构建时 | 打包后端 |

### 依赖策略

`requirements.txt` 无版本约束，`pyproject.toml` 只有下限没有上限。对于依赖协议行为的库，这带来两个风险：`websockets` 的大版本可能再次改名连接参数；`msgpack` 的 `strict_map_key` 等参数行为可能变化。代码已经用运行时探测兼容 `websockets` 的 header 参数，但尚未处理 Python 3.13 以外的新变化。

`blackboxprotobuf` 被 `xianyu_utils.py` 导入却未使用，属于无效依赖，应删除或真正用于 Protobuf 帧解析。`msgpack` 是实际使用的核心依赖。建议为 `websockets` 与 `msgpack` 加上上限，并在 CI 中增加“最低版本 + 最新版本”两档安装，提前暴露兼容性问题。

## 运行与扩展指南

<details>
<summary>Related Source Files</summary>

- `README.md` - 安装、Cookie、Docker、harness
- `docs/how_to_add_api.md` - 新增接口流程
- `docs/troubleshooting.md` - 常见错误
- `src/pyxianyu/__init__.py` - 导入入口
- `scripts/smoke_env.example` - 凭证与开关
</details>

### 最小运行路径

```mermaid
flowchart LR
    Install["pip install pyxianyu"] --> Cookie["准备登录态 Cookie"]
    Cookie --> Construct["构造 XianyuApis 或 XianyuLive"]
    Construct --> Call["调用能力方法"]
    Call --> Handle{"结果"}
    Handle -->|成功| Use["业务使用"]
    Handle -->|失败| Diagnose["按异常类型排障"]
    Diagnose --> Cookie
```

### 常见入口对照

| 目标 | 入口 | 前置条件 |
|------|------|----------|
| 查询商品详情 | `XianyuApis.get_item_info` | Cookie 含 `_m_h5_tk` |
| 搜索商品 | `XianyuApis.search_items` | 同上 |
| 擦亮商品 | `XianyuApis.polish_item` | 商品属于本人且在售 |
| 全量商品 | `XianyuApis.get_all_user_items` | 用户 ID |
| 下单 | `XianyuApis.place_order` | 有效地址、明确授权 |
| 收发私信 | `XianyuLive` | 登录态 Cookie、`unb` |
| 撤回 | `XianyuLive.recall_message` | 两分钟内的本人消息 |
| 冒烟验证 | `scripts/smoke_1_0.py` | 可选 `XY_*` 环境变量 |

### 扩展新接口的推荐流程

1. 在浏览器抓包，记录 URL、query、`data` 原文与响应 `ret`。
2. 在 `docs/` 新建对应接口文档，脱敏 sessionId、messageId、cid。
3. 在 `core/client.py` 注册 URL（若为新网关）。
4. 在 `apis/*_api.py` 实现方法，复用 `build_mtop_params` 与 `post_json`。
5. 在 `xianyu_apis.py` 增加门面转发。
6. 增加 fake client 单测，验证 params 与 data 字符串。
7. 在 smoke harness 增加可选真实用例，写操作必须 opt-in。
8. 更新 `openspec/specs/` 的验收场景。

## 风险与质量观察

<details>
<summary>Related Source Files</summary>

- `src/pyxianyu/apis/trade_api.py:540` - 循环引用
- `src/pyxianyu/xianyu_live.py:184` - 未导入的 `Any`
- `src/pyxianyu/xianyu_live.py:461` - 静默异常处理
- `README.md:126` - 文档中的 `list_newest`
- `Dockerfile:12` - 无主函数的模块入口
- `docs/api_gap_analysis.md` - 能力差距
</details>

### 代码级问题

| 问题 | 位置 | 影响 |
|------|------|------|
| 返回结果循环引用 | `trade_api.py:542-552` | `normal_result["normal_result"] = normal_result`，`json.dumps` 会抛 `Circular reference detected` |
| `Any` 未导入 | `xianyu_live.py:184, 322` | 局部变量注解不在运行时求值，暂时无害；静态检查会报错 |
| `handle_message` 未绑定 `data` | `xianyu_live.py:462-476` | 首段解析失败时 `decrypt(data)` 可能触发 `UnboundLocalError`，被静默吞掉 |
| 无重连 | `xianyu_live.py:423` | 长连接断开后进程退出，常驻场景需外部守护 |
| `list_newest` 不存在 | `README.md:126` | 文档声称的会话列表方法未实现 |
| Docker 启动即退出 | `Dockerfile:12` | `xianyu_live.py` 无 `__main__`，`python -m` 不启动监听 |
| 文档中的测试文件缺失 | `docs/protocol_ws_im_recall.md`、`docs/api_gap_analysis.md` | 声称的 `test_trade_yhb.py` 等不在仓库 |
| `blackboxprotobuf` 未使用 | `utils/xianyu_utils.py:8` | 增加安装体积与依赖风险 |
| `get_token` 默认只试一次 | `apis/auth_api.py:8` | 注册阶段遇到“令牌过期”直接失败 |
| 文档绝对路径失效 | `docs/api_gap_analysis.md` | 指向另一台机器的 `file:///Users/huan.zhang/...` |

### 运行风险

- Cookie 即账号，示例与日志不得输出真实 Cookie；当前库不会主动打印，但冒烟脚本对 `XY_COOKIE_STR` 做了脱敏。
- 下单接口会产生真实未付款订单，自动重试可能重复下单；调用方不应在未知结果时盲目重试。
- 高频调用会触发 `FAIL_SYS_USER_VALIDATE` 或 IM 流控 `400600001`；库只对 IM 流控做了本地退避，HTTP 侧没有节流。
- 平台协议变更会导致签名、消息 ID 或下单字段失效；项目依赖文档与冒烟脚本发现回归，而非自动化契约测试。
- `websockets` 与 `msgpack` 未设上限，升级可能破坏兼容性。

### 建议

1. 修复 `place_order` 的循环引用：把 `normal_result.setdefault("normal_result", normal_result)` 改为 `None` 或复制一份浅拷贝。
2. 为 `XianyuLive` 增加重连循环与连接健康检查，或在 README 明确要求外部 supervisor。
3. 在 `handle_message` 中显式判断消息形状，避免依赖异常控制流与未绑定变量。
4. 移除未使用的 `blackboxprotobuf`，或实现真正的 Protobuf 解码路径。
5. 在 CI 中运行 `scripts/smoke_1_0.py` 的 mock 模式，确保返回形状不回退。
6. 补齐交易与撤回的单测，至少覆盖状态映射与 messageId 解析的四条路径。
7. 修正 README 的 `list_newest`、Docker 入口说明，以及文档中失效的测试文件与绝对路径。

## 附录：HTTP 接口清单

| 方法 | mtop / 网关 | 版本 | 文件 |
|------|-------------|------|------|
| `get_token` | `mtop.taobao.idlemessage.pc.login.token` | 1.0 | `apis/auth_api.py` |
| `refresh_token` | `mtop.taobao.idlemessage.pc.loginuser.get` | 1.0 | `apis/auth_api.py` |
| `get_item_info` | `mtop.taobao.idle.pc.detail` | 1.0 | `apis/item_api.py` |
| `get_user_items` | `mtop.idle.web.xyh.item.list` | 1.0 | `apis/item_api.py` |
| `polish_item` | `mtop.taobao.idle.item.polish` | 2.0 | `apis/item_api.py` |
| `downshelf_item` | `mtop.taobao.idle.item.downshelf` | 2.0 | `apis/item_api.py` |
| `prepublish_check` | `mtop.idle.pc.idleitem.prepublish.check` | 1.0 | `apis/item_api.py` |
| `preget` | `mtop.idle.pc.idleitem.preget` | 1.0 | `apis/item_api.py` |
| `get_item_edit_detail` | `mtop.idle.pc.idleitem.editDetail` | 1.0 | `apis/item_api.py` |
| `edit_item` | `mtop.idle.pc.idleitem.edit` | 1.0 | `apis/item_api.py` |
| `publish_item` | `mtop.idle.pc.idleitem.publish` | 1.0 | `apis/item_api.py` |
| `search_items` | `mtop.taobao.idlemtopsearch.pc.search` | 1.0 | `apis/search_api.py` |
| `get_user_page_nav` | `mtop.idle.web.user.page.nav` | 1.0 | `apis/user_api.py` |
| `get_address_list` | `mtop.taobao.idle.logistic.address.list.query` | 1.0 | `apis/trade_api.py` |
| `order_render` | `mtop.taobao.idle.trade.order.render` | 7.0 | `apis/trade_api.py` |
| `order_create` | `mtop.taobao.idle.trade.order.create` | 5.0 | `apis/trade_api.py` |
| `yhb_order_render` | `mtop.alibaba.idle.pc.yhb.order.create.render` | 1.0 | `apis/trade_api.py` |
| `yhb_order_create` | `mtop.alibaba.idle.pc.yhb.order.create` | 1.0 | `apis/trade_api.py` |
| `upload_media` | `stream-upload.goofish.com/api/upload.api` | — | `apis/media_api.py` |

## 附录：WebSocket lwp 路由

| lwp | 方向 | 用途 | 状态 |
|-----|------|------|------|
| `/reg` | 客户端→服务端 | 注册连接 | 已实现 |
| `/!` | 客户端→服务端 | 心跳 | 已实现 |
| `/r/SyncStatus/ackDiff` | 客户端→服务端 | 同步位点确认 | 已实现 |
| `/r/MessageManager/listUserMessages` | 客户端→服务端 | 历史消息 | 已实现 |
| `/r/SingleChatConversation/create` | 客户端→服务端 | 创建单聊 | 已实现 |
| `/r/MessageSend/sendByReceiverScope` | 客户端→服务端 | 发送消息 | 已实现 |
| `/r/MessageManager/recallMessage` | 客户端→服务端 | 撤回消息 | 已实现 |
| `/r/Conversation/listNewestPagination` | 客户端→服务端 | 会话列表分页 | 未实现 |
| `/r/Conversation/setTop` | 客户端→服务端 | 会话置顶 | 未实现 |
| `/s/vulcan` | 服务端→客户端 | 可发送业务请求信号 | 已处理 |

## 附录：订单状态枚举

| status | 含义 | 是否产生订单 |
|--------|------|--------------|
| `success` | 普通链路下单成功 | 是 |
| `yhb_required` | 商品必走验货宝，但回退未完成 | 否 |
| `yhb_success` | 验货宝链路下单成功 | 是 |
| `yhb_failed` | 验货宝链路下单失败 | 可能部分完成 |
| `account_invalid` | 登录态失效 | 否 |
| `failed` | 其他失败 | 否 |

## 附录：测试与验证矩阵

| 场景 | 单元测试 | 冒烟 harness | CI |
|------|----------|--------------|-----|
| 包导入 | 是 | — | 是 |
| Token 重试 | 是 | mock | 是 |
| 门面转发 | 是 | — | 是 |
| 搜索 | 否 | mock / real | 否 |
| 商品列表 | 否 | mock / real | 否 |
| 擦亮幂等 | 否 | mock / real | 否 |
| 下单六态 | 否 | mock / 显式 real | 否 |
| WebSocket 历史 | 否 | mock / 显式 real | 否 |
| 消息发送与撤回 | 否 | — | 否 |
| 验货宝回退 | 否 | 间接覆盖 | 否 |

## 总结

pyxianyu 是一个“协议知识工程化”的典型案例。它没有试图重写浏览器的全部算法，而是接受签名与消息格式已经稳定这一前提，用纯 Python 复刻关键路径，再把复杂度花在结构上：统一客户端、按领域拆分 API、薄门面、结构化错误、可回退的交易链路、可开关的验证体系。这让它比同类单文件脚本更适合被集成为长期依赖。

它的不足同样明显：关键写路径缺少仓库内测试，IM 层没有重连，若干文档与代码不一致，`place_order` 还存在会破坏 JSON 序列化的循环引用。这些都属于“工程收尾”问题，而不是架构问题。对使用者而言，最值得先做的是补齐交易与撤回测试、修复循环引用、增加长连接重连，并让 mock 版 smoke harness 进入 CI；对维护者而言，下一步最有价值的能力是补上会话列表分页与扫码登录，把当前需要上层承担的两块空白收回库内。
