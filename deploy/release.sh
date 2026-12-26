#!/bin/bash
# Puts a version on the server, and goes back by itself when it doesn't work (run as root):
#   bash /opt/portal/app/deploy/release.sh [commit]        without one: the newest of the branch that is on the server
# Every version stays in git; the database as it was before each of the last ten updates is in /var/backups/portal.
set -uo pipefail
umask 022                                                  # whoever starts this may have another one, and then the portal can't read its own files
main() {
APP=/opt/portal/app KEEP=/var/backups/portal DB=/var/lib/portal/data/portal.db
exec 9>/run/portal-release.lock; flock -n 9 || { echo "release: another one is running"; exit 1; }
g() { git -c safe.directory='*' -C "$APP" "$@"; }
sql() { python3 -c "import sqlite3,sys; print(sqlite3.connect('file:$DB?mode=ro',uri=True).execute(sys.argv[1]).fetchone()[0])" "$1"; }
well() { for _ in $(seq 1 "${1:-40}"); do curl -fs -m 5 http://127.0.0.1:8000/health 2>/dev/null | grep -q '"ok": *true' && return 0; sleep 1.5; done; return 1; }
# Before the site is touched: can the portal's user read the new version, and does it load?
loads() { (cd "$APP" && runuser -u portal -- env PYTHONDONTWRITEBYTECODE=1 HOME=/tmp /opt/portal/web/bin/python -c "import portal.app"); }

old=$(g rev-parse HEAD); branch=$(cat /opt/portal/branch 2>/dev/null || g branch --show-current)
echo "$branch" > /opt/portal/branch
g fetch -q origin "$branch" || { echo "release: can't fetch"; exit 1; }
new=$(g rev-parse --verify -q "${1:-FETCH_HEAD}^{commit}") || { echo "release: no such version"; exit 1; }

for _ in $(seq 1 60); do [ "$(sql "select count(*) from messages where status='typing'")" = 0 ] && break; sleep 3; done       # nobody is in the middle of an answer
install -d -m 700 "$KEEP"; copy="$KEEP/$(date -u +%Y%m%d-%H%M%S)-${old:0:7}.db"
(umask 077; python3 -c "import sqlite3; a=sqlite3.connect('$DB'); b=sqlite3.connect('$copy'); a.backup(b)") || { echo "release: no copy of the database, so no update"; exit 1; }
ls -1t "$KEEP"/*.db | tail -n +11 | xargs -r rm --
form=$(sql "pragma user_version")

g checkout -q --detach "$new" || { echo "release: can't put the files there"; exit 1; }
if [ "$(g diff --name-only "$old" "$new" -- deploy/requirements.txt)" = "" ] && ! loads; then              # with new packages it can only load after they are installed
  g checkout -q --detach "$old"; echo "release: ${new:0:7} doesn't load. The site was not touched"; exit 1
fi
bash "$APP/deploy/setup.sh" && well && { echo "release: ${new:0:7} is on"; exit 0; }

echo "release: ${new:0:7} doesn't work, back to ${old:0:7}"; journalctl -u portal -n 25 --no-pager | grep -v "HTTP/1.1" | cut -c1-300
systemctl stop portal
if [ "$(sql "pragma user_version")" != "$form" ]; then        # the old version doesn't know the new form of the database
  rm -f "$DB-wal" "$DB-shm"; install -o portal -g portal -m 600 "$copy" "$DB"; echo "release: the database is the one from before the update"
fi
g checkout -q --detach "$old" && chmod -R a+rX "$APP" && bash "$APP/deploy/setup.sh" && { well || curl -fs -m 5 -o /dev/null http://127.0.0.1:8000/; } && { echo "release: ${old:0:7} is on again"; exit 2; }
echo "release: NOTHING WORKS"; exit 3
}
main "$@"                                                  # read to its end before it starts: this file is replaced while it runs
