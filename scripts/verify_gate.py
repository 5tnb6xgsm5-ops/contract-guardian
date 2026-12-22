#!/usr/bin/env python3
"""contract-guardian 代码门禁（磐石两段式 · 门禁代码化）

用法：
    python3 scripts/verify_gate.py 审查初稿.md

把 quality-gate.md 12 项门禁中「代码可确定性判定」的 7 项前置为脚本硬检查，
Verifier 子 Agent 只需核验剩余 5 项判断性门禁（定性质量/立场一致/金额合理/措辞质量/docx形态）。

检查项（C 系列 = code-checkable，级别取自 gate-spec.json 的 checks[]）：
  C1 法条依据          每个【底线】/【重点】意见段内必须有 [依据] 且含《法典》第N条
                        （没有底线/重点、只有建议/提示的低风险意见书不误报）
  C2 结构完整性        结构完整性预检节存在，且八大要素在节内逐项给出状态
  C3 红线扫描          红线扫描节位于逐条意见之前；命中红线时必须展示条款定位
  C4 伪法条/未标待核   [依据] 的法典名与条号须在内置法条库可识别范围内，否则须标 [待核]
  C5 分级标注          逐条意见章节内不得出现未分级意见段；[依据] 不得游离于分级意见之外
  C6 防背锅三件套      留痕声明(开头) + 免责边界(结尾) + 底线确认提示
  C7 措辞委婉          扫描直白否定词（不接受/必须删除/坚决不同意）

退出码：任一 P0 失败 → 1；全部 P0 通过（P1/P2 仅警告）→ 0。
"""
import json, re, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEGAL_RULES = BASE / "references" / "legal-rules.md"
GATE_SPEC = BASE / "references" / "gate-spec.json"


def load_spec():
    """门禁判定口径的唯一来源（与服务器 codeGate 共享）。

    缺失即报错，**不静默降级为内置默认值**——否则规格漂移会被掩盖，
    正是 2026-09-11 收口要解决的问题（见 references/gate-spec.json）。
    """
    if not GATE_SPEC.exists():
        raise SystemExit(f"缺少门禁规格文件: {GATE_SPEC}")
    return json.loads(GATE_SPEC.read_text(encoding="utf-8"))


SPEC = load_spec()
LEVELS = SPEC["levels"]
CORE_LEVELS = SPEC["core_levels"]
ELEMENTS = SPEC["elements"]
STATUTE_PATTERN = SPEC["statute_pattern"]
PENDING_TERMS = SPEC["pending_terms"]
HARSH_WORDS = SPEC["harsh_words"]
CHECK_LEVEL = {c["id"]: c.get("level", "P0") for c in SPEC.get("checks", [])}


def lv(cid, default="P0"):
    """门禁级别以 gate-spec.json 的 checks[].level 为准（唯一真源）。"""
    return CHECK_LEVEL.get(cid, default)


PASSED = FAILED = WARNED = 0


def check(ok, label, detail="", level="P0"):
    global PASSED, FAILED, WARNED
    if ok:
        mark, PASSED = "✓", PASSED + 1
    elif level == "P0":
        mark, FAILED = "✗", FAILED + 1
    else:
        mark, WARNED = "⚠", WARNED + 1
    msg = f"  {mark} [{label}·{level}]"
    if detail:
        msg += f"  {detail}"
    print(msg)
    return ok


def load_legal_vocab():
    """从内置法条库（references/*.md）提取可识别的「法典名」与「条号」词表（C4 用）。"""
    refs = BASE / "references"
    if not refs.is_dir():
        return set(), set()
    text = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted(refs.glob("*.md")))
    names = set(re.findall(r"《([^》]+)》", text))
    names |= set(re.findall(r"([\u4e00-\u9fff]{1,14}?(?:法典|法|解释|规定|条例|办法))第\s*[0-9]", text))
    arts = set(int(n) for n in re.findall(r"第\s*([0-9]+)\s*(?:条|[-–—、])", text))
    return names, arts


def parse_opinions(text):
    """解析逐条意见段：以【底线/重点/建议/提示】开头的段落到下一个同级标记为止。

    兼容两种行首格式：
    - 纯行首：`【底线】第X条...`
    - markdown 标题前缀：`### 【底线】第X条...`（v2.9.1 兼容，来自 evals case-001 实测）
    """
    opinions = []
    current = None
    for line in text.splitlines():
        m = re.match(r"^\s*(?:#{1,4}\s+)?【(" + "|".join(LEVELS) + r")[^】]*】", line)
        if m:
            if current:
                opinions.append(current)
            current = {"grade": m.group(1), "head": line.strip().lstrip("#").strip()[:40], "body": line}
        elif current is not None:
            if re.match(r"^\s*【", line) or re.match(r"^#{1,4}\s", line):
                opinions.append(current)
                current = None
            else:
                current["body"] += "\n" + line
    if current:
        opinions.append(current)
    return opinions


