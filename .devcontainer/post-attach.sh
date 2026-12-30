#!/usr/bin/env bash
# Runs on every attach; must be fast and never fail the attach.
W="$(pwd)"
if [ ! -f "$W/.env" ] || ! grep -qE '^TAKE_HOME_TOKEN=thg_[A-Za-z0-9_-]' "$W/.env" \
   || grep -q 'thg_paste_your_token_here' "$W/.env"; then
  cat <<'MSG'
------------------------------------------------------------------
 Do one more step:
   1. cp .env.example .env      # then paste your API key (thg_...) into it
   2. Open a NEW terminal.
   3. bash scripts/doctor.sh    # checks the full setup
------------------------------------------------------------------
MSG
else
  echo "The take-home environment is ready. To check it, run: bash scripts/doctor.sh"
  echo "To run the sample task: harbor run -p restaurant-weekly-cost-control-audit -a claude-code -m claude-sonnet-5-6"
fi
exit 0
