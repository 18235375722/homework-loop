# -*- coding: utf-8 -*-
"""在本地库里造 / 删一个临时老师会话，只给截图复验用。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server import db  # noqa: E402

if sys.argv[1] == "make":
    c = db.conn()
    row = c.execute("SELECT id FROM users WHERE role='teacher' LIMIT 1").fetchone()
    c.close()
    print(db.create_session(row["id"]))
else:
    c = db.conn()
    c.execute("DELETE FROM sessions WHERE token=?", (sys.argv[2],))
    c.commit()
    c.close()
    print("deleted")