def main():
    global PASSED, FAILED
    if len(sys.argv) < 2:
        print("用法: python3 scripts/verify_gate.py 审查初稿.md")
        sys.exit(2)

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"文件不存在: {path}")
        sys.exit(2)

    text = path.read_text(encoding="utf-8")
    print(f"contract-guardian 代码门禁  [文件: {path.name}]\n")

    law_names, law_arts = load_legal_vocab()
    opinions = parse_opinions(text)
    # 「复合/联动/提示」类是跨条款元分析，不算独立意见，不参与 C1/C4 逐条判定
    meta = [o for o in opinions if re.search(r"复合|联动|陷阱提示", o["head"])]
    opinions = [o for o in opinions if o not in meta]
    core = [o for o in opinions if o["grade"] in CORE_LEVELS]

    # ---- C1 法条依据：每个底线/重点意见段须有 [依据] 且含《法典》第N条 ----
    def has_statute(o):
        return any(re.search(STATUTE_PATTERN, ln)
                   for ln in re.findall(r"\[依据\][^\n]*", o["body"]))

    if not opinions:
        check(False, "C1-法条依据",
              "未解析到任何意见段（分级标记须位于行首或 ### 之后，如「【底线】…」或「### 【底线】…」）",
              level=lv("C1"))
    elif core:
        bad = [o["head"] for o in core if "[依据]" not in o["body"] or not has_statute(o)]
        check(not bad, "C1-法条依据",
              f"底线/重点意见 {len(core)} 条全部含 [依据] 且引用了《法典》第N条" if not bad
              else f"{len(bad)} 条底线/重点意见缺法条依据（须有 [依据] 且含《法典》第N条，仅写「待补」不算）: {'; '.join(bad[:3])}",
              level=lv("C1"))
    else:
        check(True, "C1-法条依据",
              f"无底线/重点意见（共 {len(opinions)} 条建议/提示类），跳过逐条法条核验",
              level=lv("C1"))

    # ---- C2 结构完整性：在「结构预检节」内逐项核对八大要素 ----
    sec = re.search(r"^#{1,4}[^\n]*结构(?:完整性)?预检[^\n]*\n(.*?)(?=^#{1,4}\s|\Z)", text, re.M | re.S)
    sect = sec.group(1) if sec else ""
    missing = []
    if not sec:
        missing = list(ELEMENTS)
    else:
        for e in ELEMENTS:
            line = next((ln for ln in sect.splitlines() if e in ln), None)
            if line is None or not re.search(r"✅|⚠|❌|通过|缺失|未约定|无[，,。\s]|有但", line):
                missing.append(e)
    if sec and "未逐项核对" in sect:
        missing = list(ELEMENTS)
    check(not missing, "C2-结构完整性",
          "结构预检节存在且八大要素在节内逐项给出状态" if not missing
          else f"{'缺结构预检节; ' if not sec else '结构预检节内缺要素或未给状态: ' + ','.join(missing) if missing else ''}",
          level=lv("C2"))

    # ---- C3 红线扫描：红线扫描节须位于逐条意见之前；命中时须有条款定位 ----
    red_m = re.search(r"^#{1,4}[^\n]*(?:全局)?红线(?:扫描)?[^\n]*", text, re.M)
    op_m = re.search(r"^\s*(?:#{1,4}\s+)?【(?:" + "|".join(LEVELS) + r")", text, re.M)
    red_before = bool(red_m) and (not op_m or red_m.start() < op_m.start())
    hits = re.findall(r"【红线】命中[^\n]*", text)
    hit_without_loc = [h for h in hits if not re.search(r"第.{1,4}条", h)]
    detail = "红线扫描节存在"
    if hits:
        detail += f"，命中 {len(hits)} 处" + ("均有条款定位" if not hit_without_loc else f"，{len(hit_without_loc)} 处缺条款定位")
    marks_but_no_hits = bool(red_m) and not hits and "🔴" in text
    if marks_but_no_hits:
        check(False, "C3-红线扫描",
              "红线扫描节含 🔴 但无「【红线】命中」标记行——命中项须以「【红线】命中」开头并附条款定位",
              level=lv("C3"))
    elif red_m and not red_before:
        check(False, "C3-红线扫描", "红线扫描节须位于逐条审查意见之前（顶部警告区）", level=lv("C3"))
    else:
        check(bool(red_m) and not hit_without_loc, "C3-红线扫描",
              detail if red_m else "缺红线扫描节", level=lv("C3"))

    # ---- C4 伪法条/未标待核：法典名与条号须可识别，否则须标 [待核] ----
    suspicious = []
    for o in opinions:
        lines = re.findall(r"\[依据\][^\n]*", o["body"])
        pending = any(t in o["body"] for t in PENDING_TERMS)
        for line in lines:
            cites = re.findall(STATUTE_PATTERN, line)
            if not cites:
                if not pending and not re.search(r"[0-9]", line):
                    suspicious.append((o["head"], line.strip()[:50]))
                continue
            for c in cites:
                m = re.match(r"《([^》]+)》\s*第\s*([0-9]+)", c)
                if not m:
                    continue
                law, art = m.group(1).strip(), int(m.group(2))
                if pending:
                    continue
                if law in law_names and art in law_arts:
                    continue
                suspicious.append((o["head"], c))
    check(not suspicious, "C4-伪法条/未标待核",
          "各意见段 [依据] 均含内置法条库可识别的法典引用或已标 [待核]" if not suspicious
          else f"{len(suspicious)} 处引用无法在法条库识别且未标 [待核]: {'; '.join(c for _, c in suspicious[:4])}",
          level=lv("C4", "P1"))

    # ---- C5 分级标注：逐条意见节内不得有未分级意见段；[依据] 不得游离 ----
    basis_count = len(re.findall(r"\[依据\]", text))
    covered = sum(o["body"].count("[依据]") for o in opinions)
    orphan = basis_count - covered
    sec_m = re.search(r"^#{1,4}[^\n]*逐条[^\n]*\n(.*?)(?=^#{1,4}\s|\Z)", text, re.M | re.S)
    ungraded = []
    if sec_m:
        for ln in sec_m.group(1).splitlines():
            st = ln.strip()
            if st.startswith("【") and not re.match(r"【(?:" + "|".join(LEVELS) + r")", st):
                ungraded.append(st[:30])
    check(orphan <= 0 and not ungraded, "C5-分级标注",
          f"意见段 {len(opinions)} 条（底线{sum(1 for o in opinions if o['grade']=='底线')} / 重点{sum(1 for o in opinions if o['grade']=='重点')}），[依据] {basis_count} 处全部归属分级意见"
          if orphan <= 0 and not ungraded
          else (f"{orphan} 处 [依据] 游离于分级意见段之外; " if orphan > 0 else "")
               + (f"逐条意见节存在未分级段: {'; '.join(ungraded[:3])}" if ungraded else ""),
          level=lv("C5", "P1"))

    # ---- C6 防背锅三件套 ----
    head = text[:800]
    tail = text[-1500:]
    has_trace = bool(re.search(r"本意见基于.*文本作出|审查日期|留痕声明", head))
    has_disclaim = bool(re.search(r"风险告知与免责边界|免责边界】|不构成对交易商业可行性、价格合理性", tail))
    has_confirm = bool(re.search(r"逐项.{0,4}(回复)?确认知悉|确认.*知悉", text))
    miss = []
    if not has_trace: miss.append("留痕声明")
    if not has_disclaim: miss.append("免责边界")
    if not has_confirm: miss.append("底线确认提示")
    check(not miss, "C6-防背锅三件套",
          "留痕声明 + 免责边界 + 底线确认提示 三件套齐全" if not miss else f"缺: {','.join(miss)}",
          level=lv("C6"))

    # ---- C7 措辞委婉 ----
    harsh = re.findall("(" + "|".join(HARSH_WORDS) + ")", text)
    check(not harsh, "C7-措辞委婉",
          "无直白否定措辞" if not harsh else f"出现直白否定 {len(harsh)} 处: {','.join(sorted(set(harsh)))}",
          level=lv("C7", "P2"))

    # ---- 汇总 + Verifier 减负清单 ----
    print(f"\n{'='*56}")
    print(f"代码门禁: {PASSED} 通过 / {FAILED} P0失败 / {WARNED} 警告(P1/P2)")
    print("\n【Verifier 减负清单】以下 5 项判断性门禁代码无法判定，由 Verifier 核验：")
    print("  #2  定性质量 —— 「名为X实为Y」识别是否正确（代码只查有无声明）")
    print("  #5  立场一致 —— 所有意见是否基于同一立场，有无自相矛盾")
    print("  #6  措辞质量 —— 修改建议的具体性/可执行性（代码只查有无 [建议] 段）")
    print("  #7  金额合理 —— 关键数字是否为假设值、是否合理（代码不判内容）")
    print("  #12 产出形态 —— docx 批注是否在原格式上插入（涉及文件验证）")

    sys.exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
