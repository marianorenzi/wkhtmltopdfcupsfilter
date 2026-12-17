#!/bin/bash
set -euo pipefail

usage() {
  echo 'Usage: sudo ./uninstall.sh [--no-restart]'
  echo 'Optional: FILTER_DIR=/usr/lib/cups/filter CONVERSIONS_DIR=/etc/cups'
  echo 'DESTDIR=/temporary/root ./uninstall.sh removes staged files without root or restart.'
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
staging_root=${DESTDIR:-}
filter_dir=${FILTER_DIR:-/usr/lib/cups/filter}
conversions_dir=${CONVERSIONS_DIR:-/etc/cups}
if [[ "$filter_dir" != /* || "$conversions_dir" != /* || ( -n "$staging_root" && "$staging_root" != /* ) ]]; then
  echo 'Installation paths and DESTDIR must be absolute.' >&2
  exit 1
fi
if [[ -z "$staging_root" && $EUID -ne 0 ]]; then
  echo 'Root is required: sudo ./uninstall.sh' >&2
  exit 1
fi
# Only this package's files; preserve backups, printer PPDs and other filters.
rm -f -- "$staging_root$filter_dir/wkhtmltopdfcupsfilter" "$staging_root$conversions_dir/wkhtmltopdf.convs"
echo 'Removed wkhtmltopdfcupsfilter and wkhtmltopdf.convs.'
if [[ -n "$staging_root" ]]; then
  echo 'Staging only; CUPS was not modified or restarted.'
elif [[ "$restart" == false ]]; then
  echo 'Restart CUPS to reload conversion rules.'
elif command -v systemctl >/dev/null && [[ -d /run/systemd/system ]]; then
  systemctl restart cups.service
elif command -v service >/dev/null; then
  service cups restart
else
  echo 'Files removed. Restart CUPS manually to reload conversion rules.' >&2
  exit 1
fi
