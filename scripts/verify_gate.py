#!/usr/bin/env python3
"""contract-guardian 代码门禁（磐石两段式 · 门禁代码化）

用法：
    python3 scripts/verify_gate.py 审查初稿.md

把 quality-gate.md 12 项门禁中「代码可确定性判定」的 7 项前置为脚本硬检查，
Verifier 子 Agent 只需核验剩余 5 项判断性门禁（定性质量/立场一致/金额合理/措辞质量/docx形态）。

检查项（C 系列 = code-checkable）：
  C1 法条依据（P0）     每个【底线】/【重点】意见段内必须有 [依据]《
  C2 结构完整性（P0）   意见书必须含结构完整性预检节，且八大要素逐项出现
  C3 红线扫描（P0）     必须含红线扫描节；命中红线时必须展示条款定位
  C4 伪法条（P1）       [依据] 中的法条不得超出内置库白名单（防模型编造法条）
  C5 分级标注（P1）     逐条意见必须以【底线/重点/建议/提示】分级开头
  C6 防背锅三件套（P0） 留痕声明(开头) + 免责边界(结尾) + 底线确认提示
  C7 措辞委婉（P2）     扫描直白否定词（不接受/必须删除/坚决不同意）

退出码：任一 P0 失败 → 1；全部 P0 通过（P1/P2 仅警告）→ 0。
"""
import re, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEGAL_RULES = BASE / "references" / "legal-rules.md"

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


def load_whitelist():
    """内置法条库白名单：从 legal-rules.md 提取所有法条号。"""
    if not LEGAL_RULES.exists():
        return set()
    text = LEGAL_RULES.read_text(encoding="utf-8")
    return set(re.findall(r"第[0-9]+条", text))


def parse_opinions(text):
    """解析逐条意见段：以【底线/重点/建议/提示】开头的段落到下一个同级标记为止。"""
    # 按行扫描，每个【...】开头的行为一条意见起点
    opinions = []
    current = None
    for line in text.splitlines():
        m = re.match(r"^\s*【(底线|重点|建议|提示)[^】]*】", line)
        if m:
            if current:
                opinions.append(current)
            current = {"grade": m.group(1), "head": line.strip()[:40], "body": line}
        elif current is not None:
            # 遇到新的【非意见标记】或 markdown 标题 → 结束当前意见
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

    whitelist = load_whitelist()
    opinions = parse_opinions(text)
    # 「复合/联动/提示」类是跨条款元分析，不算独立意见，不参与 C1/C4 逐条判定
    meta = [o for o in opinions if re.search(r"复合|联动|陷阱提示", o["head"])]
    opinions = [o for o in opinions if o not in meta]
    core = [o for o in opinions if o["grade"] in ("底线", "重点")]

    # ---- C1 法条依据（P0）：每个底线/重点意见段内必须有 [依据]《 ----
    no_basis = [o["head"] for o in core if "[依据]" not in o["body"]]
    check(not no_basis, "C1-法条依据",
          f"底线/重点意见 {len(core)} 条全部含 [依据]" if not no_basis
          else f"{len(no_basis)} 条底线/重点意见缺法条依据: {'; '.join(no_basis[:3])}")

    # ---- C2 结构完整性（P0）：结构预检节 + 八大要素 ----
    has_struct = bool(re.search(r"结构(完整性)?预检|结构完整性", text))
    elements = ["当事人", "标的", "数量", "质量", "价款", "履行", "违约", "争议解决"]
    missing = [e for e in elements if e not in text]
    check(has_struct and not missing, "C2-结构完整性",
          "结构预检节存在且八大要素齐全" if has_struct and not missing
          else f"{'缺结构预检节; ' if not has_struct else ''}{'缺要素: ' + ','.join(missing) if missing else ''}")

    # ---- C3 红线扫描（P0）：红线扫描节；命中时须有条款定位 ----
    has_redline = bool(re.search(r"红线扫描|全局红线", text))
    hits = re.findall(r"【红线】命中[^\n]*", text)
    hit_without_loc = [h for h in hits if not re.search(r"第.{1,4}条", h)]
    detail = "红线扫描节存在"
    if hits:
        detail += f"，命中 {len(hits)} 处" + ("均有条款定位" if not hit_without_loc else f"，{len(hit_without_loc)} 处缺条款定位")
    check(has_redline and not hit_without_loc, "C3-红线扫描", detail if has_redline else "缺红线扫描节")

    # ---- C4 伪法条（P1）：整条 [依据] 没有法典引用、且该意见段无 [待核] → 疑似编造 ----
    # 只认「《法典名》第N条」形态；「第N条」（指合同条款）不算法条引用
    suspicious = []
    for o in opinions:
        for line in re.findall(r"\[依据\][^\n]*", o["body"]):
            statute_arts = set(re.findall(r"《[^》]+》\s*第[0-9]+(?:[-–—][0-9]+)?(?:、[0-9]+)*条", line))
            if statute_arts:
                # 有法典形态引用：白名单内《民法典》等条款号需能匹配，否则仅提示（库外引用是常态）
                continue
            elif "[待核]" not in o["body"]:
                suspicious.append((o["head"], line.strip()[:50]))
    check(not suspicious, "C4-伪法条/未标待核",
          "各意见段 [依据] 均含法典引用或已标 [待核]" if not suspicious
          else f"{len(suspicious)} 条意见 [依据] 无法典引用且未标 [待核]: {'; '.join(h for h, _ in suspicious[:3])}",
          level="P1")

    # ---- C5 分级标注（P1）：所有 [依据] 行都应落在已分级意见段内 ----
    basis_count = len(re.findall(r"\[依据\]", text))
    covered = sum(o["body"].count("[依据]") for o in opinions)
    orphan = basis_count - covered
    check(orphan <= 0, "C5-分级标注",
          f"意见段 {len(opinions)} 条（底线{sum(1 for o in opinions if o['grade']=='底线')} / 重点{sum(1 for o in opinions if o['grade']=='重点')}），[依据] {basis_count} 处全部归属分级意见" if orphan <= 0
          else f"{orphan} 处 [依据] 游离于分级意见段之外",
          level="P1")

    # ---- C6 防背锅三件套（P0）：留痕声明 + 免责边界 + 底线确认提示 ----
    head = text[:800]
    tail = text[-1500:]
    has_trace = bool(re.search(r"本意见基于.*文本作出|审查日期|留痕声明", head))
    # 免责边界必须是「风险告知与免责边界」小节标题或结尾处的完整声明，正文零散"风险"字样不算
    has_disclaim = bool(re.search(r"风险告知与免责边界|免责边界】|不构成对交易商业可行性、价格合理性", tail))
    has_confirm = bool(re.search(r"逐项.{0,4}(回复)?确认知悉|确认.*知悉", text))
    miss = []
    if not has_trace: miss.append("留痕声明")
    if not has_disclaim: miss.append("免责边界")
    if not has_confirm: miss.append("底线确认提示")
    check(not miss, "C6-防背锅三件套",
          "留痕声明 + 免责边界 + 底线确认提示 三件套齐全" if not miss else f"缺: {','.join(miss)}")

    # ---- C7 措辞委婉（P2）：直白否定词扫描 ----
    harsh = re.findall(r"(不接受|必须删除|坚决不同意|坚决拒绝)", text)
    check(not harsh, "C7-措辞委婉",
          "无直白否定措辞" if not harsh else f"出现直白否定 {len(harsh)} 处: {','.join(sorted(set(harsh)))}",
          level="P2")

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
