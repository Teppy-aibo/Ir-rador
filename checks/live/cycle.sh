#!/bin/bash
# 1回分: Actionsで1分足を取り、辺を引いて図を出す
set -e; mkdir -p /tmp/live
R=teppy-aibo/ir-rador
before=$(gh api "repos/$R/actions/workflows/heavy-check.yml/runs?per_page=1" --jq '.workflow_runs[0].id')
gh api -X POST repos/$R/actions/workflows/heavy-check.yml/dispatches -f ref=${REF:-claude/project-thread-rblxgs} -f 'inputs[check]=dump1m' -f 'inputs[universe]=大型108'
for i in $(seq 1 20); do sleep 6; id=$(gh api "repos/$R/actions/workflows/heavy-check.yml/runs?per_page=1" --jq '.workflow_runs[0].id'); [ "$id" != "$before" ] && break; done
for i in $(seq 1 40); do sleep 6; st=$(gh api repos/$R/actions/runs/$id --jq .status); [ "$st" = completed ] && break; done
J=$(gh api repos/$R/actions/runs/$id/jobs --jq '.jobs[0].id')
gh api repos/$R/actions/jobs/$J/logs > /tmp/live/log.txt
grep -o 'B64:.*' /tmp/live/log.txt | sed 's/^B64://' | tr -d '\n' | base64 -d | gunzip > /tmp/live/d1m.csv
T=$(TZ=Asia/Tokyo date +%H%M); D=$(TZ=Asia/Tokyo date +%m%d); OUT=${OUT:-/mnt/project-files/charts/場中ライブ-$D}; mkdir -p "$OUT"
python3 "$(dirname "$0")/live.py" /tmp/live/d1m.csv "$OUT/辺_$T.png"
echo "FILE $OUT/辺_$T.png"
