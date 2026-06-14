# AIDD

AIDD contains the CIDD reproduction workflow while treating OpenBioMed as an
external Python dependency.

## Install

Install OpenBioMed first in the same environment, then install AIDD:

```bash
cd /path/to/OpenBioMed
pip install -e .

cd /path/to/aidd
pip install -e .
python -c "import aidd; print(aidd.__version__)"
```

For tests:

```bash
pip install -e ".[test]"
pytest -q
```

## Data

Do not place data inside the package. Pass data paths through CLI arguments or
environment variables:

```bash
export AIDD_DATA_ROOT=/path/to/crossdocked/test_set
export AIDD_OUTPUT_DIR=/path/to/results
```

`CIDD_DATA_ROOT` is also accepted for compatibility and mapped internally to
the AIDD runtime config.

The benchmark input is a `.pt` or `.json` file containing records with:

```json
{"ligand_filename": "pocket_dir/ref_ligand.sdf", "smiles": "CCO"}
```

## Dry Run

Dry-run validates paths, loads records, uses mock LLM/docking/interaction
analysis, and writes mock result JSON:

```bash
python scripts/bench_crossdocked.py \
  --data-root "$AIDD_DATA_ROOT" \
  --input /path/to/records.json \
  --output-dir "$AIDD_OUTPUT_DIR" \
  --max-samples 1 \
  --dry-run
```

## Real Benchmark

Real runs require OpenBioMed plus scientific tools such as RDKit, Vina, Meeko,
OpenBabel, AutoDockTools, PDB2PQR, and PLIP. They also require an LLM key.

Examples:

```bash
export DEEPSEEK_API_KEY=sk-...
python scripts/bench_crossdocked.py \
  --data-root "$AIDD_DATA_ROOT" \
  --input /path/to/init_mols.pt \
  --output-dir "$AIDD_OUTPUT_DIR" \
  --max-samples 10 \
  --seed 2025
```

Supported LLM identifiers include `deepseek-*`, `glm-*`, `openai-*`,
`azure-*`, and `volcengine-*`.

## Import Boundaries

CIDD code imports OpenBioMed only through `aidd.adapters.openbiomed` and the
metric wrapper in `aidd.metrics.reasonability`. Optional Vina/OpenBabel/PLIP
dependencies are imported only when the corresponding real backend is called.
