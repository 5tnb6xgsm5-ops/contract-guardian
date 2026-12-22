# evals/ — contract-guardian 评测与进化目录

> 参照 legal-research v2.17 evals/ 结构。本目录用于记录真实使用中的失败案例，驱动 skill 进化。

## 目录结构

```
evals/
├── README.md              ← 本文件
├── experiments.jsonl      ← 每次评测的实验记录（一行一条）
├── gt-cases/              ← Ground Truth 案例库（积到 5+ case 后转 GT；未建时该目录可不存在）
└── results.tsv            ← 评测结果汇总（可选，后期添加）
```

## experiments.jsonl 格式

每行一条 JSON 记录：

```json
{
  "case_id": "case-001",
  "date": "2026-09-06",
  "input_summary": "买卖合同审查，供货方立场",
  "contract_type": "买卖",
  "failure_type": "SkillDefect|ModelError|UserError",
  "failure_desc": "具体问题描述",
  "expected": "期望的正确行为",
  "severity": "P0|P1|P2",
  "status": "open|fixed|wontfix",
  "fix_version": "修复版本号（如 v2.9.0）"
}
```

## 使用规则

1. **问题记录格式**："出问题了。contract-guardian 在处理 {任务} 时，{哪里不对}。正确的应该是 {期望}。"
2. **积到 5+ case** → 转 GT case → 触发 skill-evolver 重进化
3. **高频优先**：买卖/租赁合同审查的 case 优先记录
4. **非阻断**：记录失败不影响当前交付，但必须在 BLOCKED.md 或本目录留痕

## 与 BLOCKED.md 的分工

| 场景 | 记录位置 |
|------|---------|
| 执行中发现的超范围问题（如配置不一致、文档瑕疵） | `BLOCKED.md` |
| 审查逻辑失败案例（如定性错误、漏扫红线、法条编造） | `evals/experiments.jsonl` |
