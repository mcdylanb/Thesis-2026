#!/bin/bash
# Seeds x scenarios on the 4.8 m layout with TechHub-fitted physics.
set -e
S="$1"; PY="$2"; L=layouts/techhub_trial_4p8.yaml
cd "$S/code"
for seed in 1 2 3 4 5; do
  for sc in normal dropout phone; do
    d="$S/runs/$sc/s$seed"; rm -rf "$d"; mkdir -p "$d"
    $PY -m gateway.sim --layout $L --out "$d/sim" --session calibration --seed $seed > "$d/sim_cal.log" 2>&1
    case $sc in
      normal)  extra="" ;;
      dropout) extra="--dropout A3:10-30" ;;
      phone)   extra="--target phone" ;;
    esac
    $PY -m gateway.sim --layout $L --out "$d/sim" --session test --seed $((seed+100)) $extra > "$d/sim_test.log" 2>&1
    $PY -m gateway.sniper --sim "$d/sim" --layout $L --out "$d/eval" --min-stability 0 --seed $seed > "$d/eval.log" 2>&1
    echo "$sc s$seed done"
  done
done
