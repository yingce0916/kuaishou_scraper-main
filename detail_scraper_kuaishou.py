# detail_scraper_kuaishou.py
from typing import Dict, List, Optional
from playwright.async_api import Page, TimeoutError as PWTimeout
from settings import SEL, SCREEN_DIR, TIMEOUT
from utils import rand_wait, click, wait_visible, all_texts

# ---- 进入/返回 ----
async def open_detail_from_list(page: Page, index_on_page: int) -> bool:
    titles = page.locator(SEL["item_title_span"])
    count = await titles.count()
    if index_on_page >= count:
        return False
    prev_url = page.url
    await titles.nth(index_on_page).click()
    try:
        await page.wait_for_selector(f"{SEL['audience_tag']}, {SEL['overview_number']}", timeout=20_000)
        await rand_wait()
        await page.screenshot(path=f"{SCREEN_DIR}/detail_open_{index_on_page}.png")
        return True
    except PWTimeout:
        return page.url != prev_url

async def back_to_list(page: Page):
    try:
        await page.go_back(wait_until="domcontentloaded"); await rand_wait()
    except Exception:
        pass

from typing import List, Dict
def _dedup_preserve_order(seq: List[str]) -> List[str]:
    seen = set()
    out = []
    for s in seq:
        if s not in seen:
            out.append(s)
            seen.add(s)
    return out

# ---- Part 1: 达人概览 + 观众标签 ----
async def extract_overview_numbers(page) -> List[str]:
    vals = await all_texts(page, SEL["overview_number"])
    # 不做去重，保留原始顺序 & 重复项（包括 '-'）
    return [v.strip() for v in vals if v and v.strip()]

def overview_to_struct(vals: List[str]) -> Dict[str, str]:
    """
    按固定顺序映射到 7 列：
    1 聚星作品播放量中位数 / 2 预估播放量 / 3 预期CPM /
    4 近90天接单率 / 5 周均发布作品数 / 6 CPE / 7 近30天信用分
    """
    fields = ["聚星作品播放量中位数","预估播放量","预期CPM",
              "近90天接单率","周均发布作品数","CPE","近30天信用分"]
    out = {k: "" for k in fields}
    for i, v in enumerate(vals[:len(fields)]):
        out[fields[i]] = v
    return out


async def extract_audience_tags(page) -> str:
    """
    提取观众画像标签（例如：
    "男性观众为主，占比67.3% | 安卓设备为主，占比91.7% | 五线城市观众居多，占比36.6%"）
    """
    try:
        raw_tags = await page.locator(SEL["audience_tag"]).all_text_contents()
        tags = [t.strip() for t in raw_tags if t and t.strip()]
        return " | ".join(tags) if tags else ""
    except Exception as e:
        print(f"[详情] 观众标签失败：{e}")
        return ""



# ---- Part 2: 传播表现 ----
async def goto_spread_perf_tab(page: Page) -> bool:
    await click(page, SEL["tab_spread_perf"])
    ok = await wait_visible(page, SEL["metric_name"], timeout=15_000)
    await page.screenshot(path=f"{SCREEN_DIR}/perf_tab_open.png")
    return ok

async def select_range_and_content(page: Page, range_btn: str, content_btn: str):
    await click(page, range_btn); await click(page, content_btn); await rand_wait(0.4, 0.9)

async def extract_metrics_on_panel(page: Page) -> Dict[str, str]:
    result: Dict[str, str] = {}
    names = page.locator(SEL["metric_name"])
    n = await names.count()
    for i in range(n):
        name_el = names.nth(i)
        try:
            name = (await name_el.inner_text()).strip()
        except Exception:
            continue
        card = name_el.locator("xpath=ancestor::div[contains(@class,'card') or contains(@class,'item') or contains(@class,'grid')][1]")
        value = ""
        try:
            v = card.locator(SEL["metric_value_generic"])
            if await v.count() == 0:
                v = name_el.locator("xpath=ancestor::div[1]").locator(SEL["metric_value_generic"])
            if await v.count() > 0:
                value = (await v.first.inner_text()).strip()
        except Exception:
            pass
        if not value:
            try:
                sib = name_el.locator("xpath=following::span[1]")
                value = (await sib.inner_text()).strip()
            except Exception:
                value = ""
        result[name] = value
    return result

