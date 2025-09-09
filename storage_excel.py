# storage_excel.py  —— 兼容新版/旧版结构的导出 + 概览7列 + 观众画像宽表
from pathlib import Path
from typing import List, Dict, Any
import pandas as pd
import json
import os

def _safe_json(x: Any) -> Any:
    """把 dict / list 序列化成 json 字符串，其它按原样返回"""
    if isinstance(x, (dict, list)):
        return json.dumps(x, ensure_ascii=False)
    return x

def _first_non_empty(*args):
    """返回第一个非空值"""
    for a in args:
        if a not in (None, "", []):
            return a
    return None

def _norm_url(rec: Dict) -> str:
    """兼容旧字段 detail_url_after_click 与 新字段 detail_url"""
    return _first_non_empty(rec.get("detail_url_after_click"), rec.get("detail_url")) or ""

def _norm_index(rec: Dict) -> Any:
    """兼容旧字段 index_on_page 与 新字段 list_index"""
    return _first_non_empty(rec.get("index_on_page"), rec.get("list_index"))

def _to_list_from_any(v):
    """
    audience_tags 可能的形态：
    - 旧：dict，如 {"all_tags": ["男性观众为主…","安卓设备为主…"]}
    - 新：str，如 "男性观众为主… | 安卓设备为主…"
    - 也可能直接是 list
    """
    if v is None:
        return []
    if isinstance(v, dict):
        if "all_tags" in v and isinstance(v["all_tags"], list):
            return [str(x).strip() for x in v["all_tags"] if str(x).strip()]
        # 兼容一些其他字典形态
        vals = []
        for k, vv in v.items():
            if isinstance(vv, list):
                vals += [str(x).strip() for x in vv if str(x).strip()]
            elif isinstance(vv, str) and vv.strip():
                vals.append(vv.strip())
        return vals
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        parts = [x.strip() for x in v.split("|")]
        return [x for x in parts if x]
    return []

