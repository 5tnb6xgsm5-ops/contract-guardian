#!/usr/bin/env python3
"""合同定性交叉检验 + provenance 留痕（Step 1 配套）。

用法：
    python3 scripts/classify_contract.py --file 合同.txt --out 案件目录/classification.json
    python3 scripts/classify_contract.py --text "合同文本片段"

三档置信度：
    high   —— 主类型命中 ≥3 个特征且与次候选拉开差距 → 可进入专项 playbook
    medium —— 命中 2 个特征或差距不大 → 须向用户确认类型后再进专项
    low    —— 命中不足 → 走冷启动，不得自动加载专项 playbook

名实不符信号：「合作/分红/联营」与「固定回报/保本/固定收益」共现 → 提示按
三特征反推法人工定性（SKILL.md Step 1.1），不以标题为准。

纪律：本脚本只做初判与留痕，不替代律师语义判断；medium/low 未经用户确认前，
审查不得加载专项 playbook（对齐 One-Contract「低置信归类不得悄悄拉起领域规则」）。
"""
import argparse, json, re, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

PROFILES = {
    "买卖": ["货物", "规格", "型号", "数量", "交付", "验收", "质保", "货款", "供货", "采购", "发货"],
    "租赁": ["租金", "租期", "押金", "出租", "承租", "转租", "修缮", "租赁物", "房屋"],
    "借款": ["本金", "利息", "还款", "出借", "借款", "利率", "逾期利息", "借条"],
    "服务": ["服务内容", "服务费", "服务期限", "委托", "咨询服务", "服务成果", "顾问"],
    "承揽": ["定作", "承揽", "工作成果", "定作人", "承揽人", "加工", "定制"],
    "知产": ["专利", "商标", "著作权", "版权", "许可使用", "知识产权", "权属", "侵权", "商业秘密"],
    "劳动": ["劳动合同", "试用期", "劳动者", "用人单位", "社会保险", "工资", "工时", "解除劳动关系", "经济补偿", "竞业限制"],
}

MISMATCH_TITLE = ["合作", "分红", "联营", "合伙", "加盟"]
MISMATCH_SUBSTANCE = ["固定收益", "固定回报", "保本", "保底收益", "到期还本", "固定分红"]

COLD_START = "冷启动(通用规则兜底)"


def score(text):
    norm = re.sub(r"\s+", "", text)
    hits = {}
    for typ, words in PROFILES.items():
        matched = [w for w in words if w in norm]
        if matched:
            hits[typ] = matched
    return hits


def classify(text):
    hits = score(text)
    title_hit = [w for w in MISMATCH_TITLE if w in text]
    substance_hit = [w for w in MISMATCH_SUBSTANCE if w in text]
    mismatch = bool(title_hit and substance_hit)

    ranked = sorted(hits.items(), key=lambda kv: -len(kv[1]))
    if not ranked:
        return COLD_START, "low", hits, mismatch, (title_hit, substance_hit)

    top_type, top_words = ranked[0]
    second = len(ranked[1][1]) if len(ranked) > 1 else 0

    if len(top_words) >= 3 and len(top_words) - second >= 2:
        conf = "high"
    elif len(top_words) >= 2:
        conf = "medium"
    else:
        conf = "low"
    if mismatch and conf == "high":
        conf = "medium"  # 名实不符信号触发时强制降档，必须人工定性

    return top_type, conf, hits, mismatch, (title_hit, substance_hit)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--text")
    ap.add_argument("--out")
    args = ap.parse_args()

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8", errors="ignore")
    elif args.text:
        text = args.text
    else:
        print("须传 --file 或 --text")
        sys.exit(2)

    top_type, conf, hits, mismatch, (t_hit, s_hit) = classify(text)

    print(f"路由器初判: {top_type}（置信度 {conf}）")
    for typ, words in sorted(hits.items(), key=lambda kv: -len(kv[1])):
        print(f"  {typ}: 命中 {len(words)} 个特征 {words[:6]}")
    if mismatch:
        print(f"⚠️ 名实不符信号: 标题词{t_hit} + 实质词{s_hit} 共现")
        print("   → 按 SKILL.md Step 1.1 三特征反推法人工定性（钱流/风险/控制权），不以合同标题为准")
    if conf == "low":
        print("→ 低置信：走冷启动（references/cold-start.md），不得加载专项 playbook")
    elif conf == "medium":
        print("→ 中置信：须向用户确认合同类型后，方可进入专项 playbook")

    record = {
        "classified_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "router_top_type": top_type,
        "confidence": conf,
        "hits": {k: v for k, v in hits.items()},
        "mismatch_signal": {"triggered": mismatch, "title_terms": t_hit, "substance_terms": s_hit},
        "rule": "medium/low 未经用户确认，不得加载专项 playbook；名实不符须三特征反推人工定性",
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"provenance 已写入: {out}")

    sys.exit(0 if conf == "high" and not mismatch else 1)


if __name__ == "__main__":
    main()
