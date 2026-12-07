# TeacherAI evaluation (EDUCON 2027)

Evaluation materials for the paper *Harnessing the Power of Mistakes: An LLM Tutor for Personalized Practice Driven by Student Errors* (EDUCON 2027).

The paper proposes an error-driven practice loop in which an LLM acts first as a corrector and then as an adviser. The loop is implemented in TeacherAI ([sros-UNED/praxis](https://github.com/sros-UNED/praxis)). This repository contains what is needed to reproduce the evaluation of the **corrector role**: the errors flagged by the LLM compared with expert annotation, for the three labels shown to students (grammatical, orthographic, connectors).

## Contents

| Folder | What it contains |
|---|---|
| `harness/` | Evaluation code as of TeacherAI commit `379bf5de`, the commit recorded in the GPT-4o run. Its documentation is in Spanish (`harness/README.md`). `harness/variantes/` holds prompt variants tested during development. |
| `prompts/correction.txt` | The corrector prompt that was evaluated (same commit). |
| `mapping/` | Mapping of the 75 FCE error codes to the three labels (`fce_codes_to_labels.json`), with notes in Spanish. |
| `results/` | Aggregate and per-essay metrics for both models. They contain no essay text. |
| `review/` | Blind expert review of 40 flagged spans that the examiner did not mark (CSV, and notes in Spanish). |
| `docs/` | Note on run-to-run stability at temperatures 0 and 0.8 (Spanish). |

## Data

The evaluation uses the FCE corpus (v2.1) released for the BEA-2019 shared task:
<https://www.cl.cam.ac.uk/research/nl/bea2019st/>

The corpus is **not included** in this repository. Its licence allows non-commercial research and educational use but not redistribution, so the harness downloads it from the official source (`--descargar`). Any use must cite:

> Yannakoudakis, H., Briscoe, T., Medlock, B. (2011). A New Dataset and Method for Automatically Grading ESOL Texts. *Proceedings of ACL-HLT 2011*.

We used the 526 essays whose authors' first language is Spanish (398) or Catalan (128).

## Models

- `gpt-4o-2024-08-06`, through the OpenAI API.
- `RedHatAI/Llama-3.3-70B-Instruct-FP8-dynamic`, served with vLLM on a single GPU through its OpenAI-compatible endpoint.

Both runs used the same prompt and temperature 0 for the correction step. The GPT-4o run records TeacherAI commit `379bf5de`; the Llama run was made the following day on the vLLM server and did not record its commit.

## Reproducing the evaluation

The harness runs the real TeacherAI backend, so it needs a checkout of TeacherAI at the evaluated commit:

```bash
git clone https://github.com/sros-UNED/praxis.git teacherai
cd teacherai
git checkout 379bf5de
python3 -m venv teacher && . teacher/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env          # set OPENAI_API_KEY; for vLLM set LLM_BASE_URL and LLM_MODEL
python evaluacion/evaluacion.py --descargar
python evaluacion/evaluacion.py --n 526 --corpus fce --split all --l1 es,ca --etapas correccion --modelo chat_gpt
python evaluacion/evaluacion.py --n 526 --corpus fce --split all --l1 es,ca --etapas correccion --modelo vllm
```

The essays are sampled with seed 42. Results are written to `evaluacion/resultados/`.

## Licence

Code: Apache License 2.0 (see `LICENSE`). The FCE corpus is subject to its own licence and is not distributed here.
