# CIDD 到 AIDD / OpenBioMed 对照表

本文档逐文件对照
`/AIRvePFS/dair/ygb-data/workspace/CIDD/src` 与当前 AIDD 复现包的实现情况。

约束：AIDD 不应调用 OpenBioMed 中已经带有 CIDD 后缀的封装，例如
`VinaDockTaskCIDD` 或 `ComplexInteractionAnalysisCIDD`。当前策略是：基于
OpenBioMed 基础数据结构和基础 API 重新实现 CIDD 行为，包括
`Molecule`、`Protein`、`Pocket`、`Text`、`calc_mol_fragment` 等。

状态说明：

- `已实现`：AIDD 中已有对应实现。
- `OpenBioMed替代`：使用 OpenBioMed 基础 API 替代 CIDD 原实现。
- `部分实现`：只覆盖了在线生成主流程需要的部分。
- `未实现`：当前 AIDD 中没有实现。
- `暂不需要`：属于 CIDD 离线实验、辅助脚本或未被在线流程调用。

## 顶层结构对照

| CIDD 路径 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `src/__init__.py` | `src/aidd/__init__.py`，`src/aidd/cidd/__init__.py` | 已实现 | AIDD 改成 `aidd` 包结构导出。 |
| `src/config.py` | `src/aidd/config.py::CIDDConfig`，`AIDDConfig` | 已实现 | AIDD 将运行路径配置和 CIDD 生成配置拆开。 |
| `src/generation/*` | `src/aidd/cidd/*`，`src/aidd/metrics/docking.py`，`src/aidd/llm/client.py`，`src/aidd/adapters/openbiomed.py` | 已实现/部分实现 | 这是 CIDD 在线分子生成主流程。 |
| `src/evaluation/*` | `src/aidd/metrics/*`，以及部分 OpenBioMed metric API | 部分实现 | 大多数是离线评估脚本，尚未完整迁移。 |
| `src/utils/*` | OpenBioMed molecule 工具，或暂未迁移 | 部分实现 | 在线 reasonability 可借 OpenBioMed；UniMap fragment retrieval 未迁移。 |

## `src/config.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `CIDDConfig` | `src/aidd/config.py::CIDDConfig` | 已实现 | AIDD 显式增加了 LLM、温度、轮数、重试次数、随机种子、system prompt、text intent 等配置。 |

## `src/generation/agent_utils.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `send_request` | `src/aidd/llm/client.py::LLMClient.complete`，`create_llm_client` | 已实现 | AIDD 将全局请求函数改成可替换的 LLM client。 |
| `Agent` | `src/aidd/cidd/agents.py::BaseAgent` | 已实现 | 复现了 agent 上下文和 chat 行为。 |
| `Part` | `src/aidd/cidd/pipeline.py::CIDDGenerationPipeline` | 已实现 | AIDD 不再需要 CIDD 的泛用容器类，编排逻辑放进 pipeline。 |

