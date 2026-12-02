#!/usr/bin/env sh
# Yedekten geri yükleme (PRE_PHASE3 B2). Ayrıntılı adımlar: docs/ops.md → Yedek → Geri yükleme.
#
#   sh scripts/restore.sh [yedek-dosyası-adı | dosya-yolu]
#   AGE_IDENTITY=<age-gizli-anahtar-dosyası> sh scripts/restore.sh [...]   # şifreli (.age) yedek
#
# Yedek adı verilmezse en yenisi seçilir. Kaynak: sunucudaki klasör (REMOTE ya da .env'deki
# LC_BACKUP_LOCAL_DIR), yoksa R2 (LC_BACKUP_S3_*). Şifreli yedek için age gizli anahtarı gerekir
# (sunucuda durmaz; geri yükleme sırasında getirilip sonra silinir). Hedef: çalışan launch-check
# postgres container'ı. Mevcut tablolar silinip yedektekiyle değiştirilir (pg_restore --clean);
# sormadan önce onay ister (YES=1 ile atlanır).
set -eu

WANTED="${1:-}"
IDENTITY="${AGE_IDENTITY:-}"
ENV_FILE="${ENV_FILE:-.env}"
PROJECT="${PROJECT:-launch-check}"
RCLONE_IMAGE="${RCLONE_IMAGE:-rclone/rclone:1.69}"

die() { echo "HATA: $1" >&2; exit 1; }
val() {
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- \
    | sed -e 's/[[:space:]]#.*$//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

PG_USER=$(val POSTGRES_USER); PG_USER=${PG_USER:-launchcheck}
PG_DB=$(val POSTGRES_DB); PG_DB=${PG_DB:-launchcheck}
PG=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=postgres" | head -n 1)
[ -n "$PG" ] || die "postgres container'ı bulunamadı (proje: $PROJECT); önce: docker compose up -d postgres"

workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT

LOCAL_DIR="${REMOTE:-$(val LC_BACKUP_LOCAL_DIR)}"
if [ -f "$WANTED" ]; then
  file="$WANTED"
elif [ -n "$LOCAL_DIR" ]; then
  # Ad sıralaması = zaman sıralaması (launchcheck-<UTC zaman damgası>...)
  name=${WANTED:-$(find "$LOCAL_DIR" -maxdepth 1 \( -name 'launchcheck-*.dump' -o -name 'launchcheck-*.dump.age' \) -exec basename {} \; | sort | tail -n 1)}
  [ -n "$name" ] || die "yedek bulunamadı ($LOCAL_DIR)"
  file="$LOCAL_DIR/$name"
else
  BUCKET=$(val LC_BACKUP_S3_BUCKET)
  RCLONE_CONFIG_R2_TYPE=s3
  RCLONE_CONFIG_R2_PROVIDER=Cloudflare
  RCLONE_CONFIG_R2_ENDPOINT=$(val LC_BACKUP_S3_ENDPOINT)
  RCLONE_CONFIG_R2_ACCESS_KEY_ID=$(val LC_BACKUP_S3_ACCESS_KEY_ID)
  RCLONE_CONFIG_R2_SECRET_ACCESS_KEY=$(val LC_BACKUP_S3_SECRET_ACCESS_KEY)
  export RCLONE_CONFIG_R2_TYPE RCLONE_CONFIG_R2_PROVIDER RCLONE_CONFIG_R2_ENDPOINT \
    RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY
  rclone() {
    docker run --rm -v "$workdir:/data" \
      -e RCLONE_CONFIG_R2_TYPE -e RCLONE_CONFIG_R2_PROVIDER -e RCLONE_CONFIG_R2_ENDPOINT \
      -e RCLONE_CONFIG_R2_ACCESS_KEY_ID -e RCLONE_CONFIG_R2_SECRET_ACCESS_KEY "$RCLONE_IMAGE" "$@"
  }
  name=${WANTED:-$(rclone lsf --include 'launchcheck-*.dump.age' "r2:$BUCKET/launchcheck/" | sort | tail -n 1)}
  [ -n "$name" ] || die "R2'de yedek bulunamadı"
  rclone copy "r2:$BUCKET/launchcheck/$name" /data/
  file="$workdir/$name"
fi

echo "Geri yüklenecek: $(basename "$file") → $PG_DB (container $PG)"
if [ "${YES:-}" != "1" ]; then
  printf 'Mevcut tablolar yedektekiyle değiştirilecek. Devam? [evet/hayır] '
  read -r answer
  [ "$answer" = "evet" ] || die "iptal edildi"
fi

case "$file" in
  *.age)
    [ -f "$IDENTITY" ] || die "şifreli yedek: AGE_IDENTITY=<gizli anahtar dosyası> ver"
    command -v age >/dev/null || die "age kurulu değil"
    age -d -i "$IDENTITY" "$file" \
      | docker exec -i "$PG" pg_restore -U "$PG_USER" -d "$PG_DB" --clean --if-exists --no-owner
    ;;
  *)
    docker exec -i "$PG" pg_restore -U "$PG_USER" -d "$PG_DB" --clean --if-exists --no-owner <"$file"
    ;;
esac
echo "Geri yükleme tamam. Tarama sayısı: $(docker exec "$PG" psql -U "$PG_USER" -d "$PG_DB" -tAc 'select count(*) from scans')"
