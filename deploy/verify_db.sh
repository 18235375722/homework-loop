#!/usr/bin/env bash
cd /opt/homework-loop
/opt/homework-loop/.venv/bin/python - <<'PY'
import sqlite3
c = sqlite3.connect("/opt/homework-loop/server/data/app.db")
it = {r[1] for r in c.execute("PRAGMA table_info(items)")}
sb = {r[1] for r in c.execute("PRAGMA table_info(subs)")}
print("items.disagree", "disagree" in it)
print("subs.summary_edited", "summary_edited" in sb)
print("subs", c.execute("SELECT COUNT(*) FROM subs").fetchone()[0],
      "items", c.execute("SELECT COUNT(*) FROM items").fetchone()[0])
c.close()
PY
rm -f /root/update.sh
echo cleaned