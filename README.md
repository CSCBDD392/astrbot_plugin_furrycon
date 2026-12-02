# 🐍 本插件要求 Python >= 3.10 ｜ AstrBot >= 4.13.0, < 5

# ⚠️ 装不上？先检查 Python 版本！Python 3.9 及以下无法运行 ⚠️

> [!CAUTION]
> ## 装不上先自查：Python 版本够不够？
>
> 本插件**要求 Python 3.10 或更高**。
>
> ```bash
> python --version
> ```
>
> 输出 `Python 3.10.x` / `3.11.x` / `3.12.x` / `3.13.x` 才可以。
> 低于 3.10 请先升级 Python，**这不是插件的 bug**。

> [!NOTE]
> **补充事实（避免误解）**：AstrBot **本体**要求 **Python >= 3.12**
> （见其 `pyproject.toml` 的 `requires-python`）。
> 也就是说，只要你能正常跑起 AstrBot（4.13+），Python 版本**天然满足**本插件要求。
>
> 本插件代码使用 `from __future__ import annotations`，
> 在 3.9 的语法层面其实可以解析；但**不保证运行时行为**，
> 且 AstrBot 自身在低版本 Python 上也无法运行。
>
> **结论：跑不起来优先检查 AstrBot 版本和 Python 版本，两者都要达标。**

---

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
> 依赖：`httpx`、`jinja2`、`playwright`（Pillow 由 AstrBot 自带）

### 兼容性

| 项 | 要求 |
| --- | --- |
| **Python** | **>= 3.10**（AstrBot 本体要求 >= 3.12，通常已满足） |
| **AstrBot** | **>= 4.13.0, < 5**（`metadata.yaml` 中已声明 `astrbot_version`） |
| 外部程序 | Chromium（由 `requirements.txt` 的 `playwright` 自动安装） |

> [!IMPORTANT]
> **AstrBot 本体不自带 Playwright**（官方 `requirements.txt` 只有 `pillow`）。
> 本插件的 `requirements.txt` 会声明依赖，AstrBot 安装插件时会自动 `pip install playwright`；
> 但**浏览器二进制需要额外装一次**：
> ```bash
> playwright install chromium
> ```
> Windows 源码部署若提示找不到 Chromium，执行上面的命令即可。
> Docker 部署建议用 `playwright install --with-deps chromium` 补齐系统依赖。

**为什么最低是 4.13.0？**
本插件用 `StarTools.get_data_dir()` 把数据存到 `data/plugin_data/`。
该接口的 `plugin_name` 参数签名从 **v4.13.0** 起才与现行版本一致（v4.16.0 复核相同）。
更低版本可能没有该参数或行为不同，会导致数据目录解析异常。

---

## 中国大陆网络：无法访问 GitHub 怎么办？

如果你在国内，安装或更新插件时经常遇到 **下载超时 / 连接失败 / 拉取仓库失败**，
可以配置 GitHub 加速。以下是 AstrBot 官方推荐的做法。

### 方式一：使用 AstrBot 的「GitHub 加速地址」（推荐，官方方案）

AstrBot 内置了代理配置项，设置后会作用于**插件市场、插件下载、AstrBot 升级**。

1. 用管理员账号登录 AstrBot **WebUI**
2. 进入 **设置 → 网络**
3. 找到 **GitHub 加速地址（GitHub Proxy）**
4. 填入加速服务地址，保存

加速地址示例（第三方公益服务，**可用性随时可能变化，失效请自行更换**）：

```text
https://gh-proxy.com
https://ghfast.top
```

> [!TIP]
> 这些是社区公益代理，**不是官方服务**，随时可能失效或限流。
> 如果失效，可以自己搭一个（下面方式二），只需 2 分钟。

### 方式二：自建加速服务（最稳，官方文档方案）

