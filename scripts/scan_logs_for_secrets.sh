#!/usr/bin/env sh
# Sunucudaki loglarda sızmış secret var mı? (PRE_PHASE3 R2; tek seferlik, root)
# Kullanım (repo kökünde):  sudo sh scripts/scan_logs_for_secrets.sh [.env yolu]
#
# İki tür arama yapar ve EŞLEŞEN DEĞERİ ASLA YAZDIRMAZ (sadece dosya, ne eşleşti, satır sayısı):
#   1) .env'deki gizli değerlerin kendisi (şifre, tuz, API anahtarı...) loglarda geçiyor mu
#   2) Bilinen secret biçimleri (Google AIza..., AWS, GitHub, OpenAI, özel anahtar, şifreli DB URL'si)
# Taranan yerler: Docker container logları (döndürülmüş eski dosyalar dahil) ve /var/log.
# LOG_DIRS ortam değişkeniyle değiştirilebilir (test için). Çıkış kodu: 0 temiz, 1 bulgu var.
set -eu

ENV_FILE="${1:-.env}"
LOG_DIRS="${LOG_DIRS:-/var/lib/docker/containers /var/log}"
# Değeri loglarda geçmemesi gereken .env anahtarları (tanımlı olmayanlar atlanır)
SECRET_KEYS="POSTGRES_PASSWORD LC_RATE_LIMIT_IP_SALT LC_GOOGLE_API_KEY LC_ALERT_TELEGRAM_BOT_TOKEN LC_BACKUP_S3_SECRET_ACCESS_KEY"
PATTERNS="google_api_key|AIza[0-9A-Za-z_-]{35}
aws_access_key|AKIA[0-9A-Z]{16}
github_token|gh[pousr]_[A-Za-z0-9]{36,}
openai_key|sk-(proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}
private_key|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----
db_url_with_password|postgres(ql)?(\+asyncpg)?://[^:/ ]+:[^@/ ]{6,}@"

val() {
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- \
    | sed -e 's/[[:space:]]#.*$//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

# $1 dosya, $2 grep modu (-F | -E), $3 desen → eşleşen satır sayısı (değer yazdırılmaz)
count_in() {
  case "$1" in
    *.gz) zcat -f "$1" 2>/dev/null | grep -c "$2" -e "$3" || true ;;
    *) grep -c "$2" -e "$3" "$1" 2>/dev/null || true ;;
  esac
}

list=$(mktemp)
out=$(mktemp)
trap 'rm -f "$list" "$out"' EXIT

for d in $LOG_DIRS; do
  if [ -d "$d" ]; then
    find "$d" -type f \( -name '*.log' -o -name '*.log.*' -o -name '*-json.log*' \
      -o -name 'syslog*' -o -name 'messages*' \) 2>/dev/null
  fi
done | sort -u >"$list"

total=$(wc -l <"$list" | tr -d ' ')
if [ "$total" -eq 0 ]; then
  echo "Log dosyası bulunamadı ($LOG_DIRS)."
  exit 0
fi

while IFS= read -r f; do
  for key in $SECRET_KEYS; do
    v=$(val "$key")
    # Kısa değerler (ör. varsayılan "launchcheck") yanlış alarm üretir: en az 8 karakter
    [ "${#v}" -ge 8 ] || continue
    n=$(count_in "$f" -F "$v")
    if [ "${n:-0}" -gt 0 ]; then
      echo "BULGU: .env değeri $key → $f ($n satır)" >>"$out"
    fi
  done
  printf '%s\n' "$PATTERNS" | while IFS='|' read -r name pattern; do
    n=$(count_in "$f" -E "$pattern")
    if [ "${n:-0}" -gt 0 ]; then
      echo "BULGU: desen $name → $f ($n satır)" >>"$out"
    fi
  done
done <"$list"

found=$(wc -l <"$out" | tr -d ' ')
cat "$out"
echo "Taranan dosya: $total, bulgu: $found"
if [ "$found" -gt 0 ]; then
  echo "Bulgu varsa: ilgili anahtarı/şifreyi iptal edip yenile (docs/ops.md), sonra eski logları"
  echo "sıfırla: docker compose ... up -d --force-recreate (container logları yeni dosyayla başlar)."
  exit 1
fi
echo "Temiz: loglarda .env değerleri veya bilinen secret biçimleri yok."
