#!/usr/bin/env bash
# Verify the take-home environment end to end. Safe to run any time.
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

GATEWAY_URL="https://take-home-automation.vercel.app"
EXPECTED_HARBOR="0.26.0"
FAILED=0

ok()   { printf '[ok]   %s\n' "$1"; }
fail() { printf '[FAIL] %s\n       fix: %s\n' "$1" "$2"; FAILED=1; }
warn() { printf '[warn] %s\n' "$1"; }

# 1. Inside the dev container?
if [ "${TAKE_HOME_DEVCONTAINER:-}" = "1" ]; then
  ok "you are inside the dev container"
else
  fail "you are not inside the dev container" "open this folder in VS Code, then use 'Reopen in Container'"
  echo "Stopped. The other checks work only inside the container."
  exit 1
fi

# 2. Docker daemon (docker-in-docker)
if docker info >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  ok "the Docker daemon and Compose v2 are available"
else
  fail "Docker does not work inside the container" "make sure that Docker Desktop runs, then use 'Rebuild Container' (Cmd/Ctrl-Shift-P)"
fi

# 2b. Docker can close the network of a trial. This is the same kernel check
# that Harbor 0.26.0 runs. Without it, Harbor refuses a task with
# network_mode = "no-network".
EGRESS_PROBE_IMAGE="alpine:3.23.4@sha256:5b10f432ef3da1b8d4c7eb6c487f2f5a8f096bc91145e68878dd4a5019afde11"
if docker run --rm "$EGRESS_PROBE_IMAGE" sh -c "if [ ! -f /proc/config.gz ]; then exit 0; fi; zcat /proc/config.gz 2>/dev/null | grep -qE '^CONFIG_NFT_FIB_INET=[ym]'" >/dev/null 2>&1; then
  ok "Docker can run a task with no network"
else
  fail "Docker cannot close the network of a trial" "update Docker Desktop, then use 'Rebuild Container'. If it still fails, send us the output of this script"
fi

# 3. Harbor installed at the pinned version
if command -v harbor >/dev/null 2>&1; then
  HV="$(harbor --version 2>/dev/null | tr -d '[:space:]')"
  if [ "$HV" = "$EXPECTED_HARBOR" ]; then
    ok "harbor $HV is on PATH"
  else
    fail "the harbor version is '$HV', but it must be $EXPECTED_HARBOR" "run this again: bash .devcontainer/post-create.sh"
  fi
else
  fail "harbor is not on PATH" "run bash .devcontainer/post-create.sh again, then open a new terminal"
fi

# 4. .env hygiene
if [ ! -f .env ]; then
  fail "the .env file is not there" "run cp .env.example .env, then paste your API key (it starts with thg_)"
else
  if grep -q $'\r' .env; then
    fail ".env has Windows (CRLF) line endings" "save it again with LF line endings, because a trailing \\r makes the gateway return 401"
  fi
  set -a; . ./.env 2>/dev/null; set +a
  if [ -z "${TAKE_HOME_TOKEN:-}" ] || [ "${TAKE_HOME_TOKEN:-}" = "thg_paste_your_token_here" ]; then
    fail "TAKE_HOME_TOKEN is empty or is still the placeholder" "paste your personal API key (it starts with thg_) into .env"
  else
    case "$TAKE_HOME_TOKEN" in
      thg_*) ok ".env is there and the API key is set" ;;
      *)     warn "the API key does not start with thg_. Make sure that you pasted the correct value" ;;
    esac
  fi
fi

# 5. Live gateway auth probe (1-token request, same wiring the agent uses)
if [ -n "${TAKE_HOME_TOKEN:-}" ] && [ "${TAKE_HOME_TOKEN:-}" != "thg_paste_your_token_here" ]; then
  out="$(mktemp)"
  code=$(curl -sS -o "$out" -w '%{http_code}' --max-time 30 \
    -X POST "$GATEWAY_URL/v1/messages" \
    -H "x-api-key: ${TAKE_HOME_TOKEN}" \
    -H "anthropic-version: 2023-06-01" \
    -H "content-type: application/json" \
    -d '{"model":"claude-sonnet-5-6","max_tokens":1,"messages":[{"role":"user","content":"ping"}]}' \
    2>/dev/null)
  case "$code" in
    200) ok "the gateway accepted the API key" ;;
    401|403) fail "the gateway rejected the API key (HTTP $code)" "make sure that .env has no typo and no extra spaces. If the problem continues, ask us for a new API key" ;;
    *) fail "the gateway check failed (HTTP ${code:-timeout})" "there is a network or gateway problem. Response: $(head -c 200 "$out" 2>/dev/null)" ;;
  esac
  rm -f "$out"
fi

# 6. Disk space (this is the docker-in-docker volume's filesystem)
avail_gb=$(df -Pk / | awk 'NR==2 {printf "%d", $4/1024/1024}')
if [ "${avail_gb:-0}" -lt 10 ]; then
  warn "only ${avail_gb} GB is free, but trials can need 10 GB. To get space back, run: docker system prune -af"
else
  ok "${avail_gb} GB of disk space is free"
fi

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All checks passed. Run the sample task with this command:"
  echo "  harbor run -p restaurant-weekly-cost-control-audit -a claude-code -m claude-sonnet-5-6"
else
  echo "Some checks failed. Do the fixes above."
  exit 1
fi
