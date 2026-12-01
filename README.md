# 兽聚倒计时 · astrbot_plugin_furrycon

AstrBot 插件：群友发送 `兽聚`，Bot 抓取 [Furry百科 · 兽聚倒计时](https://furryfurry.cn/countdown) 的全部兽聚数据，
**本地渲染成一张「兽聚倒计时」长图**并发送到群聊。

长图内容包括：

- 顶部标题区：总数、最近一场还有几天、当天日期
- **「下一站 · NEXT」大图**：下一场兽聚的封面 + 倒计时天数
- **按月分组的全部兽聚列表**：缩略图、名称、日期、地区、倒计时天数（`进行中` 会高亮）

> [!IMPORTANT]
> **数据来源**：[Furry百科](https://furryfurry.cn) 的「兽聚倒计时」页面（`https://furryfurry.cn/countdown`），
> 图片来自其图片 CDN `img.furryfurry.cn`。
> 本插件仅做数据抓取与本地渲染展示，所有兽聚信息、图片版权归原站点及各主办方所有。
> 请勿用于商业用途，并遵守数据来源站点的使用条款；如需长期高频使用，建议先联系站点方取得许可。

> 支持平台：**仅 OneBot 11（aiocqhttp）**
> 依赖：`httpx`、`jinja2`、`playwright`（Chromium 由 AstrBot 已内置）

---

## 一、安装

### 方式 A：从文件安装（推荐）

1. WebUI → **插件** → **从文件安装**
2. 上传 `astrbot_plugin_furrycon.zip`
3. 启用插件，必要时重启一次 AstrBot

### 方式 B：手动部署

```text
<AstrBot>/data/plugins/astrbot_plugin_furrycon/
├── main.py
├── metadata.yaml
├── requirements.txt
├── README.md
└── cache/              # 运行时自动创建
    ├── countdown.png   # 生成的长图
    └── countdown.time  # 生成时间戳
```

---

## 二、指令

| 指令 | 权限 | 说明 |
| --- | --- | --- |
| `兽聚` | 所有人 | 发送兽聚倒计时长图。24 小时内直接发缓存的图，不重新生成 |
| `兽聚 刷新` | **仅管理员** | 忽略缓存，强制重新抓取并重新渲染 |

> 前缀跟随 AstrBot 全局配置，`/兽聚`、`\兽聚` 均可。
> 管理员判定使用 AstrBot 内置 `event.is_admin()`。

---

## 三、实现原理

### 3.1 数据来源

`https://furryfurry.cn/countdown` 是 Nuxt 3 服务端渲染页面，数据全部在
`<script id="__NUXT_DATA__">` 的 JSON 载荷里。相比抓 DOM，解析载荷更稳定。

Nuxt 3 载荷是一个**值池数组**：

- 对象/数组里的**整数**是对值池的索引；
- 索引指向**字符串**时直接取值，指向其它值时才继续解引用；
- 载荷存在**循环引用**，必须限制深度、按需取值，不能全量递归。

本插件用 `NuxtPayload` 类封装了三个方法：`scalar()` / `mapping()` / `sequence()`，
分别把节点解析为标量、字典、列表，并自动跳过 `["ShallowReactive", n]` 这类类型标记。

提取的字段：

| 字段 | 用途 |
| --- | --- |
| `title` / `organizerDisplayName` | 活动名 / 主办方 |
| `startDate` / `endDate` | 日期与倒计时天数 |
| `regionDisplay.label` | 地区标签，如 `上海 · 青浦` |
| `banner.urls.thumb_lg` | 封面缩略图 |

> 注意：载荷里的索引**每次请求都会变化**，所以代码全部按字段名查找，不硬编码索引。

### 3.2 渲染

用 **Playwright + Chromium** 打开整页 HTML 后 `full_page` 截图，所见即所得：

- 渲染宽度 560px，`device_scale_factor=2` → 实际输出 1120px 宽，群聊更清晰
- 缩略图与封面**预先下载并转成 data URI 内联**，避免渲染时外链加载失败导致空白
- 浏览器实例**懒加载**（首次渲染才启动），插件卸载时自动关闭，不留僵尸进程

### 3.3 缓存与降级

| 场景 | 行为 |
| --- | --- |
| 24 小时内 | 直接发缓存 PNG，不联网、不渲染 |
| 缓存过期 + 多人同时发 | `asyncio.Lock` + 双重检查，只生成一次（防击穿） |
| 网络失败，有旧缓存 | 发旧图 + 提示「网站暂时无法访问，已为您发送上次缓存的兽聚信息」 |
| 网络失败，无缓存 | 仅提示 |
| 数据源改版/解析失败 | 回复「获取失败，网站可能改版了，请联系管理员」 |
| 生成超时（60s） | 有缓存则降级，无缓存则提示 |

缓存图会用 **PNG 魔数**校验，发现脏数据自动清理重生成。

---

## 四、常见问题

**Q：第一次发 `兽聚` 比较慢？**
首次需要启动 Chromium（约 3-5 秒）+ 下载 20 多张缩略图 + 渲染，通常 10-15 秒完成。
之后 24 小时内都是直接发缓存，秒回。

**Q：一直提示「网站暂时无法访问」？**
1. 检查机器能否访问 `https://furryfurry.cn/countdown`
2. 看日志里 `[兽聚] 正在请求数据源` 之后是否报错
3. 可先执行 `兽聚 刷新` 观察日志

**Q：一直提示「网站可能改版了」？**
说明 `__NUXT_DATA__` 结构变了，需要调整 `EventParser.parse()`。
请把当时的页面 HTML 保存下来排查。

**Q：提示「长图渲染超时了（服务器繁忙）」，或日志里看到「渲染阶段超时」？**
说明 Chromium 某一步卡住了。v2.0.1 起已做到：
- 每个渲染阶段（启动浏览器 / 注入 HTML / 截图）**独立超时**并单独打日志；
- 超时后**自动销毁并重建浏览器**，不会污染后续调用；
- 缩略图改为**并发下载**（并发度 8），大幅缩短前置耗时。

请把日志里 `[兽聚]` 开头的各行发出来，能直接定位卡在哪一步。

**Q：第一次发 `兽聚` 很久没反应？**
首次要下载 20 多张缩略图 + 启动 Chromium + 渲染，正常约 **15 秒**。
之后 24 小时内直接发缓存图，秒回。

**Q：图片太长，想显示少一点？**
修改 `main.py` 顶部的 `MAX_EVENTS`（默认 40）。

**Q：想改缓存时长 / 渲染宽度 / 清晰度？**
分别修改 `CACHE_TTL_SECONDS`、`RENDER_WIDTH`、`device_scale_factor`。

**Q：Docker 部署后渲染失败？**
需要 Playwright 的 Chromium。AstrBot 官方镜像通常已包含；
若自行构建，执行 `playwright install chromium` 并补齐系统依赖。

---

## 五、可调常量

均位于 `main.py` 顶部：

| 常量 | 默认值 | 说明 |
| --- | --- | --- |
| `SOURCE_URL` | `https://furryfurry.cn/countdown` | 数据源 |
| `IMAGE_BASE` | `https://img.furryfurry.cn` | 图片 CDN |
| `CACHE_TTL_SECONDS` | `86400` | 缓存有效期 |
| `HTTP_TIMEOUT` | 连接 10s / 读取 25s | 网络超时 |
| `MAX_EVENTS` | `40` | 列表最多显示场次 |
| `RENDER_WIDTH` | `560` | 渲染 CSS 宽度（输出为其 2 倍） |
| `MAX_IMAGE_CONCURRENCY` | `8` | 缩略图并发下载数 |
| `BROWSER_START_TIMEOUT` | `30` | 启动 Chromium 超时（秒） |
| `PAGE_TIMEOUT` | `40` | 注入 HTML 超时（秒） |
| `SCREENSHOT_TIMEOUT` | `45` | 截图超时（秒） |
| `TZ` | `UTC+8` | 倒计时计算时区 |

---

## 六、文件结构

| 文件 | 说明 |
| --- | --- |
| `main.py` | 主程序：`NuxtPayload` 载荷解码 / `EventParser` 解析 / `ViewBuilder` 视图构建 / `FurryConPlugin` 指令 |
| `metadata.yaml` | 插件元数据，`support_platforms` 仅声明 `aiocqhttp` |
| `requirements.txt` | 第三方依赖清单 |
| `README.md` | 本文档 |

---

## 七、免责声明

- 本项目为个人爱好开发的第三方插件，与 [Furry百科（furryfurry.cn）](https://furryfurry.cn) 及任何兽聚主办方均无从属关系。
- 兽聚数据的准确性、及时性以数据来源站点及各主办方公布为准，本插件不对信息误差负责。
- 插件会按需访问上述站点抓取公开数据，请合理控制使用频率（已内置 24 小时缓存）。
- 如数据来源站点方认为本项目存在不当之处，请联系删除。

---

## 许可证

本项目代码采用 MIT License，详见 `LICENSE`。
兽聚数据及活动图片的版权归原站点与各主办方所有，不在本许可证授权范围内。
