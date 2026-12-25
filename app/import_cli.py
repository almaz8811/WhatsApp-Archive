import sys, json, shutil, hashlib
from pathlib import Path
from datetime import datetime
sys.path.insert(0, str(Path(__file__).parent))
from importer import extract_zip, parse_export
import sqlite3

ROOT=Path(__file__).resolve().parent.parent
CFG=json.loads((ROOT/"config.json").read_text(encoding="utf-8"))
DB=ROOT/CFG["database"]; MEDIA=ROOT/CFG["media_dir"]; IMPORTS=ROOT/CFG["imports_dir"]; BACKUPS=ROOT/CFG["backups_dir"]
if len(sys.argv)<2:
    print("Использование: import.bat путь_к_экспорту.zip"); raise SystemExit(2)
zip_path=Path(sys.argv[1])
if not zip_path.is_file(): print("Файл не найден:",zip_path); raise SystemExit(2)
MEDIA.mkdir(exist_ok=True); IMPORTS.mkdir(exist_ok=True); BACKUPS.mkdir(exist_ok=True)
txt, media_map, _=extract_zip(zip_path,MEDIA,IMPORTS)
msgs=parse_export(txt,media_map); name=txt.stem.replace("WhatsApp Chat with ","").strip()
if DB.exists(): shutil.copy2(DB,BACKUPS/("archive_"+datetime.now().strftime("%Y%m%d_%H%M%S")+".db"))
con=sqlite3.connect(DB); con.execute("PRAGMA journal_mode=DELETE"); con.execute("PRAGMA synchronous=FULL")
con.executescript("""CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY,name TEXT UNIQUE,created_at TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,chat_id INTEGER,timestamp TEXT,sender TEXT,body TEXT,media_path TEXT,media_type TEXT,fingerprint TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS idx_messages_chat_time ON messages(chat_id,timestamp,id);""")
con.execute("INSERT OR IGNORE INTO chats(name,created_at) VALUES(?,?)",(name,datetime.now().isoformat(sep=" ")))
cid=con.execute("SELECT id FROM chats WHERE name=?",(name,)).fetchone()[0]
added=0
for m in msgs:
    fp=hashlib.sha256("\x1f".join([name,m["timestamp"],m["sender"],m["text"],m["media_path"] or ""]).encode("utf-8",errors="replace")).hexdigest()
    cur=con.execute("INSERT OR IGNORE INTO messages(chat_id,timestamp,sender,body,media_path,media_type,fingerprint) VALUES(?,?,?,?,?,?,?)",(cid,m["timestamp"],m["sender"],m["text"],m["media_path"],m["media_type"],fp))
    added+=cur.rowcount
con.commit(); con.close()
print(f"Чат: {name}\nРаспознано: {len(msgs)}\nДобавлено: {added}\nДубликатов пропущено: {len(msgs)-added}")
