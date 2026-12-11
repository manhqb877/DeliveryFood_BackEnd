#!/usr/bin/env bash
# Auto-deploy: kéo code mới nhất của nhánh main (BackEnd + FrontEnd), có thay đổi thì build & chạy lại.
#   ./deploy.sh          → chỉ deploy khi có commit mới
#   ./deploy.sh --force  → deploy luôn
set -uo pipefail
APP=/home/ubuntu/app
BE=$APP/DeliveryFood_BackEnd
FE=$APP/DeliveryFood_FrontEnd
LOG=$APP/deploy.log
exec 9>/tmp/kltn-deploy.lock
flock -n 9 || { echo "deploy đang chạy, bỏ qua"; exit 0; }

# Trạng thái CI (GitHub Actions) của 1 commit: success | pending | failure
ci_state() {
  curl -fsS "https://api.github.com/repos/$1/commits/$2/check-runs" 2>/dev/null | python3 -c '
import sys, json
try:
    runs = json.load(sys.stdin).get("check_runs", [])
except Exception:
    print("pending"); sys.exit()
if not runs: print("success"); sys.exit()          # repo chưa có CI → cho qua
if any(r["status"] != "completed" for r in runs): print("pending")
elif all(r["conclusion"] in ("success", "skipped", "neutral") for r in runs): print("success")
else: print("failure")'
}

changed=0
for repo in "$BE" "$FE"; do
  cd "$repo" || exit 1
  git fetch -q origin main || continue
  new=$(git rev-parse origin/main)
  [ "$(git rev-parse HEAD)" = "$new" ] && continue
  # chỉ tiến lên (fast-forward), không bao giờ lùi về code cũ hơn bản đang chạy
  git merge-base --is-ancestor HEAD "$new" || continue
  slug=$(git remote get-url origin | sed -E 's#.*github.com/##; s#\.git$##')
  st=$(ci_state "$slug" "$new")
  if [ "$st" = success ] || [ "${1:-}" = "--force" ]; then
    git reset -q --hard "$new"; changed=1
  elif [ "$st" = failure ]; then
    echo "$(date '+%F %T') $slug ${new:0:7}: CI FAILED → không deploy" >> "$LOG"
  fi   # pending → đợi lượt sau
done

if [ "$changed" = 1 ] || [ "${1:-}" = "--force" ]; then
  {
    echo "===== $(date '+%F %T') deploy BE=$(git -C "$BE" rev-parse --short HEAD) FE=$(git -C "$FE" rev-parse --short HEAD)"
    cd "$BE"
    # build lần lượt (tiết kiệm RAM), rồi chạy
    COMPOSE_PARALLEL_LIMIT=2 docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml build \
      && docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml up -d --remove-orphans \
      && echo "DEPLOY OK" || echo "DEPLOY FAILED"
    docker image prune -f >/dev/null
  } >> "$LOG" 2>&1
  tail -1 "$LOG"
fi