def export_records_to_excel(records: List[Dict], out_path: str | Path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # ========== CORE（含 7 列概览） ==========
    core_rows = []
    for r in records or []:
        # storage_excel.py
        # 原：
        # ov = r.get("overview_struct") or {}

        # 改：
        ov = r.get("overview_struct")
        if not isinstance(ov, dict):
            ov = {}
        # 新增：scraper 映射后的 7 列字典
        core_rows.append({
            "index_on_page": _norm_index(r),
            "detail_url": _norm_url(r),
            "title": r.get("title", ""),
            # 原始概览的冗余串，保留便于核对
            "overview_numbers": _safe_json(r.get("overview_numbers")),
            # 7 列（没抓到则留空）
            "聚星作品播放量中位数": ov.get("聚星作品播放量中位数", ""),
            "预估播放量": ov.get("预估播放量", ""),
            "预期CPM": ov.get("预期CPM", ""),
            "近90天接单率": ov.get("近90天接单率", ""),
            "周均发布作品数": ov.get("周均发布作品数", ""),
            "CPE": ov.get("CPE", ""),
            "近30天信用分": ov.get("近30天信用分", ""),
        })
    df_core = pd.DataFrame(core_rows)

    # ========== SPREAD_METRICS（四档指标表） ==========
    sp_rows = []
    for r in records or []:
        sp = r.get("spread_performance", {}) or {}
        for key in ["A_30d_personal", "B_30d_juxing", "C_90d_juxing", "D_90d_personal"]:
            met = sp.get(key, {}) or {}
            row = {
                "index_on_page": _norm_index(r),
                "detail_url": _norm_url(r),
                "bucket": key
            }
            # met 形如 {"完播率":"21.2%","互动率":"1.4%",...}
            if not isinstance(met, dict):
                row["raw"] = _safe_json(met)
            else:
                row.update(met)
            sp_rows.append(row)
    df_spread = pd.DataFrame(sp_rows)

    # ========== SPREAD_CHARTS（四类图表摘要）==========
    sc_rows = []
    for r in records or []:
        charts = (r.get("spread_performance") or {}).get("charts", {}) or {}
        if isinstance(charts, dict):
            sc_rows.append({
                "index_on_page": _norm_index(r),
                "detail_url": _norm_url(r),
                "播放量": charts.get("播放量", ""),
                "点赞量": charts.get("点赞量", ""),
                "评论量": charts.get("评论量", ""),
                "分享量": charts.get("分享量", ""),
            })
        else:
            # 新实现里可能把 chart_subtitles 放成 str；也写一行兜底
            sc_rows.append({
                "index_on_page": _norm_index(r),
                "detail_url": _norm_url(r),
                "raw": _safe_json(charts or r.get("chart_subtitles", "")),
            })
    df_charts = pd.DataFrame(sc_rows)

    # ========== AUDIENCE_GROWTH（粉丝趋势 30/90 天） ==========
    ag_rows = []
    for r in records or []:
        g = (r.get("audience_analysis") or {}).get("growth", {}) or {}
        for rng in ["30d", "90d"]:
            row = {
                "index_on_page": _norm_index(r),
                "detail_url": _norm_url(r),
                "range": rng
            }
            if isinstance(g.get(rng), dict):
                row.update(g.get(rng) or {})
            else:
                row["raw"] = _safe_json(g.get(rng))
            ag_rows.append(row)
    df_growth = pd.DataFrame(ag_rows)

    # ========== AUDIENCE_PORTRAITS（观众画像/粉丝画像 文案） ==========
    ap_rows = []
    for r in records or []:
        p = (r.get("audience_analysis") or {}).get("portraits", {}) or {}
        for kind in ["观众画像", "粉丝画像"]:
            if isinstance(p.get(kind), dict):
                row = {
                    "index_on_page": _norm_index(r),
                    "detail_url": _norm_url(r),
                    "kind": kind,
                    "性别分布": (p.get(kind) or {}).get("性别分布", ""),
                    "年龄分布": (p.get(kind) or {}).get("年龄分布", ""),
                }
            else:
                # 新结构下你可能把整段说明放成字符串
                row = {
                    "index_on_page": _norm_index(r),
                    "detail_url": _norm_url(r),
                    "kind": kind,
                    "raw": _safe_json(p.get(kind)),
                }
            ap_rows.append(row)
    df_portraits = pd.DataFrame(ap_rows)

    # ========== AUDIENCE_TAGS（明细） ==========
    at_rows = []
    for r in records or []:
        tags_all = _to_list_from_any(r.get("audience_tags"))
        for tag in tags_all:
            at_rows.append({
                "index_on_page": _norm_index(r),
                "detail_url": _norm_url(r),
                "tag": tag
            })
    df_tags = pd.DataFrame(at_rows)

    # ========== AUDIENCE_TAGS_WIDE（宽表：一达人一行）==========
    wide_rows = []
    for r in records or []:
        url = _norm_url(r)
        idx = _norm_index(r)
        all_tags = _to_list_from_any(r.get("audience_tags"))

        # 按顺序分组：前2个/中间2个/后2个
        def pick_group(tags, start, end):
            group = tags[start:end]
            if not group:
                return "暂无数据"
            return " | ".join(group)

        wide_rows.append({
            "index_on_page": idx,
            "detail_url": url,
            "全部标签": " | ".join(all_tags) if all_tags else "暂无数据",
            "观众特征": pick_group(all_tags, 0, 2),
            "观众设备": pick_group(all_tags, 2, 4),
            "观众分布": pick_group(all_tags, 4, 6),
        })
    df_tags_wide = pd.DataFrame(wide_rows)

    # 写入 Excel（就算是空表也能成功写出）
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df_core.to_excel(writer, index=False, sheet_name="CORE")
        df_spread.to_excel(writer, index=False, sheet_name="SPREAD_METRICS")
        df_charts.to_excel(writer, index=False, sheet_name="SPREAD_CHARTS")
        df_growth.to_excel(writer, index=False, sheet_name="AUDIENCE_GROWTH")
        df_portraits.to_excel(writer, index=False, sheet_name="AUDIENCE_PORTRAITS")
        df_tags.to_excel(writer, index=False, sheet_name="AUDIENCE_TAGS")
        df_tags_wide.to_excel(writer, index=False, sheet_name="AUDIENCE_TAGS_WIDE")
