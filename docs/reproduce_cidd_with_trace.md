# AIDD CIDD 复现脚本说明

本文档按当前仓库已有数据写成。默认使用：

```text
data_root: data/test_set
input: data/sample-20260507T084140Z-3-001/sample/crossdocked_test_vina_docked_pose_checked.pt
output_dir: results
```

复现入口脚本是：

```bash
python scripts/reproduce_cidd.py
```

脚本默认只跑 dry-run、1 个样本、1 轮，并开启 LLM trace。

## 1. 环境

进入你的环境：

```bash
conda activate /AIRvePFS/dair/conda_envs/biomed_ygb
cd /AIRvePFS/dair/ygb-data/workspace/aidd
```

确认 AIDD 可以被当前 Python 找到：

```bash
PYTHONPATH=src python -c "import aidd; print(aidd.__version__)"
```

如果 `pytest` 不存在，测试用：

```bash
python -m pip install -e ".[test]"
python -m pytest
```

真实运行还需要当前环境里能 import / 调用：

```text
torch, open_biomed, rdkit, openai, vina, meeko, openbabel/obabel, AutoDockTools, pdb2pqr30, plip
```

## 2. API 配置

脚本会自动读取仓库根目录 `.env`。选择 DeepSeek：

```bash
AIDD_LLM=deepseek-reasoner
DEEPSEEK_API_KEY=你的_key
DEEPSEEK_API_URL=https://api.deepseek.com
```

选择 GLM：

```bash
AIDD_LLM=glm-4.7-flash
ZAI_API_KEY=你的_key
GLM_API_URL=https://open.bigmodel.cn/api/paas/v4/
```

也可以临时覆盖，不改 `.env`：

```bash
python scripts/reproduce_cidd.py --dry-run --llm deepseek-reasoner
python scripts/reproduce_cidd.py --dry-run --llm glm-4.7-flash
```

## 3. Dry-run

先跑这个：

```bash
python scripts/reproduce_cidd.py
```

等价于：

```bash
python scripts/reproduce_cidd.py --dry-run
```

dry-run 不调用真实 docking、PLIP、LLM，只检查 `.pt` 输入、pipeline 和 trace 写出。

成功后会打印类似：

```json
{"output_dir": ".../results/20260609-xxxxxx", "num_records": 1, "dry_run": true}
```

输出目录里看：

```text
summary.json
pocket_name/result_0.json
pocket_name/result_0.pkl
pocket_name/molecule_0.txt
pocket_name/llm_trace_0.md
```

## 4. 真实运行

先做小规模真实调试，推荐只取 1 个 pocket、1 个 molecule、1 轮：

```bash
python scripts/reproduce_cidd.py --real --max-pockets 1 --samples-per-pocket 1 --num-workers 1 --num-rounds 1
```

CIDD 仓库 benchmark 风格：随机选 pocket，每个 pocket 抽 molecule。AIDD 现在固定使用这一种选择逻辑，不再支持直接取前 N 条 molecule。`bench_crossdocked.py` 会像 CIDD 一样调 `task_script_crossdocked.py`，并用 `--num-workers` 开进程池。下面等价于 CIDD 示例脚本里的“随机 10 个 pocket，每个 pocket 最多 100 个 molecules”，但 worker 数可以按机器/API 限流调整：

```bash
python scripts/reproduce_cidd.py --real --max-pockets 10 --samples-per-pocket 100 --num-workers 10 --num-rounds 5
```

论文式设置：每个 pocket 取 10 个 molecules，每个 molecule 跑 5 轮。若要覆盖所有 pocket，把 `--max-pockets` 设置成足够大：

```bash
python scripts/reproduce_cidd.py --real --max-pockets 999999 --samples-per-pocket 10 --num-workers 10 --num-rounds 5
```

小规模调试推荐只取 1 个 pocket、2 个 molecules：

```bash
python scripts/reproduce_cidd.py --real --max-pockets 1 --samples-per-pocket 2 --num-workers 2 --num-rounds 5
```

关闭 trace：

```bash
python scripts/reproduce_cidd.py --real --no-trace
```

如果要换输入文件或输出目录：

```bash
python scripts/reproduce_cidd.py --real --input /path/to/other.pt --output-dir /path/to/results
```

Shell 脚本也支持这些变量：

```bash
AIDD_MAX_POCKETS=10 AIDD_SAMPLES_PER_POCKET=100 AIDD_NUM_WORKERS=10 AIDD_NUM_ROUNDS=5 bash scripts/reproduce_cidd.sh real
```

每条 molecule 的输出包含两套结果：

```text
result_i.pkl   # CIDD-compatible tuple: chosen_smi, chosen_report, chosen_score, ori_smi, ori_score, failed_count
result_i.json  # AIDD structured JSON, includes candidates and trace paths
```

## 5. 结果统计

跑完一个结果目录后，用：

```bash
python scripts/evaluate_cidd_results.py results/20260609-xxxxxx
```

它会生成：

```text
evaluation_summary.json
evaluation_records.csv
```

当前 AIDD 可直接统计：

```text
ok_rate
status counts
mean ori_score / chosen_score / best_candidate_score
chosen docking improvement rate
best candidate docking improvement rate
mean candidate count
可选 RDKit 指标：QED, logP, Lipinski count
```

## 6. Trace 怎么看

开启 trace 后，每个样本一个 markdown：

```text
llm_trace_0.md
llm_trace_1.md
...
```

每次 API 调用都会实时追加：

```text
## Call 1: InteractionAgent
- sample_idx: `0`
- round: `original`
- phase: `original_interaction_analysis`

### Messages Sent To API
...

### Response
...
```

phase 含义：

```text
original_interaction_analysis  原始分子 interaction 分析
design_modification            DesignAgent 给修改方案
molecule_generation            MolGenAgent 生成 SMILES
candidate_interaction_analysis 新分子 interaction 分析
design_reflection              DesignAgent 反思
choose_final_candidate         选择最终候选
```

快速查看：

```bash
grep -n "phase:" results/*/llm_trace_0.md
grep -n "MolGenAgent" results/*/llm_trace_0.md
```

## 7. 多进程池思路

当前 `bench_crossdocked.py` 还是串行。多进程建议这样做：

```text
主进程读取 records
ProcessPoolExecutor(max_workers=N)
每个 worker 单独创建 pipeline、LLM client、trace 文件、tmp 目录
每个 worker 写 result_{idx}.json / molecule_{idx}.txt / llm_trace_{idx}.md
主进程汇总 summary.json
```

注意点：

```text
1. 不要在进程间共享 LLM client。
2. 不要让多个样本共用同一个 docking tmp 文件名。
3. 不要多个进程写同一个 llm_trace.md。
4. API 有 rate limit，建议先从 N=2 开始。
```

真正实现多进程前，建议先把 `bench_crossdocked.py` 的单样本逻辑抽成 `run_one_record(...)`，再让串行和进程池共用这个函数。
