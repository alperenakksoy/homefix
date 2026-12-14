#!/usr/bin/env bash
# HomeFix in one command (macOS / Linux; on Windows use WSL or Git Bash).
#
#   ./homefix.sh start     Docker (Qdrant + n8n), the API (:8000) and the page (:5173), in the background
#   ./homefix.sh status    what is running, and whether n8n's workflows 04-06 are active
#   ./homefix.sh share     a temporary public https link for teammates (Cloudflare quick tunnel; Ctrl+C stops it)
#   ./homefix.sh stop      stop the API and the page (add --all to also stop Docker containers)
#   ./homefix.sh restart   stop + start (after changing the code)
#   ./homefix.sh logs      follow the API and page logs
#   ./homefix.sh workflows load n8n/workflows/04-06 into n8n (after editing them), publish and restart n8n
#
# Logs: .run/api.log and .run/web.log. First-time setup (install, index, n8n): see docs/HomeFix_Guide.pdf, chapter 8.
set -uo pipefail
cd "$(dirname "$0")"
RUN=.run; mkdir -p "$RUN"
API_URL=http://localhost:8000; WEB_URL=http://localhost:5173

green() { printf "\033[32m%s\033[0m\n" "$*"; }; red() { printf "\033[31m%s\033[0m\n" "$*"; }; dim() { printf "\033[2m%s\033[0m\n" "$*"; }
up() { curl -s -m 2 -o /dev/null "$1"; }
alive() { [ -f "$RUN/$1.pid" ] && kill -0 "$(cat "$RUN/$1.pid")" 2>/dev/null; }
wait_for() { for _ in $(seq 1 "${2:-60}"); do up "$1" && return 0; sleep 1; done; return 1; }

start_docker() {
  if ! docker info >/dev/null 2>&1; then
    dim "Starting Docker…"
    [ "$(uname)" = "Darwin" ] && open -a Docker
    for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 2; done
    docker info >/dev/null 2>&1 || { red "Docker is not running. Start Docker Desktop and try again."; exit 1; }
  fi
  docker compose up -d >/dev/null 2>&1 || { red "docker compose failed (run: docker compose up -d)"; exit 1; }
  wait_for http://localhost:6333/collections 60 && wait_for http://localhost:5678/healthz 90 \
    || { red "Qdrant or n8n did not come up (docker compose logs)"; exit 1; }
}

start() {
  [ -x .venv/bin/uvicorn ] || { red "No .venv: run the first-time setup (guide, chapter 8)."; exit 1; }
  start_docker; green "✓ Qdrant :6333 and n8n :5678"
  if up "$API_URL/health"; then dim "API already running"; else
    nohup .venv/bin/uvicorn homefix.api:app --host 0.0.0.0 --port 8000 --app-dir src \
      --timeout-graceful-shutdown 3 > "$RUN/api.log" 2>&1 < /dev/null &
    echo $! > "$RUN/api.pid"
    wait_for "$API_URL/health" 90 || { red "API did not start: see $RUN/api.log"; exit 1; }
  fi; green "✓ API :8000"
  if up "$WEB_URL"; then dim "Page already running"; else
    (cd frontend && exec nohup npm run dev > "../$RUN/web.log" 2>&1) > /dev/null 2>&1 &
    echo $! > "$RUN/web.pid"
    wait_for "$WEB_URL" 60 || { red "Page did not start: see $RUN/web.log"; exit 1; }
  fi; green "✓ Page :5173"
  echo; status; echo
  green "Open $WEB_URL   (live pipeline: $WEB_URL/architecture)"
}