## `src/generation/cidd_generation.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `generate_interaction_txt` | `src/aidd/metrics/docking.py::PLIPInteractionAnalyzer.analyze` | 已实现 | 基于 OpenBioMed `Protein.save_pdb()`、`Molecule.save_sdf()`，再用 `obabel` 和 PLIP 重新实现。没有调用 `ComplexInteractionAnalysisCIDD`。 |
| `iupac_2_smiles` | 无 | 未实现/暂不需要 | 在线 CrossDocked 流程未使用。 |
| `smiles_2_iupac` | 无 | 未实现/暂不需要 | 在线流程未使用。 |
| `iupac_2_smiles_api` | 无 | 未实现/暂不需要 | STOUT 网络转换不属于当前复现主链路。 |
| `iupac_2_smiles_cli` | 无 | 未实现/暂不需要 | CIDD 中硬编码 OPSIN jar 路径，未迁移。 |
| `iupac_2_smiles_all` | 无 | 未实现/暂不需要 | 只是上述未用转换函数的封装。 |
| `send_request` | `src/aidd/llm/client.py` | 已实现 | 支持 OpenAI-compatible、Azure、Volcengine、GLM、DeepSeek。 |
| `InteractionAgent.combine_pdb_files` | `src/aidd/metrics/docking.py::PLIPInteractionAnalyzer.analyze` | 已实现 | 合并 PDB 的逻辑内聚到 interaction analyzer。 |
| `InteractionAgent.analyze_inter` | `src/aidd/cidd/agents.py::InteractionAgent.analyze` + `src/aidd/metrics/docking.py` | 已实现 | 覆盖 docking、PLIP text、fragment table、fragment-residue LLM 匹配。 |
| `InteractionAgent.execute` | `src/aidd/cidd/agents.py::InteractionAgent.analyze` | 已实现 | AIDD 返回结构化 `InteractionReport`，不再返回松散 tuple。 |
| `DesignAgent.__init__` 中读取 prompt 文本文件 | `src/aidd/cidd/prompts.py` | 部分实现 | CIDD 引用的 `prior_knowledge.txt/scaffold_hopping.txt/...` 在当前仓库中不存在；AIDD 使用内置 prompt 常量替代。 |
| `DesignAgent.pocket_analysis_agent` | 无 | 未实现/暂不需要 | CIDD 主流程中该路径被注释掉。 |
| `DesignAgent.icl_summarize` | 无 | 未实现/暂不需要 | 依赖 `/drug/gaobowen/...` 硬编码历史结果路径。 |
| `DesignAgent.experience_summarize` | `src/aidd/cidd/agents.py::DesignAgent.summarize_experience` | 已实现 | 用于已有候选设计和 reflection 后的经验总结。 |
| `DesignAgent.fragment_anaylsis` | 未来可基于 `open_biomed.data.calc_mol_fragment` 扩展 | 未实现 | CIDD 这里依赖 `drugbank_frags` / UniMap-style fragment retrieval，当前 AIDD 未迁移。 |
| `DesignAgent.design` | `src/aidd/cidd/agents.py::DesignAgent.design` | 已实现/部分实现 | 主 scaffold/side-chain design prompt 已复现；AIDD 可选择注入扩展 prompt 常量。 |
| `DesignAgent.reflection` | `src/aidd/cidd/agents.py::DesignAgent.reflect` | 已实现 | 复现 reflection 角色和 prompt 结构。 |
| `DesignAgent.choose` | `src/aidd/cidd/agents.py::DesignAgent.choose` | 已实现 | 包含 CIDD 中 drug potential 和 toxic alert 选择标准。 |
| `MolGenAgent.iupac_2_smiles` | 无 | 未实现/暂不需要 | 在线流程未使用。 |
| `MolGenAgent.generate_mol` | `src/aidd/cidd/agents.py::MolGenAgent.generate` | 已实现 | 复现两阶段生成、`$$$...$$$` 解析、RDKit 合法性重试。 |
| `write_to_txt` | `src/aidd/cidd/results.py::write_cidd_trace` | 已实现 | AIDD 从结构化结果写 CIDD 风格 `molecule_{idx}.txt`。 |
| `Generation` | `src/aidd/cidd/pipeline.py::CIDDGenerationPipeline` | 已实现 | 主编排类。 |
| `Generation.new_execute_all` | `src/aidd/cidd/pipeline.py::CIDDGenerationPipeline.run` | 已实现 | AIDD 接收 OpenBioMed-like molecule/pocket 对象，而不是直接接收 `ligand_filename`。 |
| `process` | `scripts/bench_crossdocked.py::main` 循环 | 已实现 | AIDD 同时输出 JSON 和 CIDD 风格 txt trace。 |

