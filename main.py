"""AstrBot 插件：兽聚倒计时长图。

群友发送「兽聚」时，插件抓取 https://furryfurry.cn/countdown 的全部兽聚数据，
渲染成一张「兽聚倒计时」长图并发送到群聊：
顶部是「下一站 NEXT」大图 + 倒计时天数，下方按月份分组列出所有兽聚。

设计要点：
1. 纯异步：HTTP 全部走 httpx.AsyncClient；
2. 数据源：解析 Nuxt 3 的 __NUXT_DATA__ 载荷（比抓 DOM 稳定）；
3. 本地渲染：用 Playwright 截图整页 HTML，所见即所得；
4. 24 小时本地缓存 + asyncio.Lock 防击穿；
5. 网络失败时降级使用旧缓存；
6. 管理员指令「兽聚 刷新」强制重新生成。
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from jinja2 import Environment

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools, register

# ---------------------------------------------------------------------------
# 常量配置
# ---------------------------------------------------------------------------

# 插件名，用于确定 plugin_data 下的数据目录
PLUGIN_NAME = "astrbot_plugin_furrycon"

# 数据来源：furryfurry 兽聚倒计时页（Nuxt 3 SSR）
SOURCE_URL = "https://furryfurry.cn/countdown"
# 图片 CDN
IMAGE_BASE = "https://img.furryfurry.cn"

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://furryfurry.cn/",
}

HTTP_TIMEOUT = httpx.Timeout(25.0, connect=10.0)

# 缓存有效期：24 小时
CACHE_TTL_SECONDS = 24 * 60 * 60
CACHE_IMAGE_NAME = "countdown.png"
CACHE_TIME_NAME = "countdown.time"

# 时区：所有「还有几天」按北京时间计算
TZ = timezone(timedelta(hours=8))

# 列表最多显示多少场（太多会导致图片过长）
MAX_EVENTS = 40
# 渲染宽度（px）
RENDER_WIDTH = 560
# 分阶段超时（秒）：任何单一阶段卡死都能被及时发现并重置浏览器
BROWSER_START_TIMEOUT = 30
PAGE_TIMEOUT = 40
SCREENSHOT_TIMEOUT = 45
# 缩略图并发下载数量
MAX_IMAGE_CONCURRENCY = 8

MSG_PARSE_FAILED = "获取失败，网站可能改版了，请联系管理员"
MSG_NETWORK_DOWN = "网站暂时无法访问，已为您发送上次缓存的兽聚信息"
MSG_NETWORK_DOWN_NO_CACHE = "网站暂时无法访问，且本地暂无缓存，请稍后再试"
MSG_RENDER_TIMEOUT = "长图渲染超时了（服务器繁忙），请稍后再试"
MSG_RENDER_FAILED = "长图渲染失败，请把日志发给管理员排查"
MSG_SERVER_ERROR = "插件服务器出现本地故障，请联系管理员检查日志"
MSG_ADMIN_ONLY = "该操作仅限管理员使用哦"

# 星期
WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


# ---------------------------------------------------------------------------
# 长图 HTML 模板
# ---------------------------------------------------------------------------

HTML_TEMPLATE = """
<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 560px; background: #fdf3e3;
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  /* 顶部标题区 */
  .head { background: linear-gradient(135deg, #ffe8c4 0%, #ffc978 100%);
          padding: 22px 24px 20px; position: relative; }
  .head h1 { font-size: 30px; color: #6d3600; letter-spacing: 2px; }
  .head .sub { margin-top: 8px; font-size: 13px; color: #96601a; }
  .head .stamp { position: absolute; right: 22px; top: 22px; text-align: center;
                 background: #fff; border-radius: 50%; width: 62px; height: 62px;
                 box-shadow: 0 2px 6px rgba(0,0,0,.1); }
  .head .stamp .y { font-size: 10px; color: #b8860b; padding-top: 10px; }
  .head .stamp .d { font-size: 14px; font-weight: bold; color: #e8850c; }

  /* 下一站大图 */
  .hero { margin: 0 16px; border-radius: 14px; overflow: hidden;
          background: #fff; box-shadow: 0 3px 10px rgba(180,120,40,.18);
          position: relative; }
  .hero-img-wrap { position: relative; height: 230px; background: #f5e6cf; }
  .hero-img { width: 100%; height: 230px; object-fit: cover; display: block; }
  .hero-badge { position: absolute; left: 12px; top: 12px;
                background: rgba(0,0,0,.6); color: #ffd479; font-size: 12px;
                font-weight: bold; padding: 4px 10px; border-radius: 20px; }
  .hero-body { display: flex; align-items: center; justify-content: space-between;
               padding: 14px 16px; }
  .hero-body .t { font-size: 19px; font-weight: bold; color: #333; }
  .hero-body .m { font-size: 12px; color: #999; margin-top: 6px; }
  .hero-body .d { text-align: center; }
  .hero-body .d .n { font-size: 44px; font-weight: bold; color: #ff8f00;
                     line-height: 1; }
  .hero-body .d .u { font-size: 12px; color: #b07020; margin-top: 2px; }

  /* 月份分组列表 */
  .list { padding: 6px 16px 22px; }
  .month { font-size: 14px; color: #b26a00; font-weight: bold;
           margin: 16px 0 8px 4px; }
  .month .cnt { color: #c9a26a; font-weight: normal; margin-left: 6px;
                font-size: 12px; }
  .card { display: flex; align-items: center; background: #fff;
          border-radius: 12px; padding: 8px; margin: 8px 0;
          box-shadow: 0 1px 3px rgba(0,0,0,.07); }
  .card .thumb { width: 74px; height: 52px; border-radius: 8px;
                 object-fit: cover; flex-shrink: 0; background: #f0e6d6; }
  .card .info { flex: 1; padding: 0 10px; min-width: 0; }
  .card .title { font-size: 15px; font-weight: bold; color: #333;
                 white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .card .sub { font-size: 11px; color: #999; margin-top: 4px;
               white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .card .sub .rg { color: #e07b00; }
  .card .days { width: 50px; text-align: center; flex-shrink: 0;
                color: #ff8f00; font-weight: bold; }
  .card .days .n { font-size: 20px; line-height: 1.1; }
  .card .days .u { font-size: 10px; color: #b0a090; font-weight: normal; }
  .card.today { border: 1.5px solid #ffb74d; }
  .card.today .days .n { font-size: 15px; color: #e65100; }

  .foot { text-align: center; font-size: 11px; color: #b8a184;
          padding: 0 16px 20px; line-height: 1.7; }
</style></head>
<body>
  <div class="head">
    <h1>兽聚倒计时</h1>
    <div class="sub">接下来 {{ total }} 场兽聚{% if first_days is not none %}，最近一场还有 {{ first_days }} 天{% endif %}</div>
    <div class="stamp">
      <div class="y">{{ today_year }}</div>
      <div class="d">{{ today_md }}</div>
    </div>
  </div>

  {% if hero %}
  <div class="hero">
    <div class="hero-img-wrap">
      {% if hero.image %}<img class="hero-img" src="{{ hero.image }}" />{% endif %}
      <div class="hero-badge">下一站 · NEXT</div>
    </div>
    <div class="hero-body">
      <div>
        <div class="t">{{ hero.title }}</div>
        <div class="m">{{ hero.subtitle }}</div>
      </div>
      <div class="d">
        <div class="n">{{ hero.days }}</div>
        <div class="u">天后</div>
      </div>
    </div>
  </div>
  {% endif %}

  <div class="list">
  {% for group in groups %}
    <div class="month">● {{ group.month }}<span class="cnt">{{ group.count }}</span></div>
    {% for it in group["items"] %}
    <div class="card{% if it.is_today %} today{% endif %}">
      {% if it.thumb %}<img class="thumb" src="{{ it.thumb }}" />{% endif %}
      <div class="info">
        <div class="title">{{ it.title }}</div>
        <div class="sub">{{ it.date_text }} <span class="rg">{{ it.region }}</span></div>
      </div>
      <div class="days">
        <div class="n">{{ it.days }}</div>
        <div class="u">天后</div>
      </div>
    </div>
    {% endfor %}
  {% endfor %}
  </div>

  <div class="foot">
    数据来源 furryfurry.cn · 生成于 {{ generated_at }} · 以主办方公布为准
  </div>
</body></html>
"""


# ---------------------------------------------------------------------------
# 数据解析
# ---------------------------------------------------------------------------


class NuxtPayload:
    """Nuxt 3 ``__NUXT_DATA__`` 载荷解码器。

    payload 是一个「值池」列表：对象/数组里的整数是对值池的索引；
    索引指向字符串时直接取值，指向其它值时才继续解引用。
    这里只按需取值，不做全量递归，避免循环引用。
    """

    RESERVED_TAGS = (
        "ShallowReactive",
        "Reactive",
        "ShallowRef",
        "Ref",
        "EmptyRef",
        "Object",
        "Date",
        "URL",
    )

    def __init__(self, flat: list):
        self.flat = flat

    def scalar(self, node) -> object:
        """把索引解引用成标量（字符串/数字/布尔/None）。"""
        seen: set[int] = set()
        for _ in range(8):
            if node is None or isinstance(node, (bool, str, float)):
                return node
            if isinstance(node, int):
                if not (0 <= node < len(self.flat)) or node in seen:
                    return None
                seen.add(node)
                node = self.flat[node]
                continue
            return None
        return None

    def mapping(self, node) -> dict:
        """把索引解引用成 dict，自动跳过类型标记数组。"""
        for _ in range(8):
            if isinstance(node, dict):
                return node
            if isinstance(node, list):
                if len(node) == 2 and node[0] in self.RESERVED_TAGS:
                    node = node[1]
                    continue
                return {}
            if isinstance(node, int) and 0 <= node < len(self.flat):
                node = self.flat[node]
                continue
            return {}
        return {}

    def sequence(self, node) -> list:
        """把索引解引用成 list。"""
        for _ in range(8):
            if isinstance(node, list):
                if len(node) == 2 and node[0] in self.RESERVED_TAGS:
                    node = node[1]
                    continue
                return node
            if isinstance(node, int) and 0 <= node < len(self.flat):
                node = self.flat[node]
                continue
            return []
        return []


class EventParser:
    """从倒计时页 HTML 中解析出全部兽聚数据。"""

    @staticmethod
    def parse(html: str) -> list[dict]:
        """返回按开始时间排序的活动列表；解析失败抛 ValueError。"""
        match = re.search(
            r'id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.S
        )
        if not match:
            raise ValueError("页面中未找到 __NUXT_DATA__ 载荷，站点结构可能已变更")

        try:
            flat = json.loads(match.group(1), strict=False)
        except json.JSONDecodeError as exc:
            raise ValueError(f"载荷 JSON 解析失败：{exc}") from exc
        if not isinstance(flat, list) or not flat:
            raise ValueError("载荷格式异常")

        payload = NuxtPayload(flat)

        # 找到包含 events-... 键的根对象
        events_key = None
        for item in flat[:50]:
            if isinstance(item, dict):
                for key in item:
                    if isinstance(key, str) and key.startswith("events-"):
                        events_key = key
                        page_obj = item
                        break
                if events_key:
                    break
        if not events_key:
            raise ValueError("载荷中未找到活动列表字段")

        # 该对象里的 items 可能就是数组本身，也可能是索引
        raw_items = page_obj[events_key]
        item_nodes = payload.sequence(payload.mapping(raw_items).get("items"))
        if not item_nodes:
            item_nodes = payload.sequence(raw_items)
        if not item_nodes:
            raise ValueError("活动列表为空")

        events: list[dict] = []
        for node in item_nodes:
            rec = payload.mapping(node)
            if not rec:
                continue
            title = payload.scalar(rec.get("title")) or ""
            start_raw = payload.scalar(rec.get("startDate"))
            if not start_raw:
                continue
            try:
                start_dt = datetime.fromisoformat(str(start_raw)).astimezone(TZ)
            except ValueError:
                continue
            end_raw = payload.scalar(rec.get("endDate"))
            try:
                end_dt = (
                    datetime.fromisoformat(str(end_raw)).astimezone(TZ)
                    if end_raw
                    else start_dt
                )
            except ValueError:
                end_dt = start_dt

            region_obj = payload.mapping(rec.get("regionDisplay"))
            region = (
                payload.scalar(region_obj.get("label"))
                or " · ".join(
                    str(x)
                    for x in (
                        payload.scalar(region_obj.get("province")),
                        payload.scalar(region_obj.get("city")),
                    )
                    if x
                )
            )
            organizer = payload.scalar(rec.get("organizerDisplayName")) or ""

            # 封面图：优先缩略图，其次原图
            banner = payload.mapping(rec.get("banner"))
            urls = payload.mapping(banner.get("urls"))
            image = (
                payload.scalar(urls.get("thumb_lg"))
                or payload.scalar(urls.get("full"))
                or payload.scalar(banner.get("url"))
                or ""
            )

            events.append(
                {
                    "title": str(title).strip(),
                    "organizer": str(organizer).strip(),
                    "start": start_dt,
                    "end": end_dt,
                    "region": str(region or "").strip(),
                    "image": EventParser._absolute_image(str(image)),
                }
            )

        if not events:
            raise ValueError("未能解析出任何有效活动")

        events.sort(key=lambda e: (e["start"], e["title"]))
        return events

    @staticmethod
    def _absolute_image(path: str) -> str:
        """把相对图片路径补全为绝对 URL。"""
        if not path:
            return ""
        if path.startswith("http"):
            return path
        if path.startswith("//"):
            return "https:" + path
        return IMAGE_BASE + path


# ---------------------------------------------------------------------------
# 视图模型（模板数据）
# ---------------------------------------------------------------------------


class ViewBuilder:
    """把活动列表转换成模板渲染所需的数据。"""

    @staticmethod
    def _days_left(start: datetime, today: date) -> int:
        return (start.date() - today).days

    @staticmethod
    def _date_text(ev: dict) -> str:
        """生成 '12/06 周日' 或 '12/18 周五 - 12/20 周日' 形式的日期文案。"""
        s: datetime = ev["start"]
        e: datetime = ev["end"]
        if s.date() == e.date():
            return f"{s:%m/%d} {WEEKDAY_CN[s.weekday()]}"
        if s.year == e.year:
            return (
                f"{s:%m/%d} {WEEKDAY_CN[s.weekday()]}"
                f" - {e:%m/%d} {WEEKDAY_CN[e.weekday()]}"
            )
        return (
            f"{s:%Y/%m/%d} {WEEKDAY_CN[s.weekday()]}"
            f" - {e:%Y/%m/%d} {WEEKDAY_CN[e.weekday()]}"
        )

    @classmethod
    def build(cls, events: list[dict], today: date) -> dict:
        now = datetime.now(TZ)

        # 只保留「今天及以后结束」的活动
        upcoming = [ev for ev in events if ev["end"].date() >= today]
        upcoming = upcoming[:MAX_EVENTS]

        # 按月份分组（保持时间顺序）
        groups: list[dict] = []
        by_month: dict[tuple[int, int], list[dict]] = {}
        for ev in upcoming:
            key = (ev["start"].year, ev["start"].month)
            by_month.setdefault(key, []).append(ev)

        for (year, month), evs in by_month.items():
            items = []
            for ev in evs:
                days = cls._days_left(ev["start"], today)
                in_progress = days <= 0 <= cls._days_left(ev["end"], today)
                items.append(
                    {
                        "title": ev["title"] or ev["organizer"],
                        "date_text": cls._date_text(ev),
                        "region": ev["region"],
                        "days": "进行中" if in_progress else days,
                        "is_today": in_progress,
                        "thumb": ev["image"],
                    }
                )
            label = "本月" if (year, month) == (today.year, today.month) else ""
            if label:
                month_text = f"{label} {year} · {len(items)} 场"
            else:
                month_text = f"{month}月 {year} · {len(items)} 场"
            groups.append(
                {
                    "month": month_text,
                    "count": "",
                    "items": items,
                }
            )

        first = upcoming[0] if upcoming else None
        hero = None
        if first is not None:
            days = cls._days_left(first["start"], today)
            subtitle_parts = [cls._date_text(first)]
            if first["region"]:
                subtitle_parts.append(first["region"])
            if first["organizer"]:
                subtitle_parts.append(first["organizer"])
            hero = {
                "title": first["title"] or first["organizer"],
                "subtitle": " · ".join(subtitle_parts),
                "days": "进行中" if days <= 0 else days,
                "image": first["image"],
            }

        return {
            "total": len(upcoming),
            "first_days": cls._days_left(first["start"], today) if first else None,
            "groups": groups,
            "hero": hero,
            "today_year": f"{today.year}",
            "today_md": f"{today:%m.%d}",
            "generated_at": f"{now:%Y-%m-%d %H:%M}",
        }


# ---------------------------------------------------------------------------
# 插件主体
# ---------------------------------------------------------------------------


@register(
    "astrbot_plugin_furrycon",
    "furrycon_author",
    "生成兽聚倒计时长图：下一站海报 + 按月分组全部兽聚",
    "v2.1.1",
)
class FurryConPlugin(Star):
    """兽聚倒计时长图插件。"""

    def __init__(self, context: Context):
        super().__init__(context)

        self.plugin_dir = os.path.dirname(os.path.abspath(__file__))
        # 数据目录必须放在 AstrBot 统一的 plugin_data 下，
        # 而不是插件安装目录——后者在升级/重装插件时会被整体替换，
        # 也不利于用户数据迁移与审计。
        self.cache_dir = self._resolve_data_dir()
        self.cache_image_path = os.path.join(self.cache_dir, CACHE_IMAGE_NAME)
        self.cache_time_path = os.path.join(self.cache_dir, CACHE_TIME_NAME)

        # 防击穿锁
        self._lock = asyncio.Lock()
        # Playwright 懒加载（首次渲染时初始化，避免拖慢插件加载）
        self._playwright = None
        self._browser = None

        self._env = Environment(autoescape=True)

    def _resolve_data_dir(self) -> str:
        """解析插件数据目录，并把旧版本的缓存迁移过来。

        优先使用 AstrBot 官方接口 ``StarTools.get_data_dir(插件名)``，
        结果是 ``<AstrBot>/data/plugin_data/astrbot_plugin_furrycon``。
        这样缓存不会写进插件安装目录：升级/重装插件不会丢数据，
        也便于用户统一迁移与审计。

        兼容处理：v2.0.x 及更早版本把缓存写在 ``<插件目录>/cache``，
        这里会自动把旧缓存搬到新位置。
        """
        try:
            data_dir = StarTools.get_data_dir(PLUGIN_NAME)
            cache_dir = str(data_dir)
        except Exception as exc:  # noqa: BLE001
            # StarTools 未初始化等异常不应导致插件无法加载，
            # 回退到官方约定的 plugin_data 相对路径
            logger.warning(
                f"[兽聚] StarTools.get_data_dir 不可用（{type(exc).__name__}: {exc}），"
                f"回退到 data/plugin_data/{PLUGIN_NAME}"
            )
            try:
                from astrbot.core.utils.astrbot_path import get_astrbot_data_path

                cache_dir = os.path.join(
                    str(get_astrbot_data_path()), "plugin_data", PLUGIN_NAME
                )
            except Exception:  # noqa: BLE001
                # 最后兜底：插件目录下的 cache（仅极端情况下使用）
                cache_dir = os.path.join(self.plugin_dir, "cache")

        try:
            os.makedirs(cache_dir, exist_ok=True)
        except OSError as exc:
            logger.error(f"[兽聚] 创建数据目录失败：{cache_dir}，原因：{exc}")

        self._migrate_legacy_cache(cache_dir)
        return cache_dir

    def _migrate_legacy_cache(self, new_dir: str) -> None:
        """把旧版本写在插件安装目录下的缓存迁移到新的数据目录。"""
        legacy_dir = os.path.join(self.plugin_dir, "cache")
        if os.path.normcase(os.path.abspath(legacy_dir)) == os.path.normcase(
            os.path.abspath(new_dir)
        ):
            return
        if not os.path.isdir(legacy_dir):
            return

        moved = 0
        for name in (CACHE_IMAGE_NAME, CACHE_TIME_NAME):
            src = os.path.join(legacy_dir, name)
            dst = os.path.join(new_dir, name)
            # 新位置已有数据时不覆盖，直接跳过
            if not os.path.isfile(src) or os.path.exists(dst):
                continue
            try:
                shutil.move(src, dst)
                moved += 1
            except OSError as exc:
                logger.warning(f"[兽聚] 迁移旧缓存失败（{name}）：{exc}")

        if moved:
            logger.info(
                f"[兽聚] 已将 {moved} 个旧缓存文件从插件目录迁移到 {new_dir}"
            )
        # 旧目录空了就顺手删掉，保持插件目录干净
        try:
            if not os.listdir(legacy_dir):
                os.rmdir(legacy_dir)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------

    async def initialize(self):
        logger.info(f"[兽聚] 插件已加载，缓存目录：{self.cache_dir}")

    async def terminate(self):
        """释放浏览器资源，避免残留进程。"""
        await self._close_browser()
        logger.info("[兽聚] 插件已卸载")

    # ------------------------------------------------------------------
    # 缓存
    # ------------------------------------------------------------------

    def _read_cache_time(self) -> Optional[float]:
        if not os.path.isfile(self.cache_time_path):
            return None
        try:
            with open(self.cache_time_path, "r", encoding="utf-8") as fp:
                return float(fp.read().strip())
        except (OSError, ValueError):
            return None

    def _write_cache_time(self, ts: float) -> None:
        os.makedirs(self.cache_dir, exist_ok=True)
        with open(self.cache_time_path, "w", encoding="utf-8") as fp:
            fp.write(str(ts))

    def _has_cache_image(self) -> bool:
        """是否存在有效缓存图（用 PNG 魔数校验，防止缓存脏数据）。"""
        if not os.path.isfile(self.cache_image_path):
            return False
        try:
            with open(self.cache_image_path, "rb") as fp:
                head = fp.read(8)
        except OSError:
            return False
        if head != b"\x89PNG\r\n\x1a\n":
            logger.warning("[兽聚] 缓存图无效，已清理")
            try:
                os.remove(self.cache_image_path)
            except OSError:
                pass
            return False
        return True

    def _is_cache_fresh(self) -> bool:
        cached_at = self._read_cache_time()
        if cached_at is None:
            return False
        return (time.time() - cached_at) < CACHE_TTL_SECONDS

    def _save_cache(self, content: bytes) -> None:
        """原子写入缓存，避免并发读到半截文件。"""
        os.makedirs(self.cache_dir, exist_ok=True)
        tmp = self.cache_image_path + ".tmp"
        with open(tmp, "wb") as fp:
            fp.write(content)
        os.replace(tmp, self.cache_image_path)
        self._write_cache_time(time.time())

    # ------------------------------------------------------------------
    # 数据抓取
    # ------------------------------------------------------------------

    async def _fetch_events(self) -> list[dict]:
        """抓取并解析所有兽聚数据。"""
        logger.info(f"[兽聚] 正在请求数据源：{SOURCE_URL}")
        async with httpx.AsyncClient(
            headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT, follow_redirects=True
        ) as client:
            resp = await client.get(SOURCE_URL)
            resp.raise_for_status()
            logger.info(f"[兽聚] 数据源请求成功，状态码：{resp.status_code}")

        events = EventParser.parse(resp.text)
        logger.info(f"[兽聚] 解析成功，共 {len(events)} 场兽聚")
        return events

    # ------------------------------------------------------------------
    # 图片内联
    # ------------------------------------------------------------------

    async def _fetch_image_data_uri(self, client: httpx.AsyncClient, url: str) -> str:
        """下载图片并转成 data URI，避免渲染时因外链加载失败而空白。"""
        if not url:
            return ""
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            raw = resp.content
            ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0]
            if not raw or not ctype.startswith("image/"):
                return ""
            encoded = base64.b64encode(raw).decode("ascii")
            return f"data:{ctype};base64,{encoded}"
        except (httpx.HTTPError, OSError) as exc:
            logger.warning(f"[兽聚] 图片下载失败（忽略）：{url} - {exc}")
            return ""

    async def _inline_images(self, view: dict, events: list[dict]) -> None:
        """把模板里用到的图片全部内联为 data URI。"""
        # 与 view 中活动顺序对应：upcoming 前 MAX_EVENTS 个
        today = datetime.now(TZ).date()
        upcoming = [ev for ev in events if ev["end"].date() >= today][:MAX_EVENTS]
        url_map = {ev["title"] or ev["organizer"]: ev["image"] for ev in upcoming}

        async with httpx.AsyncClient(
            headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT, follow_redirects=True
        ) as client:
            # 并发下载：23 张缩略图串行下载在网络慢时可能耗时十几秒，
            # 这里用信号量控制并发度，兼顾速度与对站点的压力
            sem = asyncio.Semaphore(MAX_IMAGE_CONCURRENCY)

            async def fetch_one(key_url: str) -> str:
                async with sem:
                    return await self._fetch_image_data_uri(client, key_url)

            tasks: dict[str, asyncio.Task] = {}
            for group in view["groups"]:
                for item in group["items"]:
                    src = url_map.get(item["title"], "")
                    if item["title"] not in tasks:
                        tasks[item["title"]] = asyncio.create_task(fetch_one(src))
            hero_task = None
            if view["hero"]:
                hero_task = asyncio.create_task(
                    fetch_one(view["hero"].get("image", ""))
                )

            results = await asyncio.gather(*tasks.values(), return_exceptions=True)
            resolved = {}
            for title, res in zip(tasks.keys(), results):
                resolved[title] = res if isinstance(res, str) else ""

            for group in view["groups"]:
                for item in group["items"]:
                    item["thumb"] = resolved.get(item["title"], "")
            if view["hero"] and hero_task is not None:
                hero_res = await hero_task
                view["hero"]["image"] = hero_res if isinstance(hero_res, str) else ""

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------

    async def _ensure_browser(self):
        """懒加载 Playwright 与 Chromium（带超时与失败重试）。"""
        if self._browser is not None:
            # 检查浏览器是否仍存活，避免复用已崩溃的实例
            try:
                if self._browser.is_connected():
                    return self._browser
            except Exception:  # noqa: BLE001
                pass
            logger.warning("[兽聚] 检测到浏览器已断开，正在重启")
            await self._close_browser()

        from playwright.async_api import async_playwright

        t0 = time.time()
        logger.info("[兽聚] 正在启动 Chromium ...")
        try:
            # 先拿到 playwright 管理器再等待启动完成。
            # 注意：不能直接 `self._playwright = await wait_for(start())`，
            # 因为 start() 被取消时赋值不会完成，拿不到对象就没法 stop，
            # 会留下孤儿 node 进程（实测会导致后续 initialize_playwright 报
            # TargetClosedError）。这里先保存对象引用，保证任何情况下都能清理。
            pw_manager = async_playwright()
            self._playwright = await asyncio.wait_for(
                pw_manager.start(), timeout=BROWSER_START_TIMEOUT
            )
            self._browser = await asyncio.wait_for(
                self._playwright.chromium.launch(
                    args=[
                        "--no-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--disable-extensions",
                        "--no-first-run",
                    ]
                ),
                timeout=BROWSER_START_TIMEOUT,
            )
        except BaseException:
            # 启动过程中任何异常/取消（含 CancelledError），
            # 都必须把已经拉起来的 node 子进程收掉，否则会泄漏
            logger.warning("[兽聚] Chromium 启动中断，正在回收残留资源")
            await self._close_browser()
            raise

        logger.info(f"[兽聚] Chromium 启动完成，耗时 {time.time() - t0:.1f}s")
        return self._browser

    async def _close_browser(self) -> None:
        """安全关闭浏览器与 Playwright（失败也不抛异常）。"""
        if self._browser is not None:
            try:
                await asyncio.wait_for(self._browser.close(), timeout=15)
            except Exception:  # noqa: BLE001
                pass
            self._browser = None
        if self._playwright is not None:
            try:
                await asyncio.wait_for(self._playwright.stop(), timeout=15)
            except Exception:  # noqa: BLE001
                pass
            self._playwright = None

    async def _render(self, view: dict) -> bytes:
        """把视图数据渲染成 PNG 字节流。

        每个阶段都单独计时并打日志，一旦卡住能立刻从日志定位；
        每个阶段都有独立超时，避免整体挂死。
        """
        t0 = time.time()
        html = self._env.from_string(HTML_TEMPLATE).render(**view)
        logger.info(f"[兽聚] 模板渲染完成，HTML {len(html)} 字符")

        browser = await self._ensure_browser()
        t1 = time.time()
        page = await asyncio.wait_for(
            browser.new_page(
                viewport={"width": RENDER_WIDTH, "height": 900},
                device_scale_factor=2,  # 2 倍图，群聊里更清晰
            ),
            timeout=PAGE_TIMEOUT,
        )
        logger.info(f"[兽聚] 页面创建完成，耗时 {time.time() - t1:.1f}s")

        try:
            t2 = time.time()
            await asyncio.wait_for(
                page.set_content(html, wait_until="load"), timeout=PAGE_TIMEOUT
            )
            logger.info(f"[兽聚] HTML 注入完成，耗时 {time.time() - t2:.1f}s")

            # 等图片解码完成（字体与 data URI 图片基本瞬时）
            t2 = time.time()
            try:
                await asyncio.wait_for(
                    page.evaluate("document.fonts.ready"), timeout=8
                )
            except Exception:  # noqa: BLE001
                logger.warning("[兽聚] 等待字体就绪超时，继续截图")
            logger.info(f"[兽聚] 字体就绪，耗时 {time.time() - t2:.1f}s")

            t2 = time.time()
            image_bytes = await asyncio.wait_for(
                page.screenshot(full_page=True, type="png"), timeout=SCREENSHOT_TIMEOUT
            )
            logger.info(f"[兽聚] 截图完成，耗时 {time.time() - t2:.1f}s")
        finally:
            # 无论成功、异常还是被取消，都必须关掉页面，否则会泄漏并拖垮后续渲染。
            # 注意：任务处于「已取消」状态时，await 会立刻抛 CancelledError，
            # 所以这里用 shield 保护清理动作，保证 close 真正执行。
            try:
                await asyncio.shield(asyncio.wait_for(page.close(), timeout=10))
            except asyncio.CancelledError:
                # 清理被取消打断：退化为不等待地关闭，再继续向外抛
                try:
                    await page.close(run_before_unload=False)
                except Exception:  # noqa: BLE001
                    pass
            except Exception:  # noqa: BLE001
                pass

        if not image_bytes.startswith(b"\x89PNG"):
            raise ValueError("渲染结果不是有效 PNG")

        logger.info(f"[兽聚] 渲染总耗时 {time.time() - t0:.1f}s")
        return image_bytes

    async def _build_image(self) -> bytes:
        """完整流程：抓数据 → 拼视图 → 内联图片 → 渲染。"""
        t0 = time.time()
        events = await self._fetch_events()
        today = datetime.now(TZ).date()
        view = ViewBuilder.build(events, today)
        if not view["groups"]:
            raise ValueError("没有可展示的兽聚")

        t1 = time.time()
        await self._inline_images(view, events)
        logger.info(f"[兽聚] 图片内联完成，耗时 {time.time() - t1:.1f}s")

        logger.info(f"[兽聚] 开始渲染长图，共 {view['total']} 场")
        image_bytes = await self._render(view)
        logger.info(
            f"[兽聚] 生成完成，大小 {len(image_bytes)} 字节，"
            f"总耗时 {time.time() - t0:.1f}s"
        )
        return image_bytes

    # ------------------------------------------------------------------
    # 缓存 + 降级
    # ------------------------------------------------------------------

    async def _ensure_image(self, force: bool = False) -> tuple[Optional[str], str]:
        """返回 (本地图片路径, 提示文案)。

        并发策略（重要）：
        - 缓存有效时直接命中，零等待；
        - 缓存失效/强制刷新时，所有请求进入锁**排队等待**，
          先拿到锁的负责生成，后到的等它生成完直接读缓存。
          这样多人同时发指令时，每个人都能拿到图，而不是只有第一个成功。
        """
        if not force and self._is_cache_fresh() and self._has_cache_image():
            logger.info("[兽聚] 命中缓存（24 小时内），跳过重新生成")
            return self.cache_image_path, ""

        if self._lock.locked():
            logger.info("[兽聚] 已有生成任务在进行，本次请求排队等待")

        async with self._lock:
            # 双重检查，防止等锁期间已被别人刷新
            if not force and self._is_cache_fresh() and self._has_cache_image():
                logger.info("[兽聚] 等待锁期间缓存已就绪，命中缓存")
                return self.cache_image_path, ""

            try:
                data = await self._build_image()
                self._save_cache(data)
                return self.cache_image_path, ""
            except asyncio.TimeoutError:
                # 单个阶段超时：说明渲染链路可能已经卡死，
                # 必须丢弃浏览器实例，否则后续调用会复用一个坏浏览器
                logger.error(
                    f"[兽聚] 渲染阶段超时（浏览器启动 {BROWSER_START_TIMEOUT}s / "
                    f"页面 {PAGE_TIMEOUT}s / 截图 {SCREENSHOT_TIMEOUT}s），"
                    f"正在重置浏览器"
                )
                await self._close_browser()
                if self._has_cache_image():
                    return self.cache_image_path, MSG_NETWORK_DOWN
                return None, MSG_RENDER_TIMEOUT
            except (ValueError, KeyError, IndexError) as exc:
                logger.error(f"[兽聚] 解析/渲染失败：{exc}", exc_info=True)
                # 渲染失败也要清掉可能残留的页面与浏览器
                await self._close_browser()
                # 区分「数据源改版」和「本地渲染失败」，给出更准确的提示
                if "海报" in str(exc) or "载荷" in str(exc) or "活动" in str(exc):
                    return None, MSG_PARSE_FAILED
                return None, MSG_RENDER_FAILED
            except OSError as exc:
                # 本地文件系统问题（缓存目录不可写、磁盘满等），不是网络问题。
                # 常见于 Docker 挂载目录权限错误，提示要指向环境而不是"网站挂了"
                logger.error(
                    f"[兽聚] 本地文件读写失败（服务端问题）：{type(exc).__name__}: {exc}，"
                    f"请检查目录权限：{self.cache_dir}"
                )
                if self._has_cache_image():
                    return self.cache_image_path, ""
                return None, MSG_SERVER_ERROR
            except httpx.HTTPError as exc:
                logger.error(f"[兽聚] 网络请求失败：{type(exc).__name__}: {exc}")
                if self._has_cache_image():
                    logger.info("[兽聚] 降级使用旧缓存")
                    return self.cache_image_path, MSG_NETWORK_DOWN
                return None, MSG_NETWORK_DOWN_NO_CACHE
            except KeyError as exc:
                # v1 时代的 `{}[key]` 写法会把 KeyError 当 ValueError 处理，这里兜住
                logger.error(f"[兽聚] 数据结构缺少字段：{exc}", exc_info=True)
                if self._has_cache_image():
                    return self.cache_image_path, MSG_NETWORK_DOWN
                return None, MSG_PARSE_FAILED
            except Exception as exc:  # noqa: BLE001 - 兜底，防止插件崩溃
                logger.error(f"[兽聚] 生成异常：{type(exc).__name__}: {exc}", exc_info=True)
                await self._close_browser()
                if self._has_cache_image():
                    return self.cache_image_path, MSG_NETWORK_DOWN
                return None, MSG_RENDER_FAILED

    async def _reply(self, event: AstrMessageEvent, force: bool = False):
        path, notice = await self._ensure_image(force=force)
        if path is None:
            yield event.plain_result(notice)
            return
        if notice:
            yield event.plain_result(notice)
        yield event.image_result(path)

    # ------------------------------------------------------------------
    # 指令
    # ------------------------------------------------------------------

    @filter.command("兽聚")
    async def furrycon(self, event: AstrMessageEvent):
        """生成并发送「兽聚倒计时」长图。"""
        parts = event.message_str.strip().split(maxsplit=1)
        arg = parts[1].strip().lower() if len(parts) > 1 else ""

        if arg in ("刷新", "refresh"):
            if not event.is_admin():
                logger.warning(f"[兽聚] 非管理员尝试刷新：{event.get_sender_id()}")
                yield event.plain_result(MSG_ADMIN_ONLY)
                return
            logger.info(f"[兽聚] 管理员 {event.get_sender_id()} 强制刷新")
            async for result in self._reply(event, force=True):
                yield result
            return

        async for result in self._reply(event):
            yield result
