#!/usr/bin/env sh
# Günlük veritabanı yedeği (PRE_PHASE3 B2). Cron ile (docs/ops.md → Yedek):
#   30 3 * * * root cd /opt/launch-check && sh scripts/backup.sh
#
# 1) pg_dump (custom format) doğrudan `age` ile şifrelenir: şifresiz döküm diske hiç yazılmaz.
# 2) Şifreli dosya S3 uyumlu depoya (Cloudflare R2) yüklenir; rclone resmi Docker imajıyla çalışır.
# 3) KEEP_DAYS'ten (en fazla 7) eski yedekler silinir: raporlar 7 günde silindiği için yedekler daha
#    uzun tutulursa gizlilik sayfasındaki söz çiğnenir.
# 4) Başarıda LC_HEARTBEAT_BACKUP_URL'ye ping (gelmezse izleme servisi uyarır).
# Ekran görüntüleri (asset'ler) yedeğe girmez. Gizli anahtar (age identity) sunucuda DURMAZ; sadece
# genel anahtar (LC_BACKUP_AGE_RECIPIENT, "age1..." ile başlar) .env'dedir. Geri yükleme: restore.sh.
#
# Gereken: docker, age (apt-get install -y age), curl. Test için REMOTE=/yerel/klasör verilebilir.
set -eu

ENV_FILE="${ENV_FILE:-.env}"
PROJECT="${PROJECT:-launch-check}"
RCLONE_IMAGE="${RCLONE_IMAGE:-rclone/rclone:1.69}"
MAX_KEEP_DAYS=7

val() {
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- \
    | sed -e 's/[[:space:]]#.*$//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}
die() { echo "HATA: $1" >&2; exit 1; }

PG_USER=$(val POSTGRES_USER); PG_USER=${PG_USER:-launchcheck}
PG_DB=$(val POSTGRES_DB); PG_DB=${PG_DB:-launchcheck}
RECIPIENT=$(val LC_BACKUP_AGE_RECIPIENT)
KEEP_DAYS=$(val LC_BACKUP_KEEP_DAYS); KEEP_DAYS=${KEEP_DAYS:-7}
HEARTBEAT=$(val LC_HEARTBEAT_BACKUP_URL)

[ -n "$RECIPIENT" ] || die "LC_BACKUP_AGE_RECIPIENT (age genel anahtarı) .env'de yok"
command -v age >/dev/null || die "age kurulu değil: apt-get install -y age"
[ "$KEEP_DAYS" -le "$MAX_KEEP_DAYS" ] 2>/dev/null || die "LC_BACKUP_KEEP_DAYS en fazla $MAX_KEEP_DAYS olabilir (raporların saklama süresi)"

PG=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=postgres" | head -n 1)
[ -n "$PG" ] || die "postgres container'ı bulunamadı (proje: $PROJECT)"

workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT
name="launchcheck-$(date -u +%Y%m%dT%H%M%SZ).dump.age"

docker exec "$PG" pg_dump -U "$PG_USER" -d "$PG_DB" -Fc | age -r "$RECIPIENT" -o "$workdir/$name"
size=$(wc -c <"$workdir/$name" | tr -d ' ')
[ "$size" -gt 100 ] || die "yedek dosyası boş görünüyor ($size bayt)"

# Hedef: REMOTE verilmişse yerel klasör (test), yoksa R2 (rclone ortam değişkenli yapılandırma)
if [ -n "${REMOTE:-}" ]; then
  mkdir -p "$REMOTE"
  cp "$workdir/$name" "$REMOTE/"
  find "$REMOTE" -name 'launchcheck-*.dump.age' -mtime +"$((KEEP_DAYS - 1))" -delete
else
  BUCKET=$(val LC_BACKUP_S3_BUCKET)
  [ -n "$BUCKET" ] || die "LC_BACKUP_S3_BUCKET .env'de yok"
  RCLONE_CONFIG_R2_TYPE=s3
  RCLONE_CONFIG_R2_PROVIDER=Cloudflare
  RCLONE_CONFIG_R2_ENDPOINT=$(val LC_BACKUP_S3_ENDPOINT)
  RCLONE_CONFIG_R2_ACCESS_KEY_ID=$(val LC_BACKUP_S3_ACCESS_KEY_ID)
  RCLONE_CONFIG_R2_SECRET_ACCESS_KEY=$(val LC_BACKUP_S3_SECRET_ACCESS_KEY)
  RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
  export RCLONE_CONFIG_R2_TYPE RCLONE_CONFIG_R2_PROVIDER RCLONE_CONFIG_R2_ENDPOINT \
    RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY RCLONE_CONFIG_R2_NO_CHECK_BUCKET
  # Değerler komut satırında değil ortamda: `ps` çıktısında görünmez
  rclone() {
    docker run --rm -v "$workdir:/data:ro" \
      -e RCLONE_CONFIG_R2_TYPE -e RCLONE_CONFIG_R2_PROVIDER -e RCLONE_CONFIG_R2_ENDPOINT \
      -e RCLONE_CONFIG_R2_ACCESS_KEY_ID -e RCLONE_CONFIG_R2_SECRET_ACCESS_KEY \
      -e RCLONE_CONFIG_R2_NO_CHECK_BUCKET "$RCLONE_IMAGE" "$@"
  }
  rclone copy "/data/$name" "r2:$BUCKET/launchcheck/"
  rclone delete --min-age "${KEEP_DAYS}d" --include 'launchcheck-*.dump.age' "r2:$BUCKET/launchcheck/"
fi

echo "Yedek tamam: $name ($size bayt, saklama $KEEP_DAYS gün)"
if [ -n "$HEARTBEAT" ]; then
  printf 'url = "%s"\n' "$HEARTBEAT" | curl -fsS --max-time 10 -K - -o /dev/null || echo "heartbeat gönderilemedi"
fi