## `src/generation/get_fragment.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `brics_decomp` | `open_biomed.data.calc_mol_fragment`，经 `src/aidd/adapters/openbiomed.py::fragment_table` 使用 | OpenBioMed替代 | AIDD 使用 OpenBioMed 基础 BRICS atom-to-fragment 分配。 |
| `fragment_graph_cutbonds` | `open_biomed.data.calc_mol_fragment` | OpenBioMed替代 | 逻辑由 OpenBioMed fragment assignment 覆盖。 |
| `frag_mol_brics` | `src/aidd/adapters/openbiomed.py::fragment_table` | 已实现/OpenBioMed替代 | 复现 CIDD prompt 需要的 atom index、atom type、坐标、fragment SMILES 表格。 |
| `ifg_detect_mol` | 无 | 未实现 | 功能团统计工具，不属于在线主流程。 |
| `frag_smi_files` | 无 | 未实现 | 离线 fragment vocabulary 生成。 |
| `ifg_detect_mol_brics` | 无 | 未实现 | 离线 BRICS + functional-group fragmentation。 |

## `src/generation/preprocess.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `load_sdf_and_add_polar_hs` | 部分对应 `Molecule.from_sdf_file`、`Protein.from_pdb_file`、`Molecule.save_sdf`、`Protein.save_pdb` | 部分实现 | AIDD 没有暴露同名预处理函数；真实输入构造在 `scripts/bench_crossdocked.py::_make_real_inputs`。 |
| `process_one_dir` | 无 | 未实现/暂不需要 | 批处理预处理工具，不在当前 benchmark 入口中使用。 |

## `src/generation/vina_eval.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `vina_dock` | `src/aidd/metrics/docking.py::CIDDVinaDockingBackend.dock` | 已实现 | 用 OpenBioMed `Molecule` / `Protein` 对象加 Vina/Meeko/OpenBabel 重实现。 |
| `vina_dock_crossdocked` | `src/aidd/metrics/docking.py::CIDDVinaDockingBackend.dock` | 已实现 | 复现 ref ligand box center、固定 20A box、3 conformers、Vina best pose。不调用 `VinaDockTaskCIDD`。 |

## `src/utils/check_reasonable.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_co_id` | `open_biomed.data.molecule.calc_mol_reasonable` 内部逻辑 | OpenBioMed替代/部分实现 | AIDD 不逐个暴露内部 helper。 |
| `get_ring_groups` | `open_biomed.data.molecule.calc_mol_reasonable` 内部逻辑 | OpenBioMed替代/部分实现 | 同上。 |
| `check_groups` | `open_biomed.data.molecule.calc_mol_reasonable` | OpenBioMed替代/部分实现 | 如果需要完全一致报告，后续可单独包装。 |
| `check_aro_cp` | `open_biomed.data.molecule.calc_mol_reasonable` | OpenBioMed替代/部分实现 | OpenBioMed 覆盖的是更粗粒度 reasonability。 |

## `src/utils/unimap_ret.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `ret_fragments` | 无 | 未实现 | 用于可选 fragment reference 路径；当前 AIDD 未迁移。 |
| `ret_fragments_debug` | 无 | 未实现 | Debug helper。 |

## `src/utils/deal_unimap_ret.py`

| CIDD 内容 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| UniMap 结果处理脚本 | 无 | 未实现/暂不需要 | 离线 fragment retrieval 数据准备脚本。 |

## `src/utils/extract_smi.sh`

| CIDD 内容 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| SMILES 抽取 shell 工具 | 无 | 未实现/暂不需要 | 离线辅助脚本。 |

## `src/evaluation/docking_vina.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `suppress_stdout` | `src/aidd/metrics/docking.py` 中使用 `contextlib.redirect_stdout` | 已实现 | 没有保留独立 decorator。 |
| `PrepLig` | `src/aidd/metrics/docking.py::CIDDVinaDockingBackend.dock` | 已实现 | 使用 Meeko/OpenBabel 内联重实现。 |
| `PrepProt` | `src/aidd/metrics/docking.py::CIDDVinaDockingBackend.dock` | 已实现 | 使用 `pdb2pqr30` 和 AutoDockTools receptor prep 内联重实现。 |
| `VinaDock` | `src/aidd/metrics/docking.py::CIDDVinaDockingBackend.dock` | 已实现 | 使用 `vina.Vina` 内联重实现。 |
| `VinaDockingTask` | `src/aidd/metrics/docking.py::CIDDVinaDockingBackend` | 已实现 | AIDD 不使用 `VinaDockTaskCIDD`，而是基于 OpenBioMed 数据对象自行复现。 |

