#!/usr/bin/env sh
# Sunucu iç durumu (PRE_PHASE3 B1). Cron ile 5 dakikada bir çalışır (docs/ops.md → İzleme):
#   */5 * * * * root cd /opt/launch-check && sh scripts/healthwatch.sh
#
# Kontroller: disk doluluğu, yeni OOM olayı (/proc/vmstat oom_kill sayacı), container yeniden
# başlaması / durması / sağlıksız olması, /api/health durumu ve ana sayfa (sitenin herkese açık
# adresinden, Caddy dahil). Uyarı kanalları (ikisi de isteğe bağlı, ikisi de olabilir):
# - Healthchecks.io (LC_HEARTBEAT_HEALTHWATCH_URL, ücretsiz, e-posta): her çalışmada sorun yoksa
#   "iyiyim" ping'i, sorun varsa sorunların listesiyle "/fail" ping'i. Sunucu tamamen çökerse ping
#   hiç gelmez ve Healthchecks süre dolunca uyarır: dış izleme servisi gerekmez (karar 2026-12-02).
# - Telegram (LC_ALERT_TELEGRAM_BOT_TOKEN + _CHAT_ID): sorun ilk görüldüğünde uyarı, sürerse
#   REMIND_S'de bir hatırlatma, düzelince "düzeldi" mesajı.
# İkisi de yoksa sadece ekrana yazar.
#
# Test için ortam değişkenleriyle değiştirilebilir: ENV_FILE, STATE_DIR, DOCKER, VMSTAT, DISK_PATH,
# HEALTH_URL, HOME_URL, SEND (mesajı göndermek yerine çalıştırılacak komut).
set -eu

ENV_FILE="${ENV_FILE:-.env}"
STATE_DIR="${STATE_DIR:-/var/lib/launchcheck-healthwatch}"
DOCKER="${DOCKER:-docker}"
VMSTAT="${VMSTAT:-/proc/vmstat}"
DISK_PATH="${DISK_PATH:-/}"
DISK_LIMIT="${DISK_LIMIT:-80}"
REMIND_S="${REMIND_S:-21600}"
PROJECT="${PROJECT:-launch-check}"

val() {
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- \
    | sed -e 's/[[:space:]]#.*$//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

DOMAIN=$(val DOMAIN)
HEALTH_URL="${HEALTH_URL:-https://${DOMAIN:-localhost}/api/health}"
HOME_URL="${HOME_URL:-https://${DOMAIN:-localhost}/tr}"
HC_URL=$(val LC_HEARTBEAT_HEALTHWATCH_URL)
TOKEN=$(val LC_ALERT_TELEGRAM_BOT_TOKEN)
CHAT=$(val LC_ALERT_TELEGRAM_CHAT_ID)
HOST=$(hostname 2>/dev/null || echo sunucu)

mkdir -p "$STATE_DIR"
issues=$(mktemp)
trap 'rm -f "$issues"' EXIT

issue() { echo "$1|$2" >>"$issues"; }  # anahtar|mesaj

# --- Disk
used=$(df -P "$DISK_PATH" | awk 'NR==2 {gsub("%", "", $5); print $5}')
if [ "${used:-0}" -gt "$DISK_LIMIT" ]; then
  issue disk "Disk %${used} dolu (sınır %${DISK_LIMIT}). Eski imajlar: docker system prune -a"
fi

# --- OOM: çekirdeğin oom_kill sayacı arttıysa bir süreç bellek yetmezliğinden öldürüldü
oom_now=$(awk '$1 == "oom_kill" {print $2}' "$VMSTAT" 2>/dev/null || echo 0)
oom_before=$(cat "$STATE_DIR/oom_kill" 2>/dev/null || echo "$oom_now")
echo "${oom_now:-0}" >"$STATE_DIR/oom_kill"
if [ "${oom_now:-0}" -gt "${oom_before:-0}" ]; then
  issue "oom-$oom_now" "Bellek yetmezliği: $((oom_now - oom_before)) süreç öldürüldü (dmesg | grep -i oom)"
fi

# --- Container'lar: durmuş, sağlıksız veya yeniden başlamış
$DOCKER ps -a --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Names}}' 2>/dev/null \
  | while IFS= read -r name; do
    [ -n "$name" ] || continue
    info=$($DOCKER inspect -f '{{.State.Status}} {{.RestartCount}} {{.State.OOMKilled}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$name" 2>/dev/null || echo "missing 0 false none")
    # shellcheck disable=SC2086
    set -- $info
    status=$1 restarts=$2 oomkilled=$3 health=$4
    before=$(cat "$STATE_DIR/restarts-$name" 2>/dev/null || echo "$restarts")
    echo "$restarts" >"$STATE_DIR/restarts-$name"
    if [ "$status" != "running" ]; then
      issue "down-$name" "$name çalışmıyor (durum: $status)"
    elif [ "$health" = "unhealthy" ]; then
      issue "unhealthy-$name" "$name sağlıksız (healthcheck)"
    fi
    if [ "$restarts" -gt "$before" ]; then
      extra=""
      [ "$oomkilled" = "true" ] && extra=" (bellek yetmezliği)"
      issue "restart-$name-$restarts" "$name yeniden başladı$extra; toplam $restarts kez"
    fi
  done

# --- Uygulama: /api/health (db, redis, worker'lar)
health=$(curl -sk --max-time 10 "$HEALTH_URL" 2>/dev/null || true)
case "$health" in
  *'"status":"ok"'*) ;;
  "") issue health "/api/health yanıt vermiyor ($HEALTH_URL)" ;;
  *) issue health "/api/health durumu ok değil: $(printf '%s' "$health" | cut -c1-200)" ;;
