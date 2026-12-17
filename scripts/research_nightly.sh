#!/usr/bin/env sh
# Gece araştırma taraması (docs/RESEARCH.md). Cron ile her gece 03:00'te çalışır:
#   0 3 * * * root cd /opt/launch-check && sh scripts/research_nightly.sh
#
# Kuyruk dosyasının (her satırda bir site) ilk LIMIT sitesini araştırma profiliyle tarar:
# güvenlik check'leri ve gizli yol yoklaması kapalı, robots.txt'e uyulur. Sonuç
# DATA_DIR/YYYY-MM-DD.json'a yazılır, taranan siteler kuyruktan çıkar ve KEEP_DAYS günden eski
# sonuçlar silinir (karar 2026-12-17: 15 gün).
#
# DEEP=1 (varsayılan) tarayıcılı Faz 2 modüllerini de çalıştırır; bunun için tarama worker-deep
# konteynerinde (Chromium orada) yapılır. DEEP=0 sadece Faz 1, worker konteynerinde.
#
# Test için ortam değişkenleriyle değiştirilebilir: DATA_DIR, QUEUE, LIMIT, KEEP_DAYS, DEEP, RUN.
set -eu

DATA_DIR="${DATA_DIR:-/var/lib/launchcheck-research}"
QUEUE="${QUEUE:-$DATA_DIR/queue.txt}"
LIMIT="${LIMIT:-3}"
KEEP_DAYS="${KEEP_DAYS:-15}"
DEEP="${DEEP:-1}"
if [ "$DEEP" = "1" ]; then
  RUN="${RUN:-docker compose exec -T worker-deep python -m launchcheck.research --deep}"
else
  RUN="${RUN:-docker compose exec -T worker python -m launchcheck.research}"
fi

mkdir -p "$DATA_DIR"
# Eski sonuçlar her çalışmada silinir, kuyruk boş olsa bile
find "$DATA_DIR" -maxdepth 1 -name '20*.json' -type f -mtime +"$KEEP_DAYS" -delete

if [ ! -s "$QUEUE" ]; then
  echo "kuyruk boş: $QUEUE"
  exit 0
fi

OUT="$DATA_DIR/$(date -u +%Y-%m-%d).json"
TMP="$OUT.tmp"
grep -v -e '^[[:space:]]*$' -e '^#' "$QUEUE" | head -n "$LIMIT" > "$DATA_DIR/tonight.txt"
# shellcheck disable=SC2086 # RUN bilinçli olarak kelimelere bölünür
$RUN --limit "$LIMIT" --file - < "$DATA_DIR/tonight.txt" > "$TMP"
mv "$TMP" "$OUT"

# Taranan siteleri kuyruktan çıkar (sıra korunur)
grep -v -x -F -f "$DATA_DIR/tonight.txt" "$QUEUE" > "$QUEUE.rest" || true
mv "$QUEUE.rest" "$QUEUE"
rm -f "$DATA_DIR/tonight.txt"
echo "yazıldı: $OUT"
