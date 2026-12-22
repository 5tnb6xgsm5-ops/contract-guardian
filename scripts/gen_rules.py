#!/usr/bin/env python3
"""contract-guardian 规则生成器 —— 红线清单单一事实源

把「本机基集（red-lines.md 13 条）+ 服务器超集扩展（red-lines-extensions.md 2 条）」
合并生成服务器消费的 `red-lines.json`，每条带 `tier` 标记（base | extension），
使两端红线清单**同源、编号连续、可追溯**。

为什么需要它：
    2026-09-11 复核发现两端红线各自独立演化（本机 13 条 / 服务器 15 条），
    属「同一产品两套分类学」。收口方式不是把两边文字改成一样，而是让服务器
    的清单**由本机生成**——本机 `references/` 是唯一可编辑源头，服务器产物是派生物。

确定性要求（重要）：
    输出**不含任何时间戳/随机量**，同一输入必得同一字节 → 才能用哈希做一致性校验。

用法：
    python3 scripts/gen_rules.py --out <path.json>     # 生成
    python3 scripts/gen_rules.py --check <path.json>   # 校验给定文件是否与重新生成的一致
"""
import argparse
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
RED_LINES_MD = BASE / "references" / "red-lines.md"
EXTENSIONS_MD = BASE / "references" / "red-lines-extensions.md"

# 小节标题 → 分组名（与 red-lines.md 的实际标题对齐）
GROUP_BY_HEADING = {
    "通用红线": "通用",
    "买卖": "买卖/供货",
    "供货": "买卖/供货",
    "租赁": "租赁",
    "扩展红线": "买卖/供货",
}

EXPECTED_BASE_COUNT = 13


def _group_of(heading: str):
    """把 ## 标题映射到分组名；无法识别返回 None（该小节的表不采集）。"""
    for key, group in GROUP_BY_HEADING.items():
        if key in heading:
            return group
    return None


def _split_row(line: str):
    """拆 markdown 表格行 → 单元格列表（去掉首尾空串）。"""
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return cells


def parse_md(path: Path, tier: str):
    """解析一份红线 markdown，返回条目列表（按出现顺序）。

    兼容两种表形：
      5 列 | # | 红线 | 扫描关键词 | 命中表现 | 法条/理由 |
      3 列 | # | 红线 | 命中表现 |
    """
    if not path.exists():
        raise FileNotFoundError(f"缺少规则文件: {path}")

    entries = []
    heading = ""
    in_fence = False

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()

        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            continue

        if not line.strip().startswith("|"):
            continue

        cells = _split_row(line)
        if not cells:
            continue
        # 表头行与分隔行跳过
        if not re.fullmatch(r"\d+", cells[0]):
            continue

        group = _group_of(heading)
        if group is None:
            continue

        no = int(cells[0])
        item = cells[1] if len(cells) > 1 else ""
        if len(cells) >= 5:
            keyword, hit, basis = cells[2], cells[3], cells[4]
        elif len(cells) == 4:
            keyword, hit, basis = cells[2], cells[3], ""
        else:  # 3 列
            keyword, hit, basis = "", cells[2] if len(cells) > 2 else "", ""

        entries.append({
            "no": no,
            "tier": tier,
            "group": group,
            "item": item,
            "keyword": keyword,
            "hit": hit,
            "basis": basis,
            # 法条锚点缺失标记：供服务器渲染时提示「引用须标 source_level=待核」
            "basis_pending": basis.strip() in ("", "待补"),
        })

    return entries


def build():
    base = parse_md(RED_LINES_MD, "base")
    ext = parse_md(EXTENSIONS_MD, "extension")

    # 校验：编号连续、基集数量恒定、不重复
    all_entries = base + ext
    nos = [e["no"] for e in all_entries]
    if len(set(nos)) != len(nos):
        dup = sorted({n for n in nos if nos.count(n) > 1})
        raise SystemExit(f"红线编号重复: {dup}")
    if nos != list(range(1, len(nos) + 1)):
        raise SystemExit(f"红线编号不连续: {nos}")
    if len(base) != EXPECTED_BASE_COUNT:
        raise SystemExit(
            f"基集条目数异常：期望 {EXPECTED_BASE_COUNT}，实际 {len(base)}"
            f"（改动基集需同步更新本脚本的 EXPECTED_BASE_COUNT 并与维护者确认）"
        )

    return {
        "meta": {
            "single_source_of_truth": "references/red-lines.md（基集）+ references/red-lines-extensions.md（服务器超集）",
            "generator": "scripts/gen_rules.py",
            "base_count": len(base),
            "extension_count": len(ext),
            "total": len(all_entries),
        },
        "red_lines": all_entries,
    }


def dumps(data) -> str:
    """稳定序列化：固定缩进、ASCII 关闭、无时间戳 → 同输入同字节。"""
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--out", help="生成到指定路径")
    g.add_argument("--check", help="校验指定文件是否与重新生成的一致")
    g.add_argument("--print", dest="do_print", action="store_true", help="打印到 stdout")
    args = ap.parse_args()

    content = dumps(build())

    if args.do_print:
        sys.stdout.write(content)
        return

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        data = build()
        print(f"已生成 {out}")
        print(f"  基集 {data['meta']['base_count']} 条 + 扩展 {data['meta']['extension_count']} 条 = {data['meta']['total']} 条")
        return

    target = Path(args.check)
    if not target.exists():
        print(f"✗ 目标不存在: {target}")
        sys.exit(1)
    actual = target.read_text(encoding="utf-8")
    if actual == content:
        print(f"✓ {target.name} 与重新生成的结果一致（基集+扩展同源）")
        sys.exit(0)
    print(f"✗ {target.name} 与重新生成的结果**不一致** —— 该文件已漂移")
    # 指出差异位置，便于定位
    a, b = actual.splitlines(), content.splitlines()
    for i in range(max(len(a), len(b))):
        la = a[i] if i < len(a) else "<缺行>"
        lb = b[i] if i < len(b) else "<缺行>"
        if la != lb:
            print(f"  首个差异在第 {i+1} 行:\n    实际: {la}\n    期望: {lb}")
            break
    sys.exit(1)


if __name__ == "__main__":
    main()