async def extract_chart_subtitles(page: Page) -> Dict[str, str]:
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.85)"); await rand_wait(0.5, 1.0)
    out: Dict[str, str] = {}
    if await wait_visible(page, SEL["chart_subtitle"], timeout=10_000):
        out["播放量"] = (await page.locator(SEL["chart_subtitle"]).first.inner_text()).strip()
    if await click(page, SEL["chart_tab_like"], timeout=6000):
        await rand_wait(0.3, 0.7)
        out["点赞量"] = (await page.locator(SEL["chart_subtitle"]).first.inner_text()).strip()
    if await click(page, SEL["chart_tab_comment"], timeout=6000):
        await rand_wait(0.3, 0.7)
        out["评论量"] = (await page.locator(SEL["chart_subtitle"]).first.inner_text()).strip()
    if await click(page, SEL["chart_tab_share"], timeout=6000):
        await rand_wait(0.3, 0.7)
        out["分享量"] = (await page.locator(SEL["chart_subtitle"]).first.inner_text()).strip()
    return out

async def scrape_spread_performance(page: Page) -> Dict:
    ok = await goto_spread_perf_tab(page)
    if not ok:
        return {"error": "传播表现未出现"}
    out: Dict[str, Dict[str, str] | Dict] = {}
    await select_range_and_content(page, SEL["btn_last_30d"], SEL["btn_personal_works"])
    out["A_30d_personal"] = await extract_metrics_on_panel(page)
    await select_range_and_content(page, SEL["btn_last_30d"], SEL["btn_juxing_works"])
    out["B_30d_juxing"] = await extract_metrics_on_panel(page)
    await select_range_and_content(page, SEL["btn_last_90d"], SEL["btn_juxing_works"])
    out["C_90d_juxing"] = await extract_metrics_on_panel(page)
    await select_range_and_content(page, SEL["btn_last_90d"], SEL["btn_personal_works"])
    out["D_90d_personal"] = await extract_metrics_on_panel(page)
    out["charts"] = await extract_chart_subtitles(page)
    return out

# ---- Part 3: 受众分析 ----
async def goto_audience_tab(page: Page) -> bool:
    await click(page, SEL["tab_audience_analysis"])
    ok = await wait_visible(page, SEL["growth_title"], timeout=15_000)
    await page.screenshot(path=f"{SCREEN_DIR}/audience_tab_open.png")
    return ok


#import re

async def extract_growth(page: Page, range_btn_selector: str) -> Dict[str, str]:
    # 1) 切换时间范围（更短等待）
    await click(page, range_btn_selector)
    await rand_wait(0.35, 0.7)

    wanted = ["涨粉数", "涨粉率"]
    results: Dict[str, str] = {}

    titles = page.locator(SEL["growth_title"])
    n = await titles.count()

    for i in range(n):
        title_el = titles.nth(i)
        try:
            t = (await title_el.inner_text()).strip()
        except Exception:
            continue
        if not any(k in t for k in wanted):
            continue

        # 仅在同卡片内找值：Roboto-Medium → 标题后第一个 span
        card = title_el.locator(
            "xpath=ancestor::div[contains(@class,'card') or contains(@class,'item') or contains(@class,'grid')][1]"
        )
        val = ""
        try:
            vm = card.locator("span[style*='Roboto-Medium']").first
            if await vm.count() > 0:
                val = (await vm.inner_text()).strip()
        except Exception:
            pass

        if not val:
            try:
                sib = title_el.locator("xpath=following::span[1]")
                val = (await sib.inner_text()).strip()
            except Exception:
                val = ""

        results[t] = val

    return results






async def extract_portrait_pair(page: Page, switch_btn: Optional[str]) -> Dict[str, str]:
    if switch_btn:
        await click(page, switch_btn); await rand_wait(0.3, 0.7)
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.7)"); await rand_wait(0.3, 0.7)
    out = {"性别分布": "", "年龄分布": ""}
    if await wait_visible(page, SEL["gender_desc"], timeout=8000):
        out["性别分布"] = (await page.locator(SEL["gender_desc"]).first.inner_text()).strip()
    if await wait_visible(page, SEL["age_desc"], timeout=8000):
        out["年龄分布"] = (await page.locator(SEL["age_desc"]).first.inner_text()).strip()
    return out

async def scrape_audience_analysis(page: Page) -> Dict:
    ok = await goto_audience_tab(page)
    if not ok:
        return {"error": "受众分析未出现"}
    out: Dict = {"growth": {}, "portraits": {}}
    out["growth"]["30d"] = await extract_growth(page, SEL["btn_last_30d"])
    out["growth"]["90d"] = await extract_growth(page, SEL["btn_last_90d"])
    out["portraits"]["观众画像"] = await extract_portrait_pair(page, SEL["btn_audience_portrait"])
    out["portraits"]["粉丝画像"] = await extract_portrait_pair(page, SEL["btn_fans_portrait"])
    return out

# ---- 汇总：三大块 ----
# detail_scraper_kuaishou.py
import time
from playwright.async_api import TimeoutError as PWTimeout
from settings import SEL, SCREEN_DIR, KEEP_DETAIL_OPEN, HOLD_DETAIL_SECONDS, WAIT_STRICT

