#!/usr/bin/env python3
"""contract-guardian 两端一致性校验器（静态层）

回答一个问题：**本机 skill 与服务器引擎的规则/门禁基座，现在是不是同一份东西？**

背景：2026-09-11 复核发现合同审查的两端是「同一产品、两套独立实现」——
红线清单各自演化（本机 13 条 / 服务器 15 条）、门禁 6 处语义漂移。
根因不是写错，而是**没有机制能发现漂移**。本脚本就是那个机制。

检查项：
  A. 服务器 red-lines.json 与「由本机 references/ 重新生成」的结果逐字节一致
  B. 服务器 gate-spec.json 与本机 references/gate-spec.json 哈希一致
  C. 服务器 contractReview.js **不再硬编码红线清单**（防回退：改代码绕过单一事实源）
  D. 生成物内部自洽（基集 13 / 扩展 2 / 编号连续 / tier 合法）

用法：
    python3 scripts/verify_consistency.py [--server-dir <lawweekly-server 路径>]

退出码：0 全部一致；1 发现漂移（并打印首个差异与定位）。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import gen_rules  # noqa: E402  （复用生成器，保证「重新生成」与真实生成同源）

DEFAULT_SERVER_DIR = None  # 不内置本机路径；--server-dir 必填

PASSED = FAILED = 0


def check(ok, label, detail=""):
    global PASSED, FAILED
    mark = "✓" if ok else "✗"
    msg = f"  {mark} [{label}]"
    if detail:
        msg += f"  {detail}"
    print(msg)
    if ok:
        PASSED += 1
    else:
        FAILED += 1
    return ok


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server-dir", default=None,
                    help="服务器 lawweekly-server 仓库目录（必填，无默认值）")
    args = ap.parse_args()
    if not args.server_dir:
        ap.error("必须指定 --server-dir <服务器 lawweekly-server 仓库目录>（本脚本不内置默认路径）")

    server = Path(args.server_dir)
    rules_dir = server / "assets" / "rules"
    server_red_lines = rules_dir / "red-lines.json"
    server_gate_spec = rules_dir / "gate-spec.json"
    local_gate_spec = BASE / "references" / "gate-spec.json"

    print("contract-guardian 两端一致性校验（静态层）")
    print(f"  本机源: {BASE}")
    print(f"  服务端: {server}\n")

    # ---- 前置：服务端文件齐备 ----
    if not check(server.exists(), "服务端目录存在", str(server)):
        print("\n服务端目录不存在，无法校验。")
        sys.exit(1)
    if not check(server_red_lines.exists(), "服务器 red-lines.json 存在", str(server_red_lines)):
        print("\n缺少红线产物——请先运行 scripts/gen_rules.py --out <该路径> 并部署。")
        sys.exit(1)
    check(server_gate_spec.exists(), "服务器 gate-spec.json 存在", str(server_gate_spec))

    # ---- A. 红线：服务器产物 == 由本机重新生成 ----
    expected = gen_rules.dumps(gen_rules.build())
    actual = server_red_lines.read_text(encoding="utf-8")
    if check(actual == expected, "A. 红线清单与重新生成一致（单一事实源未漂移）"):
        pass
    else:
        a, b = actual.splitlines(), expected.splitlines()
        first = next((i for i in range(max(len(a), len(b)))
                      if (a[i] if i < len(a) else None) != (b[i] if i < len(b) else None)), None)
        print(f"     ⚠ 漂移已发生，首个差异在第 {first + 1} 行：")
        print(f"       服务器: {a[first] if first < len(a) else '<缺行>'}")
        print(f"       本机生成: {b[first] if first < len(b) else '<缺行>'}")
        print("       处置：回本机改 references/red-lines*.md 后重新生成；")
        print("             若服务器上的改动是有意的，须回流到本机源文件，不能只改服务器。")

    # ---- B. 门禁规格：两端哈希一致 ----
    if server_gate_spec.exists() and local_gate_spec.exists():
        h_local, h_server = sha256(local_gate_spec), sha256(server_gate_spec)
        check(h_local == h_server, "B. 门禁规格两端哈希一致",
              f"{h_local[:12]}" if h_local == h_server else f"本机 {h_local[:12]} ≠ 服务器 {h_server[:12]}")
    else:
        check(False, "B. 门禁规格两端哈希一致", "有一端文件缺失")

    # ---- C. 防回退：代码里不得再硬编码红线 ----
    cr = server / "contractReview.js"
    if cr.exists():
        src = cr.read_text(encoding="utf-8")
        # 旧硬编码特征：红线条目以 markdown 表格行的形式内嵌在 JS 字符串里
        hardcoded = re.findall(r"\|\s*\d+\s*\|\s*(?:管辖地为对方所在地或仲裁|卖方无限责任或不排除间接损失|验收无量化标准且无期限)", src)
        check(not hardcoded, "C. 服务器代码未硬编码红线清单（须读生成物）",
              "未发现硬编码" if not hardcoded else f"发现 {len(hardcoded)} 处内嵌红线，已绕过单一事实源")
        check("loadRedLines" in src, "C2. 服务器通过 loadRedLines() 读取红线产物")
        check("loadGateSpec" in src, "C3. 服务器通过 loadGateSpec() 读取门禁规格")
    else:
        check(False, "C. 服务器代码未硬编码红线清单", f"找不到 {cr}")

    # ---- D. 生成物自洽 ----
    data = json.loads(actual) if actual else {}
    rl = data.get("red_lines", [])
    base = [r for r in rl if r.get("tier") == "base"]
    ext = [r for r in rl if r.get("tier") == "extension"]
    check(len(base) == 13, "D1. 基集 13 条", f"实际 {len(base)}")
    check(len(ext) >= 2, "D2. 服务器超集已标注", f"实际 {len(ext)}")
    check([r.get("no") for r in rl] == list(range(1, len(rl) + 1)), "D3. 红线编号连续")
    check(all(r.get("tier") in ("base", "extension") for r in rl), "D4. 每条红线均有合法 tier")

    print(f"\n{'=' * 56}")
    print(f"一致性校验: {PASSED} 通过 / {FAILED} 失败")
    if FAILED:
        print("⚠ 两端基座已漂移——按各行提示处置后再交付。")
    sys.exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
