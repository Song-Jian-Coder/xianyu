# 自动发货服务 · 服务器部署说明

> 目标：在服务器上常驻运行 `auto_delivery.py --watch`，卖家订单付款后自动发送网盘链接。
> 不部署网页工作台（工作台无鉴权，不要暴露公网）。

## 1. 需要上传的文件

只传自动发货所需的最小集合，不要传 `J_艺术/` 里的 PDF 和 `提取内容/`（几 GB，服务端用不到）。

```text
pyxianyu-main/
├── scripts/
│   ├── serve_workbench.py       # auto_delivery 依赖其中的 XianyuClient / mtop 签名
│   ├── auto_delivery.py         # 主程序
│   └── requirements-auto.txt    # 仅 requests + websockets
└── data/
    ├── session.json             # 闲鱼登录 Cookie（敏感，chmod 600）
    ├── delivery_links.json      # 链接库 + 商品映射 + enabled 开关
    ├── delivery_state.json      # 已处理订单去重（可空）
    └── delivery_log.jsonl       # 日志（可空）
```

`data/` 目录必须可写；`delivery_links.json` 里 `enabled` 为 `true` 时启动后会立即轮询。

## 2. 建虚拟环境 + 装依赖

```bash
cd /www/wwwroot/xianyu-auto
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r scripts/requirements-auto.txt
chmod 600 data/session.json
```

## 3. 宝塔「Python 项目」参数

| 项 | 值 |
|---|---|
| 项目路径 | `/www/wwwroot/xianyu-auto` |
| 启动方式 `stype` | `command` |
| 启动命令 | `{python_bin} -u {project_path}/scripts/auto_delivery.py --watch --interval 10` |
| 端口 | `0`（纯后台进程，不监听端口） |
| 是否外网映射 | 否 |
| 环境变量 | 无 |
| 依赖文件 | `scripts/requirements-auto.txt` |

`{python_bin}` 与 `{project_path}` 用面板的占位符替换；如果面板不支持占位符，直接写绝对路径，例如：

```bash
/www/wwwroot/xianyu-auto/.venv/bin/python -u /www/wwwroot/xianyu-auto/scripts/auto_delivery.py --watch --interval 10
```

## 4. 启动后验证

```bash
tail -f /www/wwwroot/xianyu-auto/data/delivery_log.jsonl
```

正常表现：

- 进程常驻，不监听端口；
- 有已付款、待发货订单时，日志出现 `"status": "sent"`；
- 没有链接的商品记录 `"status": "no_link"`，不会乱发；
- 同一 `orderId` 只发一次（`delivery_state.json` 去重）。

## 5. 常见问题

| 现象 | 处理 |
|---|---|
| 启动即退出 | 看面板应用日志；多为 `ModuleNotFoundError`（依赖没装到 venv）或 `data/session.json` 缺失 |
| 日志 `登录态无效` | Cookie 过期，重新在本地扫码登录，覆盖 `data/session.json` 后重启 |
| 一直 `no_link` | 商品标题与 `delivery_links.json` 不匹配；用 `--import-csv` 重新导入或手动补 `items` |
| 发送失败 | 看日志 error；常见为 WS 建会话超时、会话过期、网络出口被限制 |
| 同一订单重复发 | 检查 `delivery_state.json` 是否可写；不可写会导致去重失效 |

## 6. 安全与风控提醒

1. **`data/session.json` 等同于账号登录态**：只放在你信任的服务器，权限 600，不要提交 Git、不要放公开目录。
2. **服务器 IP 变化可能触发闲鱼风控**：登录态从家庭网络切到机房 IP，可能出现验证、掉线或限制。建议先小号测试，观察 1–2 天。
3. **不要部署网页工作台到公网**：工作台后端只监听 `127.0.0.1` 且无鉴权，暴露后任何人都能用你的账号发布/下架商品。确实需要远程管理时，用 Nginx Basic Auth + HTTPS + IP 白名单。
4. 自动发消息不等于平台发货，订单仍需人工处理发货；夸克链接可能失效，卖出前抽查。