## `src/evaluation/docking_qvina.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_random_id` | 无 | 未实现/暂不需要 | 当前主流程不走 QVina。 |
| `load_pdb` | `open_biomed.data.Protein.from_pdb_file` | OpenBioMed替代 | 用对象构造替代直接读字符串。 |
| `parse_qvina_outputs` | 无 | 未实现 | QVina 输出解析未迁移。 |
| `BaseDockingTask` | `src/aidd/metrics/docking.py::DockingBackend` protocol | 已实现/部分实现 | AIDD 使用更小的后端协议。 |
| `QVinaDockingTask` | 无 | 未实现 | 当前只支持 Vina，不支持 QVina2。 |

## `src/evaluation/scoring_func.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `is_pains` | 无 | 未实现 | AIDD 当前未暴露 PAINS 检查。 |
| `obey_lipinski` | `open_biomed.data.Molecule.calc_lipinski` | OpenBioMed替代 | 可通过 OpenBioMed molecule property 使用。 |
| `get_basic` | `Molecule.get_num_atoms`，以及 `Molecule.rdmol` 上的 RDKit 信息 | 部分实现 | 没有 AIDD 包装函数。 |
| `get_rdkit_rmsd` | `open_biomed.data.calc_mol_rmsd` | OpenBioMed替代/部分实现 | 目的相近，API 不完全相同。 |
| `get_logp` | `open_biomed.data.Molecule.calc_logp` | OpenBioMed替代 | 已有基础 API。 |
| `get_chem` | `Molecule.calc_qed/calc_sa/calc_logp/calc_lipinski` | OpenBioMed替代/部分实现 | ring-size counter 尚未包装。 |
| `get_molecule_force_field` | 无 | 未实现/暂不需要 | 低层 RDKit helper，AIDD 未使用。 |
| `get_conformer_energies` | 无 | 未实现/暂不需要 | 离线化学分析 helper。 |

## `src/evaluation/sascorer.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `readFragmentScores` | `open_biomed.data.molecule.calc_sa_score` 内部逻辑 | OpenBioMed替代 | OpenBioMed 自带 SA 实现。 |
| `numBridgeheadsAndSpiro` | `open_biomed.data.molecule.calc_sa_score` 内部逻辑 | OpenBioMed替代 | 未作为 AIDD 公共函数暴露。 |
| `calculateScore` | `open_biomed.data.molecule.calc_sa_score` | OpenBioMed替代 | |
| `processMols` | 无 | 未实现/暂不需要 | 批处理 demo/helper。 |
| `compute_sa_score` | `Molecule.calc_sa`，`calc_sa_score` | OpenBioMed替代 | |

## `src/evaluation/similarity.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `tanimoto_sim` | `open_biomed.data.molecule_fingerprint_similarity` | OpenBioMed替代 | 对应 Morgan fingerprint similarity。 |
| `tanimoto_sim_N_to_1` | 可循环调用 `molecule_fingerprint_similarity` | 部分实现 | 没有 AIDD 包装函数。 |
| `batched_number_of_rings` | 无 | 未实现 | 简单 RDKit batch helper 未迁移。 |

## `src/evaluation/atom_num.py` 和 `atom_num_config.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_space_size` | `open_biomed.data.pocket.estimate_ligand_atom_num` 内部逻辑 | OpenBioMed替代/部分实现 | OpenBioMed 有 pocket size 到 atom count 的采样逻辑。 |
| `_get_bin_idx` | `open_biomed.data.pocket.estimate_ligand_atom_num` 内部逻辑 | OpenBioMed替代/部分实现 | |
| `sample_atom_num` | `open_biomed.data.pocket.estimate_ligand_atom_num` | OpenBioMed替代 | |
| `atom_num_config` 常量 | `open_biomed.data.pocket.POCKET_CONFIG` | OpenBioMed替代 | |