参考 AstrBot 官方文档 [自建 GitHub 加速服务](https://docs.astrbot.app/others/github-proxy.html)：

1. Fork [lxfight/astrbot2github](https://github.com/lxfight/astrbot2github)
2. 登录 [Deno Deploy](https://dash.deno.com/)，**New Project** → 选 GitHub 仓库
3. **Entrypoint 必须选 `deno_index.ts`**（关键步骤）
4. 部署完成后拿到形如 `https://<项目名>.deno.dev` 的地址
5. 把该地址填到 AstrBot **设置 → 网络 → GitHub 加速地址**

### 方式三：直接用 ZIP 安装（最省事）

如果网络实在不通，可以让能上网的人**下载 zip 后发给你**，然后在
**WebUI → 插件 → 从文件安装** 上传安装，完全绕过 GitHub。

### ⚠️ 重要提醒

**你浏览器能打开 GitHub，不代表 AstrBot 所在环境也能访问。**

- AstrBot 在 **服务器 / Docker / 另一台机器** 上运行时，
  要在**那台机器**上验证能否访问 `github.com`
- 浏览器能访问 ≠ Docker 容器能访问（容器可能有独立网络配置）
- 配置加速地址后，**务必重启 AstrBot 或重载插件** 才会生效

---

## 一、安装

### 方式 A：从文件安装（推荐）

1. WebUI → **插件** → **从文件安装**
2. 上传 `astrbot_plugin_furrycon.zip`
3. 启用插件，必要时重启一次 AstrBot

### 方式 B：手动部署

插件本体（**只读，不含任何用户数据**）：

```text
<AstrBot>/data/plugins/astrbot_plugin_furrycon/
├── main.py
├── metadata.yaml
├── requirements.txt
├── README.md
├── LICENSE
└── .gitignore
```

运行时数据（**由 AstrBot 统一管理**，不在插件目录内）：

```text
<AstrBot>/data/plugin_data/astrbot_plugin_furrycon/
├── countdown.png   # 生成的长图
└── countdown.time  # 生成时间戳
```

> 数据目录通过官方接口 `StarTools.get_data_dir("astrbot_plugin_furrycon")` 解析，
> 符合 AstrBot 插件规范：**升级或重装插件不会丢失已生成的缓存**，
> 也便于用户备份、迁移与审计。
>
> 从 v2.0.x 升级时，旧的 `<插件目录>/cache/` 会被**自动迁移**到新位置，无需手动处理。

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
| 缓存过期 + 多人同时发 | `asyncio.Lock` 排队，先到者生成，其余等它完成后直接读缓存（**全部拿到图**） |
| 网络失败，有旧缓存 | 发旧图 + 提示「网站暂时无法访问，已为您发送上次缓存的兽聚信息」 |
| 网络失败，无缓存 | 仅提示 |
| 数据源改版/解析失败 | 回复「获取失败，网站可能改版了，请联系管理员」 |
| 渲染超时 | 自动重建浏览器；有缓存则降级，无缓存提示「长图渲染超时了」 |
| 缓存目录不可写 | 提示「插件服务器出现本地故障」，并在日志指出目录路径 |

缓存图会用 **PNG 魔数**校验，发现脏数据自动清理重生成。

### 3.4 数据目录规范

运行时数据**不写在插件安装目录里**，而是通过官方接口放到 AstrBot 统一的数据目录：

```python
from astrbot.api.star import StarTools

data_dir = StarTools.get_data_dir("astrbot_plugin_furrycon")
# -> <AstrBot>/data/plugin_data/astrbot_plugin_furrycon
```

这样做的好处：

- **升级不丢数据**：插件目录在更新/重装时会被整体替换，缓存放在里面会一起被清掉；
- **便于迁移与审计**：用户数据集中在 `data/plugin_data/<插件名>/`，备份时一目了然；
- **符合插件市场审核要求**。

回退策略（保证插件在任何情况下都能加载）：
`StarTools.get_data_dir()` → `get_astrbot_data_path()/plugin_data/<插件名>` → 插件目录下 `cache/`。

**自动迁移**：从 v2.0.x 升级时，旧的 `<插件目录>/cache/` 里的文件会被搬到新目录，
搬完若旧目录为空则自动删除。

---

## 四、本地环境踩坑记录

以下都是开发与实测过程中真实遇到并已修复的问题，**换环境部署时最容易复现**，按影响排序。

### 坑 1：多人同时发指令，只有第一个能拿到图 ⚠️

**现象**：群里有 3 个人几乎同时发 `兽聚`，只有第一个收到长图，其他人收到「正在生成中」。

**原因**：早期为防缓存击穿，抢不到 `asyncio.Lock` 的请求直接返回失败提示。

**修复**：改为**排队等待**。后到的请求进入锁后做二次检查，发现缓存已就绪就直接返回。
实测 10 并发全部成功。

> 这是影响体验最大的一处，群聊场景很容易撞上。

### 坑 2：渲染卡死后，之后每次调用都卡

**现象**：某次渲染卡住 → 超时 → 之后再发 `兽聚` 一直失败。

**原因**：超时打断了渲染流程，但 page / 浏览器实例残留在异常状态，
下次复用同一个坏实例，于是次次卡死。

**修复**：
- 渲染拆成**分阶段独立超时**（启动 30s / 注入 40s / 截图 45s）；
- 任何超时或异常**强制销毁并重建 Chromium**；
- 复用前用 `browser.is_connected()` 探活。

### 坑 2.1：Node 进程泄漏导致 `TargetClosedError` ⚠️

**现象**：日志里出现

```
playwright._impl._errors.TargetClosedError:
  Target page, context or browser has been closed
  in initialize_playwright
```

之后发 `兽聚` 一直发不出图，`tasklist` 里堆着多个 `node.exe`。

**原因**（v2.0.0 的设计缺陷）：

```python
# 错误写法
self._playwright = await asyncio.wait_for(async_playwright().start(), timeout=30)
self._browser = await asyncio.wait_for(self._playwright.chromium.launch(), timeout=30)
```

当整条链路被外部超时打断、或任务被取消时：

1. `start()` 已经**拉起 node 子进程**，但 `await` 被取消 → **赋值不完成**，
   `self._playwright` 仍是 `None`，于是**拿不到对象也就无法 stop**；
2. 下一次调用会重新 `start()` 一个新 node，旧的**永远泄漏**；
3. 泄漏的子进程与旧事件循环的管道纠缠，后续 `initialize_playwright`
   握手失败 → `TargetClosedError`。

**修复**：

- 先保存管理器引用再 await，保证任何情况下都能拿到对象来清理：
  ```python
  pw_manager = async_playwright()
  self._playwright = await asyncio.wait_for(pw_manager.start(), timeout=...)
  ```
- 启动过程用 `except BaseException` 兜住（**包含 `CancelledError`**），
  一旦中断立刻 `_close_browser()` 回收子进程；
- `page.close()` 用 `asyncio.shield` 保护，避免任务处于取消态时清理动作被直接跳过。

> 教训：**任何 `await` 都可能被取消**。凡是"拉起外部进程"的操作，
> 都要保证「即使中途被取消，也能拿到句柄把进程收掉」。

**如何自查**：任务管理器里如果长期存在多个 `node.exe` 且体积接近 0，
基本就是 Playwright 泄漏。v2.1.1 起会自动回收。

### 坑 3：缓存写在插件安装目录，被插件市场审核打回 🔴

**现象**：提交到 AstrBot 插件市场后，自动安全检查不通过：

> 数据持久化路径不合规：插件将缓存目录设在自身安装目录下，
> 而不是 `data/plugin_data/astrbot_plugin_furrycon`，会影响用户数据迁移和审计。

**原因**：v2.0.x 用 `os.path.dirname(__file__)/cache` 存放缓存。
插件目录在**升级或重装插件时会被整体替换**，缓存放里面既会丢数据，也不符合规范。

**修复**：改用官方接口

```python
from astrbot.api.star import StarTools
data_dir = StarTools.get_data_dir("astrbot_plugin_furrycon")
# -> <AstrBot>/data/plugin_data/astrbot_plugin_furrycon
```

并加了**自动迁移**：升级后把旧 `<插件目录>/cache/` 里的文件搬到新位置，旧目录空了就删掉。
同时加了三级回退（`StarTools` → `get_astrbot_data_path()` → 插件目录），
保证任何环境下插件都能正常加载。

> 教训：**永远不要把用户数据写进插件安装目录**。插件目录属于"程序"，
> 随时可能被替换；用户数据应放在 `data/plugin_data/<插件名>/`。

### 坑 4：缓存目录不可写被误报成「网站挂了」

**现象**：Docker 挂载目录权限错误时，回复「网站暂时无法访问」。

**原因**：`OSError`（本地文件问题）原来被归到网络异常分支。

**修复**：`OSError` 单独捕获，提示「插件服务器出现本地故障，请联系管理员检查日志」，
日志里直接打印出不可写的目录路径。

### 坑 5：缩略图串行下载太慢

**现象**：23 张缩略图串行下载耗时 11~13 秒，叠加渲染后总耗时逼近超时。

**修复**：改为并发下载（`MAX_IMAGE_CONCURRENCY = 8`），降到约 6~7 秒。
对站点也更友好——并发度可控。

### 坑 6：Windows 中文显示成方块

**现象**：渲染出的长图中文变方块。

**原因**：容器/精简系统缺少中文字体。

**修复/建议**：模板已声明 `Microsoft YaHei` → `PingFang SC` → `Noto Sans SC` 回退链。
**Windows 桌面版自带微软雅黑，无此问题**；Linux / Docker 需装中文字体：

```bash
# Debian/Ubuntu
apt-get install -y fonts-noto-cjk
```

### 坑 7：Docker 里 Chromium 起不来

**原因**：缺少 Chromium 及其系统依赖。

**修复/建议**：

```bash
pip install playwright
playwright install --with-deps chromium
```

代码里已带 `--no-sandbox --disable-dev-shm-usage --disable-gpu`，适配容器环境。

### 坑 8：`metadata.yaml` 带 UTF-8 BOM 导致解析失败

**现象**：插件加载报 metadata 格式错误。

**原因**：Windows 下用 PowerShell `Set-Content`/`Out-File` 写文件会默认加 BOM。

**修复**：仓库已提供 `.gitattributes` 强制 LF，且 CI 无关。
手动改文件时请用 **UTF-8 无 BOM** 保存。

### 坑 9：`httpx` 版本过旧

`requirements.txt` 要求 `httpx>=0.27`。AstrBot 自带的是 0.28.1，通常无需处理；
若自行装过更老版本，可能出现 `Timeout` 参数不兼容。

---

## 五、常见问题

**Q：第一次发 `兽聚` 比较慢？**
首次需要下载 20 多张缩略图（并发约 6-7 秒）+ 启动 Chromium（1-2 秒）+ 渲染（约 5 秒），
正常 **13~18 秒**完成。之后 24 小时内都是直接发缓存，秒回。

**Q：一直提示「网站暂时无法访问」？**
1. 检查机器能否访问 `https://furryfurry.cn/countdown`
2. 看日志里 `[兽聚] 正在请求数据源` 之后是否报错
3. 可先执行 `兽聚 刷新` 观察日志

**Q：一直提示「网站可能改版了」？**
说明 `__NUXT_DATA__` 结构变了，需要调整 `EventParser.parse()`。
请把当时的页面 HTML 保存下来排查。

**Q：提示「长图渲染超时了（服务器繁忙）」？**
说明 Chromium 某一步卡住了。v2.0.1 起已做到：
- 每个渲染阶段**独立超时**并单独打日志；
- 超时后**自动销毁并重建浏览器**，不会污染后续调用；
- 缩略图**并发下载**，缩短前置耗时。

请把日志里 `[兽聚]` 开头的各行发出来，能直接定位卡在哪一步。

**Q：多人同时发指令会怎样？**
v2.0.2 起改为排队：先到的生成，其余等它完成后直接拿缓存图，**所有人都能收到**。

**Q：图片太长，想显示少一点？**
修改 `main.py` 顶部的 `MAX_EVENTS`（默认 40）。

**Q：想改缓存时长 / 渲染宽度 / 清晰度？**
分别修改 `CACHE_TTL_SECONDS`、`RENDER_WIDTH`、`device_scale_factor`。

**Q：Docker 部署后渲染失败？**
需要 Playwright 的 Chromium。AstrBot 官方镜像通常已包含；
若自行构建，执行 `playwright install chromium` 并补齐系统依赖。

---

## 六、可调常量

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

## 七、文件结构

| 文件 | 说明 |
| --- | --- |
| `main.py` | 主程序：`NuxtPayload` 载荷解码 / `EventParser` 解析 / `ViewBuilder` 视图构建 / `FurryConPlugin` 指令 |
| `metadata.yaml` | 插件元数据，`support_platforms` 仅声明 `aiocqhttp` |
| `requirements.txt` | 第三方依赖清单 |
| `README.md` | 本文档 |

---

## 八、免责声明

- 本项目为个人爱好开发的第三方插件，与 [Furry百科（furryfurry.cn）](https://furryfurry.cn) 及任何兽聚主办方均无从属关系。
- 兽聚数据的准确性、及时性以数据来源站点及各主办方公布为准，本插件不对信息误差负责。
- 插件会按需访问上述站点抓取公开数据，请合理控制使用频率（已内置 24 小时缓存）。
- 如数据来源站点方认为本项目存在不当之处，请联系删除。

---

## 许可证

本项目代码采用 MIT License，详见 `LICENSE`。
兽聚数据及活动图片的版权归原站点与各主办方所有，不在本许可证授权范围内。
