#!/usr/bin/env bash
# Final evidence runs on a machine with internet access and the local Qwen model.
# Usage: bash scripts/final_runs.sh          (ProofAgent needs PROOF_JUDGE set, see .env.example)
set -eu
cd "$(dirname "$0")/.."
PY=.venv/bin/python

echo "1/6 Contract tests"
$PY evaluation/test_contracts.py

echo "2/6 Retrieval ablation (dev, held-out paraphrases, negatives)"
$PY evaluation/retrieval.py

echo "3/6 Scenario suite with Qwen3-1.7B (the submitted configuration)"
MODEL_BACKEND=hf ASR_BACKEND=commands TTS_BACKEND=portable $PY evaluation/run_scenarios.py

echo "4/6 Automated live price check (no paired host)"
WEB_PROVIDER=retailer $PY scripts/capture_live.py || echo "Retailer unreachable; try WEB_PROVIDER=brave with a key."

echo "5/6 Real recordings: PocketSphinx vs Whisper"
if [ -f evaluation/human_voice/manifest.json ]; then
  MODEL_BACKEND=hf $PY evaluation/asr_compare.py --backends commands whisper
fi

echo "6/6 ProofAgent: final version, 17 turns, 3 jurors"
if [ "${PROOF_JUDGE:-local}" = "local" ]; then
  echo "Set PROOF_JUDGE to a hosted model that differs from the agent, e.g. openai/gpt-4o-mini."
else
  MODEL_BACKEND=hf PROOF_TAG=proof_final $PY evaluation/full_harness.py
fi
(cd evidence && ../.venv/bin/proof demo --seed 42 --fixture proofagent_fixture.json --json > proofagent_scorecard.json \
  && ../.venv/bin/proof demo --seed 42 --fixture proofagent_fixture.json --report proofagent_report.md)
echo "Done. Updated files are in evidence/."
