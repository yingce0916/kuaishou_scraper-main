# main_full_run.py
import asyncio
import os
import pandas as pd
from typing import List, Dict
from pathlib import Path
from playwright.async_api import async_playwright
from settings import (
    HEADLESS, USER_DATA_DIR, PROXY, TIMEOUT,
    START_PAGE, MAX_PAGES_PER_RUN, OUT_XLSX, SCREEN_DIR
)
from auth_and_nav_stealth import ensure_login, go_to_short_video_square
from list_scraper_kuaishou import iter_pages_and_items
from detail_scraper_kuaishou import scrape_detail_full
from storage_excel import export_records_to_excel

import argparse  # ← 新增

def parse_args():
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--pages", type=int, help="仅抓取前 N 页")
    g.add_argument("--all", action="store_true", help="抓取全部页（250 页）")
    p.add_argument("--start-page", type=int, default=None, help="从第几页开始（默认沿用 settings.START_PAGE）")
    return p.parse_args()

def _merge_and_write(records: List[Dict], out_path: str):
    """把本批 records 与旧表合并、去重、清洗，然后写回同一 Excel。"""
    df_new = pd.DataFrame(records)

    if os.path.exists(out_path):
        try:
            df_old = pd.read_excel(out_path)  # 默认读第一张表 CORE
            if "detail_url" in df_new.columns or "detail_url" in df_old.columns:
                df_merged = pd.concat([df_old, df_new], ignore_index=True) \
                              .drop_duplicates(subset=["detail_url"], keep="first")
            else:
                df_merged = pd.concat([df_old, df_new], ignore_index=True).drop_duplicates()
        except Exception as e:
            print(f"读取旧表失败，直接覆盖：{e}")
            df_merged = df_new
    else:
        df_merged = df_new

    # 清洗 overview_struct，避免 float 没有 get()
    recs = df_merged.to_dict(orient="records")
    for r in recs:
        if not isinstance(r.get("overview_struct"), dict):
            r["overview_struct"] = {}

    from storage_excel import export_records_to_excel
    export_records_to_excel(recs, out_path)


async def run():
    launch_args = {"headless": HEADLESS, "args": ["--start-maximized"]}
    if PROXY:
        launch_args["proxy"] = {"server": PROXY}

    async with async_playwright() as p:
        browser = await p.chromium.launch_persistent_context(user_data_dir=USER_DATA_DIR, **launch_args)
        page = await browser.new_page()
        page.set_default_timeout(TIMEOUT)

        # 1) 登录 + 导航到“短视频广场”起始列表
        await ensure_login(page)
        #ok = await go_to_short_video_square(page)
        #if not ok:
        #    print("导航失败，退出。")
        #    await browser.close()
        #    return
        # 等你手动点到列表页 URL（含 star_plaza/video）再继续
        print("请在 120 秒内手动点击到 ‘短视频广场’ 列表页…")
        await page.wait_for_url("**/star_plaza/video**", timeout=120_000)

        print("请在 5 秒内确认：已在列表页，且已切到『三农』并按『粉丝数』排序…")
        await asyncio.sleep(5)

        # 只测登录/导航就到此为止
        from settings import LOGIN_ONLY
        if LOGIN_ONLY:
            print("✅ 登录和导航成功（LOGIN_ONLY=True，不进行采集）")
            await asyncio.sleep(5)
            await browser.close()
            return

        # 3) 参数解析（新加的代码）
        args = parse_args()
        TOTAL_PAGES = 250
        start_page = START_PAGE
        max_pages = MAX_PAGES_PER_RUN
        if args.start_page is not None:
            start_page = max(1, int(args.start_page))
        if args.all:
            max_pages = TOTAL_PAGES
        elif args.pages is not None:
            max_pages = max(1, int(args.pages))
        print(f"👉 本次抓取：从第 {start_page} 页起，共 {max_pages} 页")

        # 3) 列表翻页 & 采集详情


        all_records = []
        page_counter = 0

        async for bundle in iter_pages_and_items(page, start_page, max_pages):
            page_no = bundle["page"]
            items = bundle["items"]
            print(f"[列表 第 {page_no} 页] 共 {len(items)} 条")

            # ① 页级健壮性：条目太少时留证（你可把阈值调成 < 15）
            if len(items) < 10:
                try:
                    await page.screenshot(path=f"{SCREEN_DIR}/list_page_sparse_{page_no}.png")
                except Exception:
                    pass
                print(f"⚠️ 第 {page_no} 页条目偏少（{len(items)}），请检查是否触发风控/筛选条件异常。")

            # 遍历详情
            for item in items:
                idx = item["index_on_page"]
                rec = await scrape_detail_full(page, idx)
                if rec:
                    all_records.append(rec)

            page_counter += 1

            # ② 分批落盘：每跑完 2 页就写一次 Excel，避免中途崩溃丢数据
            if page_counter % 2 == 0:
                try:
                    _merge_and_write(all_records, OUT_XLSX)
                    print(f"⏺ 已阶段落盘（前 {page_counter} 页）：{OUT_XLSX}")
                except Exception as e:
                    print(f"阶段落盘失败：{e}")

        # 循环结束后做一次最终落盘（合并旧表）
        df_new = pd.DataFrame(all_records)

        if os.path.exists(OUT_XLSX):
            try:
                df_old = pd.read_excel(OUT_XLSX)
                # 按 detail_url 去重；如果没有该列，则全量去重
                key = "detail_url" if "detail_url" in df_new.columns else None
                if key:
                    df_merged = pd.concat([df_old, df_new], ignore_index=True) \
                        .drop_duplicates(subset=[key], keep="first")
                else:
                    df_merged = pd.concat([df_old, df_new], ignore_index=True).drop_duplicates()
                export_records_to_excel(df_merged.to_dict(orient="records"), OUT_XLSX)
            except Exception as e:
                print(f"合并旧表失败，直接覆盖：{e}")
                export_records_to_excel(all_records, OUT_XLSX)
        else:
            _merge_and_write(all_records, OUT_XLSX)
            print(f"已写入：{OUT_XLSX}")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(run())