esac

# --- Ana sayfa: web servisi ve Caddy dışarıdan açılıyor mu
home=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 10 "$HOME_URL" 2>/dev/null || true)
case "$home" in
  200) ;;
  *) issue home "Ana sayfa açılmıyor (HTTP ${home:-yanıt yok}, $HOME_URL)" ;;
esac

# --- Gönderim
send() {
  if [ -n "${SEND:-}" ]; then
    $SEND "$1"
  elif [ -n "$TOKEN" ] && [ -n "$CHAT" ]; then
    # Token ps çıktısında görünmesin diye URL curl'e stdin'den (-K -) verilir
    printf 'url = "https://api.telegram.org/bot%s/sendMessage"\n' "$TOKEN" \
      | curl -s --max-time 10 -K - --data-urlencode "chat_id=$CHAT" --data-urlencode "text=$1" >/dev/null \
      || echo "Telegram'a gönderilemedi"
  fi
  echo "$1"
}

now=$(date +%s)
active="$STATE_DIR/active"
touch "$active"
new_active=$(mktemp)

while IFS='|' read -r key message; do
  [ -n "$key" ] || continue
  echo "$key" >>"$new_active"
  last=$(grep -E "^$key " "$active" | awk '{print $2}' | tail -n 1)
  if [ -z "$last" ]; then
    send "⚠️ $HOST: $message"
    echo "$key $now" >>"$new_active.ts"
  elif [ $((now - last)) -ge "$REMIND_S" ]; then
    send "⏰ $HOST (sürüyor): $message"
    echo "$key $now" >>"$new_active.ts"
  else
    echo "$key $last" >>"$new_active.ts"
  fi
done <"$issues"

# Düzelenler
while read -r key _; do
  [ -n "$key" ] || continue
  if ! grep -qx "$key" "$new_active" 2>/dev/null; then
    case "$key" in
      oom-* | restart-*) ;;  # tek seferlik olaylar için "düzeldi" mesajı yok
      *) send "✅ $HOST: düzeldi ($key)" ;;
    esac
  fi
done <"$active"

if [ -f "$new_active.ts" ]; then mv "$new_active.ts" "$active"; else : >"$active"; fi
rm -f "$new_active"
[ -s "$issues" ] || echo "Tamam: sorun yok."

# --- Healthchecks: her çalışmada durum bildirilir (ping URL'si ps çıktısında görünmesin: -K -)
if [ -n "$HC_URL" ]; then
  if [ -s "$issues" ]; then
    printf 'url = "%s/fail"\n' "$HC_URL" \
      | curl -fsS --max-time 10 -K - --data-binary "$(cut -d'|' -f2- "$issues")" -o /dev/null \
      || echo "Healthchecks'e gönderilemedi"
  else
    printf 'url = "%s"\n' "$HC_URL" | curl -fsS --max-time 10 -K - -o /dev/null \
      || echo "Healthchecks'e gönderilemedi"
  fi
fi