## `src/evaluation/analyze.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `normalize_histogram` | 无 | 未实现 | 离线 metric helper。 |
| `coord2distances` | `open_biomed.data.Molecule.calc_distance` | OpenBioMed替代/部分实现 | OpenBioMed 可计算分子 conformer pairwise distance。 |
| `earth_mover_distance` | 无 | 未实现 | 离线分布距离 metric。 |
| `kl_divergence` | 无 | 未实现 | 离线分布距离 metric。 |
| `kl_divergence_sym` | 无 | 未实现 | 离线分布距离 metric。 |
| `js_divergence` | 无 | 未实现 | 离线分布距离 metric。 |
| `get_bond_order` | 无 | 未实现 | 低层稳定性 helper。 |
| `check_stability` | `open_biomed.data.molecule.calc_mol_reasonable` | OpenBioMed替代/部分实现 | 目的相似，但不是完全相同的 atom-valence stability 指标。 |
| `analyze_stability_for_molecules` | 无 | 未实现 | 批量离线分析。 |

## `src/evaluation/eval_bond_length.py` 和 `eval_bond_length_config.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_distribution` | 无 | 未实现 | Histogram 工具未包装。 |
| `_format_bond_type` | 无 | 未实现 | |
| `get_bond_length_profile` | `open_biomed.tasks.aidd_tasks.structure_based_drug_design.calc_bond_length_profile` | OpenBioMed替代/部分实现 | OpenBioMed 提供 profile 提取；AIDD 尚未包装。 |
| `_bond_type_str` | 无 | 未实现 | |
| `eval_bond_length_profile` | 无 | 未实现 | JS metric 未迁移。 |
| `get_pair_length_profile` | 无 | 未实现 | |
| `eval_pair_length_profile` | 无 | 未实现 | |
| `plot_distance_hist` | 无 | 未实现/暂不需要 | 画图工具。 |
| `pair_distance_from_pos_v` | 无 | 未实现 | |
| `bond_distance_from_mol` | OpenBioMed `calc_bond_length_profile` | OpenBioMed替代/部分实现 | |
| `eval_bond_length_config` 常量 | OpenBioMed 有部分 `EVAL_BOND_TYPES` / `EVAL_BOND_ANGLES` | 部分实现 | 不是完整一一迁移。 |

## `src/evaluation/eval_atom_type.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `eval_atom_type_distribution` | 无 | 未实现 | 离线分布评估 metric。 |

## `src/evaluation/eval_fg_distribution.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `identify_rdkit_fragments` | `open_biomed.data.MoleculeFragmentTool` / `calc_mol_fragment` | 部分实现 | AIDD 用 fragment label 做 prompt context，没有迁移分布统计。 |
| `process_jobs` | 无 | 未实现 | 离线 multiprocessing helper。 |
| `count_fragment_occurrences` | 无 | 未实现 | 离线 metric。 |
| `rank_fragments` | 无 | 未实现 | 离线 metric。 |

## `src/evaluation/eval_csk_distribution.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_csk` | 无 | 未实现 | Murcko scaffold distribution 未迁移。 |
| `draw_top_scaffolds` | 无 | 未实现/暂不需要 | 画图工具。 |
| `get_smi` | `src/aidd/io/dataset.py::smiles_from_record` 只覆盖输入 record | 部分实现 | 不是 ligand-file scanner。 |
| `process_jobs` | 无 | 未实现 | 离线 metric。 |

## `src/evaluation/check_aro.py` 和 `check_aro_plus.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_co_id` | `open_biomed.data.molecule.calc_mol_reasonable` 内部逻辑 | OpenBioMed替代/部分实现 | |
| `get_ring_groups` | `open_biomed.data.molecule.calc_mol_reasonable` 内部逻辑 | OpenBioMed替代/部分实现 | |
| `check_groups` | `open_biomed.data.molecule.calc_mol_reasonable` | OpenBioMed替代/部分实现 | |
| `get_fda_smis` | 无 | 未实现 | 依赖 FDA 数据集。 |
| `get_data` | 无 | 未实现 | 结果解析工具。 |
| `get_data_from_pkl` | 无 | 未实现 | 只在 `check_aro_plus.py` 中存在。 |
| `main`，`main_main` | 无 | 未实现/暂不需要 | 离线分析入口。 |

