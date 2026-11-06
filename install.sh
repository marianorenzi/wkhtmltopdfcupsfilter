#!/bin/bash
set -euo pipefail

usage() {
  echo 'Usage: sudo ./install.sh [--no-restart]'
  echo 'Optional: FILTER_DIR=/usr/lib/cups/filter CONVERSIONS_DIR=/etc/cups'
  echo 'DESTDIR=/temporary/root ./install.sh stages files without root or restart.'
}
restart=true
while (($#)); do
  case "$1" in
    --no-restart) restart=false ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 1 ;;
  esac
  shift
done
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
staging_root=${DESTDIR:-}
filter_dir=${FILTER_DIR:-/usr/lib/cups/filter}
conversions_dir=${CONVERSIONS_DIR:-/etc/cups}
if [[ "$filter_dir" != /* || "$conversions_dir" != /* || ( -n "$staging_root" && "$staging_root" != /* ) ]]; then
  echo 'Installation paths and DESTDIR must be absolute.' >&2
  exit 1
fi
if [[ -z "$staging_root" && $EUID -ne 0 ]]; then
  echo 'Root is required: sudo ./install.sh' >&2
  exit 1
fi
for dependency in bash awk bc wkhtmltopdf gs mktemp install; do
  if ! command -v "$dependency" >/dev/null; then
    echo "Missing dependency: $dependency" >&2
    exit 1
  fi
done
bash -n "$source_dir/wkhtmltopdfcupsfilter"
filter_target="$staging_root$filter_dir/wkhtmltopdfcupsfilter"
conversions_target="$staging_root$conversions_dir/wkhtmltopdf.convs"
backup_dir=''
# Backups are outside CUPS MIME directories, so their rules cannot be loaded.
for target in "$filter_target" "$conversions_target"; do
  if [[ -f "$target" ]]; then
    if [[ -z "$backup_dir" ]]; then
      install -d -m 0755 "$staging_root/var/backups"
      backup_dir=$(mktemp -d "$staging_root/var/backups/wkhtmltopdfcupsfilter.XXXXXXXX")
    fi
    cp -p -- "$target" "$backup_dir/$(basename -- "$target")"
  fi
done
install -d -m 0755 "$(dirname -- "$filter_target")" "$(dirname -- "$conversions_target")"
install -m 0755 "$source_dir/wkhtmltopdfcupsfilter" "$filter_target"
# Replace this package's entire conversion file: removes the old PDF -> PS rule
# and makes reinstalling idempotent instead of appending duplicate conversions.
install -m 0644 "$source_dir/wkhtmltopdf.convs" "$conversions_target"
if [[ -z "$staging_root" ]]; then
  chown root:root "$filter_target" "$conversions_target"
fi
printf 'Installed filter: %s\nInstalled conversions: %s\n' "$filter_target" "$conversions_target"
[[ -z "$backup_dir" ]] || printf 'Previous files saved in: %s\n' "$backup_dir"
if [[ -n "$staging_root" ]]; then
  echo 'Staging only; CUPS was not modified or restarted.'
elif [[ "$restart" == false ]]; then
  echo 'Restart CUPS to load the new conversion rules.'
elif command -v systemctl >/dev/null && [[ -d /run/systemd/system ]]; then
  systemctl restart cups.service
elif command -v service >/dev/null; then
  service cups restart
else
  echo 'Files installed. Restart CUPS manually to load the conversion rules.' >&2
  exit 1
fi
