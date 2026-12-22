#!/usr/bin/env python3
"""references 完整性指纹校验——防 AI/人为静默改动知识库。

用法：
    python3 scripts/verify_references.py stamp   # 打指纹（自己改完 references 后跑一次）
    python3 scripts/verify_references.py check   # 校验（每次启动审查前跑，Step 0 接入）

设计原则：脚本不认识你、不讲情面，只认哈希。退出码 0=一致 1=不一致 2=无基线。
"""
import hashlib, json, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "references"
FP = BASE / ".fingerprint.json"


def collect():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(BASE.iterdir())
            if p.suffix in (".md", ".json") and p.name != ".fingerprint.json"}


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    now = collect()

    if cmd == "stamp":
        FP.write_text(json.dumps(now, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"已打指纹: {len(now)} 个文件 -> {FP.name}")
        return

    if cmd != "check":
        print("用法: verify_references.py [stamp|check]")
        sys.exit(2)

    if not FP.exists():
        print("无指纹基线，先跑一次 stamp 建立")
        sys.exit(2)

    base = json.loads(FP.read_text(encoding="utf-8"))
    changed = [k for k in now if k in base and now[k] != base[k]]
    added = [k for k in now if k not in base]
    removed = [k for k in base if k not in now]

    if not (changed or added or removed):
        print(f"✓ references 完整性通过（{len(now)} 个文件与基线一致）")
        sys.exit(0)

    for k in changed:
        print(f"✗ 被修改: {k}")
    for k in added:
        print(f"+ 新增: {k}")
    for k in removed:
        print(f"- 被删除: {k}")
    print("\n若是自己改的 → 跑 stamp 更新基线；若不是 → 检查改动来源再继续审查")
    sys.exit(1)


if __name__ == "__main__":
    main()