async def scrape_detail_full(page, index_on_page: int):
    """
    - 兼容同页 / 新标签打开
    - 进入详情后先等稳定（HOLD_DETAIL_SECONDS）
    - 严格等待核心选择器（WAIT_STRICT）
    - 采集失败也返回“最小可用记录”，并截图
    - 关闭新标签或回退由 KEEP_DETAIL_OPEN 控制
    """
    # 1) 点第 N 条标题
    items = page.locator(SEL["item_title_span"])
    count = await items.count()
    if index_on_page >= count:
        print(f"[详情] 第 {index_on_page} 条超出数量({count})，跳过")
        return None

    title_el = items.nth(index_on_page)
    title_text = (await title_el.inner_text()).strip()
    print(f"→ 打开详情：第 {index_on_page} 条《{title_text}》")

    # 2) 兼容同页/新页
    target = None
    popup = None
    try:
        async with page.expect_popup() as pop_ev:
            await title_el.click(timeout=20_000)
        try:
            popup = await pop_ev.value
            target = popup
            await target.wait_for_load_state("domcontentloaded", timeout=30_000)
        except Exception:
            target = page
            await target.wait_for_load_state("domcontentloaded")
    except PWTimeout:
        await title_el.click(timeout=10_000)
        target = page
        await target.wait_for_load_state("domcontentloaded")

    # 3) 进入后给渲染时间（很关键）
    try:
        if HOLD_DETAIL_SECONDS and HOLD_DETAIL_SECONDS > 0:
            await target.wait_for_timeout(HOLD_DETAIL_SECONDS * 1000)
    except Exception:
        pass

    # 4) 严格等待核心块（概览数字 / 名称标签等），尽量保证渲染完成
    try:
        if WAIT_STRICT:
            await target.wait_for_selector(SEL["overview_number"], timeout=25_000)
            # “传播表现”页签常驻；有时数据晚到，也给一张首屏截图
            await target.screenshot(path=f"{SCREEN_DIR}/detail_head_{int(time.time())}.png")
    except Exception as e:
        print(f"[详情] 核心选择器未出现（继续尝试采集）：{e}")

    url_now = target.url
    print(f"   已进入详情页：{url_now}")

    # 5) 采集 —— 尽量不抛异常，能拿多少拿多少
    record = {
        "list_index": index_on_page,
        "title": title_text,
        "detail_url": url_now,
    }

    # 5.1 概览数字
    try:
        numbers = await extract_overview_numbers(target)
        record["overview_numbers"] = " | ".join(numbers) if numbers else ""
        record["overview_struct"] = overview_to_struct(numbers)
    except Exception as e:
        print(f"[详情] 概览数字失败：{e}")

    # 5.2 观众画像标签（长字符串版本）
    try:
        raw_tags = await target.locator(SEL["audience_tag"]).all_text_contents()
        tags = [t.strip() for t in raw_tags if t and t.strip()]
        record["audience_tags"] = " | ".join(tags) if tags else ""
    except Exception as e:
        print(f"[详情] 观众标签失败：{e}")

    # 5.3 传播表现（点击页签 → 30/90天 × 个人/聚星 → 指标 & 图表摘要）
    try:
        # 给一点渲染时间，避免刚切页就读空
        await target.wait_for_timeout(600)
        record["spread_performance"] = await scrape_spread_performance(target)
    except Exception as e:
        print(f"[详情] 传播表现抓取失败：{e}")

    # 5.4 受众分析（点击页签 → 30/90 天涨粉 & 画像两组文案）
    try:
        await target.wait_for_timeout(400)
        record["audience_analysis"] = await scrape_audience_analysis(target)
    except Exception as e:
        print(f"[详情] 受众分析抓取失败：{e}")

    # 6) 若字段太少，截图留证
    if not any(record.get(k) for k in ("overview_numbers", "audience_tags", "perf_values_generic", "chart_subtitles")):
        try:
            await target.screenshot(path=f"{SCREEN_DIR}/detail_empty_{index_on_page}_{int(time.time())}.png")
        except Exception:
            pass
        print(f"⚠️ 详情字段很少：第 {index_on_page} 条《{title_text}》")

    print(f"✅ 完成详情：第 {index_on_page} 条《{title_text}》")

    # 7) 返回/关闭（受 KEEP_DETAIL_OPEN 控制）
    try:
        if KEEP_DETAIL_OPEN:
            # 调试时保留页面不关闭不回退
            await target.wait_for_timeout(1000)
        else:
            if popup:
                await popup.close()
            else:
                await page.go_back(wait_until="domcontentloaded")
    except Exception as e:
        print(f"[详情] 返回列表失败：{e}")

    return record