status() {
  check() { if up "$2"; then green "✓ $1"; else red "✗ $1 ($2)"; fi; }
  check "Qdrant" http://localhost:6333/collections
  check "n8n" http://localhost:5678/healthz
  check "API" "$API_URL/health"
  check "Page" "$WEB_URL"
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -q n8n; then
    active=$(docker exec homefix_murag_project-n8n-1 n8n list:workflow --active=true 2>/dev/null)
    for wf in "04 - Diagnose" "05 - Assembly" "06 - Plain LLM"; do
      if echo "$active" | grep -q "$wf"; then green "✓ n8n workflow $wf active"; else red "✗ n8n workflow $wf not active (import + activate it in n8n)"; fi
    done
    echo "$active" | grep -q "02 - Diagnose Agent" && red "✗ workflow 02 is active too: deactivate it (same webhook path as 04)"
  fi
  if up "$API_URL/health"; then
    curl -s "$API_URL/rag/stats" | python3 -c "import json,sys;d=json.load(sys.stdin);c=d['collections'];print(f\"  index: {c['manuals']['points']} chunks, {c['pages']['points']} page images, {d['manuals']} manuals\")" 2>/dev/null
  fi
}

stop() {
  for svc in web api; do
    if alive $svc; then kill "$(cat "$RUN/$svc.pid")" 2>/dev/null; dim "stopped $svc"; fi
    rm -f "$RUN/$svc.pid"
  done
  # child processes (vite under npm, uvicorn workers)
  pkill -f "uvicorn homefix.api:app" 2>/dev/null; pkill -f "$PWD/frontend/node_modules" 2>/dev/null
  [ "${1:-}" = "--all" ] && docker compose stop >/dev/null 2>&1 && dim "stopped Qdrant and n8n"
  green "Stopped."
}

share() {
  command -v cloudflared >/dev/null || { red "Install cloudflared first: brew install cloudflared"; exit 1; }
  up "$WEB_URL" || { red "Start HomeFix first: ./homefix.sh start"; exit 1; }
  echo "Sharing $WEB_URL. The link works while this command, the laptop and HomeFix keep running."
  echo "A new link is created every time. Ctrl+C stops sharing."
  if [ "$(uname)" = "Darwin" ]; then caffeinate -dims cloudflared tunnel --no-autoupdate --url "$WEB_URL"
  else cloudflared tunnel --no-autoupdate --url "$WEB_URL"; fi
}

# Load the workflow files into the RUNNING workflows. Two n8n traps this avoids:
#  - a file without an "id" is imported as a NEW, inactive copy (the live one stays old);
#  - n8n 2.x runs the PUBLISHED version: an import alone changes only the draft.
workflows() {
  local C=homefix_murag_project-n8n-1 tmp
  .venv/bin/python scripts/check_workflows.py >/dev/null || { red "check_workflows.py failed: fix the Code nodes first"; return 1; }
  for pair in "04-diagnose-rag:hfRagPipeline04" "05-assembly-identify:hfAssemblyId05" "06-plain-llm:hfPlainLlm06"; do
    tmp=$(mktemp); python3 -c "import json,sys,uuid; w=json.load(open(sys.argv[1])); w['id']=sys.argv[2]; w['versionId']=str(uuid.uuid4()); json.dump(w,open(sys.argv[3],'w'))" \
      "n8n/workflows/${pair%%:*}.json" "${pair##*:}" "$tmp"
    chmod 644 "$tmp"; docker cp "$tmp" "$C:/tmp/wf.json" >/dev/null && rm -f "$tmp"
    docker exec "$C" n8n import:workflow --input=/tmp/wf.json >/dev/null 2>&1 \
      && docker exec "$C" n8n publish:workflow --id="${pair##*:}" >/dev/null 2>&1 \
      && green "✓ ${pair%%:*} loaded and published" || red "✗ ${pair%%:*} failed"
  done
  docker exec -u root "$C" rm -f /tmp/wf.json
  docker restart "$C" >/dev/null && wait_for http://localhost:5678/healthz 60 && green "✓ n8n restarted"
}

case "${1:-}" in
  start) start ;;
  status) status ;;
  stop) stop "${2:-}" ;;
  restart) stop >/dev/null; sleep 1; start ;;
  share) share ;;
  workflows) workflows ;;
  logs) tail -f "$RUN/api.log" "$RUN/web.log" ;;
  *) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