## `src/evaluation/get_qikprop.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `extract_properties` | 无 | 未实现 | QikProp 输出解析。 |
| `plot_comparisons` | 无 | 未实现/暂不需要 | 画图工具。 |
| `main` | 无 | 未实现 | 依赖外部 QikProp 工作流。 |

## `src/evaluation/cal_success_rate_with_ligprep.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `extract_properties` | 无 | 未实现 | QikProp/LigPrep 输出解析。 |
| `plot_comparisons` | 无 | 未实现/暂不需要 | 画图。 |
| `calculate_region_ratio` | 无 | 未实现 | 离线 success-region 分析。 |
| `main` | 无 | 未实现 | 依赖外部 Schrödinger/LigPrep 工作流。 |

## `src/evaluation/cal_success_rate_with_ligprep_post.py`

| CIDD 符号 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| `get_input_count` | 无 | 未实现 | 离线结果计数。 |
| `calculate_region_ratio` | 无 | 未实现 | 离线后处理。 |
| `main` | 无 | 未实现 | 离线后处理。 |
| `fda_main` | 无 | 未实现 | 离线后处理。 |

## `src/evaluation/__init__.py`

| CIDD 内容 | AIDD / OpenBioMed 对应位置 | 状态 | 说明 |
|---|---|---:|---|
| package marker | `src/aidd/metrics/__init__.py` | 已实现 | AIDD 当前只暴露部分 metrics。 |

## 当前在线主流程覆盖情况

在线 CIDD 复现主链路基本已实现：

1. 加载 CrossDocked-style records：`scripts/bench_crossdocked.py` +
   `src/aidd/io/dataset.py`。
2. 构造 OpenBioMed 基础对象：通过 `src/aidd/adapters/openbiomed.py` 调用
   `Molecule.from_smiles`、`Molecule.from_sdf_file`、`Protein.from_pdb_file`、
   `Pocket.from_protein_ref_ligand`。
3. 原始分子 interaction 分析：`CIDDGenerationPipeline.run` ->
   `InteractionAgent.analyze`。
4. docking：`CIDDVinaDockingBackend.dock`，基于 OpenBioMed 对象重新实现。
5. PLIP interaction：`PLIPInteractionAnalyzer.analyze`，基于 OpenBioMed 对象保存
   文件后重新实现。
6. fragment table：通过 `open_biomed.data.calc_mol_fragment` 实现。
7. design / generation / reflection / choose：`src/aidd/cidd/agents.py`。
8. 结构化结果和 CIDD 风格 trace：`src/aidd/cidd/results.py`。

## 当前主要缺口

1. CIDD 的离线 evaluation 脚本尚未完整迁移：atom type distribution、scaffold
   distribution、FG distribution、bond-length JS metrics、QikProp/LigPrep
   后处理等。
2. UniMap / drugbank fragment retrieval 尚未实现。
3. IUPAC / STOUT / OPSIN 转换 helper 尚未实现，因为在线主流程不使用。
4. CIDD 引用的 prompt 资源文件在当前 CIDD 仓库中缺失；AIDD 使用内置 prompt
   常量替代。
5. QVina2 路径未实现。
6. CIDD exact reasonability helper 没有逐函数暴露；当前最接近的是
   `open_biomed.data.calc_mol_reasonable`。

## 建议的下一步对比

1. 先跑 AIDD dry-run，确认生成 `summary.json`、`result_0.json` 和
   `molecule_0.txt`。
2. 用同一个 ligand/protein pair 分别跑 CIDD 和 AIDD 的真实流程。
3. 对比：
   原始 docking score、候选数量、生成 SMILES、chosen score、chosen SMILES、
   raw PLIP interaction text。
4. 如果要复现论文离线指标，再按 `src/evaluation` 文件逐个迁移到
   `src/aidd/metrics`，优先使用 OpenBioMed 基础 API。
