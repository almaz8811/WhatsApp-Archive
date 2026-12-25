import json, sqlite3, shutil, hashlib, mimetypes, urllib.parse, threading
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from datetime import datetime
import sys
from email.parser import BytesParser
from email.policy import default
sys.path.insert(0, str(Path(__file__).parent))
from importer import extract_zip, parse_export

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DB = ROOT / CFG["database"]
MEDIA = ROOT / CFG["media_dir"]
IMPORTS = ROOT / CFG["imports_dir"]
BACKUPS = ROOT / CFG["backups_dir"]
STATIC = Path(__file__).parent / "static"
DB_LOCK = threading.RLock()
IMPORT_LOCK = threading.RLock()
IMPORT_STATE = {"active": False, "percent": 0, "stage": "", "filename": "", "error": None}

def set_import_progress(percent, stage, active=True, filename=None, error=None):
    with IMPORT_LOCK:
        IMPORT_STATE.update({"active": active, "percent": max(0, min(100, int(percent))),
                             "stage": stage, "error": error})
        if filename is not None:
            IMPORT_STATE["filename"] = filename

def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=DELETE")
    con.execute("PRAGMA synchronous=FULL")
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    with DB_LOCK, connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS chats(
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, timestamp TEXT NOT NULL,
            sender TEXT NOT NULL, body TEXT NOT NULL, media_path TEXT, media_type TEXT,
            fingerprint TEXT UNIQUE NOT NULL, FOREIGN KEY(chat_id) REFERENCES chats(id))""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_messages_chat_time ON messages(chat_id,timestamp,id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_messages_body ON messages(body)")
init_db()

def backup_db():
    if DB.exists():
        BACKUPS.mkdir(exist_ok=True)
        dest = BACKUPS / ("archive_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".db")
        shutil.copy2(DB, dest)

def chat_name(txt_path):
    name = txt_path.stem
    name = name.replace("_чат WhatsApp", "").replace("WhatsApp Chat with ", "")
    return name.strip() or "Импортированный чат"

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)
    def log_message(self, fmt, *args):
        print("[HTTP]", fmt % args)
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        super().end_headers()
    def send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/import-progress":
            with IMPORT_LOCK:
                return self.send_json(dict(IMPORT_STATE))
        if u.path == "/api/chats":
            with DB_LOCK, connect() as con:
                rows = con.execute("""SELECT c.id,c.name,COUNT(m.id) count,
                    MAX(m.timestamp) last_message FROM chats c LEFT JOIN messages m ON m.chat_id=c.id
                    GROUP BY c.id ORDER BY last_message DESC""").fetchall()
            return self.send_json([dict(r) for r in rows])
        if u.path == "/api/attachments":
            q = urllib.parse.parse_qs(u.query)
            try:
                chat_id = int(q.get("chat_id", ["0"])[0])
            except ValueError:
                return self.send_json({"error": "Некорректный chat_id"}, 400)
            category = q.get("category", ["media"])[0]
            if category == "files":
                type_sql = "media_type = 'documents'"
            else:
                type_sql = "media_type IN ('photos','videos','audio')"
            with DB_LOCK, connect() as con:
                rows = [dict(r) for r in con.execute(
                    f"SELECT id, timestamp, sender, body, media_path, media_type "
                    f"FROM messages WHERE chat_id=? AND media_path IS NOT NULL AND {type_sql} "
                    "ORDER BY timestamp DESC, id DESC LIMIT 5000", (chat_id,)
                ).fetchall()]
            return self.send_json(rows)
        if u.path == "/api/messages":
            q = urllib.parse.parse_qs(u.query)
            try: chat_id = int(q.get("chat_id",["0"])[0])
            except ValueError: return self.send_json({"error":"Некорректный chat_id"},400)
            search = q.get("q",[""])[0].strip()
            before = int(q.get("before",["0"])[0] or 0)
            limit = min(max(int(q.get("limit",["100"])[0]),1),300)
            sql = "SELECT * FROM messages WHERE chat_id=?"
            args = [chat_id]
            if search: sql += " AND body LIKE ?"; args.append("%"+search+"%")
            if before: sql += " AND id<?"; args.append(before)
            sql += " ORDER BY timestamp DESC,id DESC LIMIT ?"; args.append(limit)
            with DB_LOCK, connect() as con: rows = [dict(r) for r in con.execute(sql,args).fetchall()]
            rows.reverse()
            return self.send_json(rows)
        if u.path.startswith("/media/"):
            rel = urllib.parse.unquote(u.path[len("/media/"):])
            rel = rel.replace("\\", "/")
            if rel.startswith("media/"):
                rel = rel[len("media/"):]
            path = (MEDIA / rel).resolve()
            if not str(path).startswith(str(MEDIA.resolve())) or not path.is_file():
                return self.send_error(404)
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send_response(200); self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(path.stat().st_size)); self.end_headers()
            with open(path,"rb") as f: shutil.copyfileobj(f,self.wfile)
            return
        return super().do_GET()
    def do_POST(self):
        if self.path != "/api/import": return self.send_error(404)
        content_type = self.headers.get("Content-Type", "")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_json({"error":"Некорректный размер запроса."},400)
        if length <= 0 or length > 1024 * 1024 * 1024:
            return self.send_json({"error":"Пустой архив или размер запроса превышает 1 ГБ."},400)

        # Parse multipart/form-data upload. Match header names and parameters
        # case-insensitively and tolerate quoted/unquoted boundaries.
        import re
        boundary_match = re.search(r'boundary\s*=\s*(?:"([^"]+)"|([^;]+))', content_type, re.I)
        if not boundary_match:
            return self.send_json({"error":"В запросе отсутствует boundary multipart/form-data. Обновите страницу и повторите импорт."},400)
        boundary_text = (boundary_match.group(1) or boundary_match.group(2)).strip()
        boundary = boundary_text.encode("ascii", errors="strict")
        set_import_progress(0, "Передача архива…", True)
        body = self.rfile.read(length)

        filename = ""
        payload = None
        marker = b"--" + boundary
        for part in body.split(marker):
            if not part.strip(b"\r\n-"):
                continue
            head, sep, data = part.partition(b"\r\n\r\n")
            if not sep:
                head, sep, data = part.partition(b"\n\n")
            if not sep:
                continue
            disposition = re.search(rb'content-disposition\s*:\s*form-data\s*;([^\r\n]+)', head, re.I)
            if not disposition:
                continue
            params = disposition.group(1)
            name_match = re.search(rb'(?:^|;)\s*name\s*=\s*(?:"([^"]*)"|([^;\s]+))', params, re.I)
            if not name_match:
                continue
            field_name = (name_match.group(1) or name_match.group(2) or b"").decode("utf-8", errors="replace")
            if field_name != "file":
                continue
            fn_match = re.search(rb'(?:^|;)\s*filename\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^;\s]+))', params, re.I)
            if not fn_match:
                continue
            raw_filename = fn_match.group(1) or fn_match.group(2) or b""
            raw_filename = raw_filename.replace(b'\\"', b'"').replace(b'\\\\', b'\\')
            filename = raw_filename.decode("utf-8", errors="replace")
            # Remove only the CRLF immediately before the multipart boundary;
            # never strip arbitrary bytes from the ZIP payload.
            if data.endswith(b"\r\n"):
                data = data[:-2]
            elif data.endswith(b"\n"):
                data = data[:-1]
            payload = data
            break

        filename = Path(filename.replace("\\", "/")).name
        if payload is None or not filename:
            set_import_progress(0, "Ошибка импорта", False, filename, "Не найден ZIP-файл в запросе.")
            return self.send_json({"error":"Сервер получил запрос, но не нашёл поле file в multipart-форме. Проверьте, что обновлена именно папка app, затем перезапустите start.bat."},400)
        if not payload.startswith(b"PK"):
            set_import_progress(0, "Ошибка импорта", False, filename, "Файл не похож на ZIP-архив.")
            return self.send_json({"error":"Загруженный файл не похож на ZIP (нет сигнатуры PK). Возможно, выбран не ZIP-архив."},400)
        if not filename.lower().endswith(".zip"):
            set_import_progress(0, "Ошибка импорта", False, filename, "Нужен ZIP-архив экспорта WhatsApp.")
            return self.send_json({"error":"Нужен ZIP-архив экспорта WhatsApp."},400)
        IMPORTS.mkdir(exist_ok=True); MEDIA.mkdir(exist_ok=True)
        zip_path = IMPORTS / (datetime.now().strftime("%Y%m%d_%H%M%S_") + filename)
        zip_path.write_bytes(payload)
        set_import_progress(35, "Архив загружен. Распаковка файлов…", True, filename)
        try:
            def extract_progress(done, total):
                pct = 35 + int(20 * done / max(total, 1))
                set_import_progress(pct, f"Распаковка файлов: {done} из {total}", True, filename)
            txt, media_map, extracted = extract_zip(zip_path, MEDIA, IMPORTS, progress=extract_progress)
            set_import_progress(56, "Чтение и разбор переписки…", True, filename)
            def parse_progress(done, total):
                pct = 56 + int(19 * done / max(total, 1))
                set_import_progress(pct, f"Разбор сообщений: {done:,} из {total:,}".replace(",", " "), True, filename)
            msgs = parse_export(txt, media_map, progress=parse_progress)
            name = chat_name(txt)
            set_import_progress(76, "Сохранение сообщений в базу данных…", True, filename)
            backup_db()
            added = 0
            total_msgs = len(msgs)
            with DB_LOCK, connect() as con:
                con.execute("INSERT OR IGNORE INTO chats(name,created_at) VALUES(?,?)",(name,datetime.now().isoformat(sep=" ")))
                chat_id = con.execute("SELECT id FROM chats WHERE name=?",(name,)).fetchone()["id"]
                for index, m in enumerate(msgs, 1):
                    canonical = "\x1f".join([name,m["timestamp"],m["sender"],m["text"],m["media_path"] or ""])
                    fp = hashlib.sha256(canonical.encode("utf-8",errors="replace")).hexdigest()
                    cur = con.execute("""INSERT OR IGNORE INTO messages
                        (chat_id,timestamp,sender,body,media_path,media_type,fingerprint)
                        VALUES(?,?,?,?,?,?,?)""",(chat_id,m["timestamp"],m["sender"],m["text"],m["media_path"],m["media_type"],fp))
                    added += cur.rowcount
                    if index % 100 == 0 or index == total_msgs:
                        pct = 76 + int(23 * index / max(total_msgs, 1))
                        set_import_progress(pct, f"Сохранение сообщений: {index:,} из {total_msgs:,}".replace(",", " "), True, filename)
            result = {"ok":True,"chat":name,"parsed":len(msgs),"added":added,"skipped":len(msgs)-added}
            set_import_progress(100, "Импорт завершён", False, filename)
            return self.send_json(result)
        except Exception as e:
            set_import_progress(0, "Ошибка импорта", False, filename, str(e))
            return self.send_json({"error":str(e)},500)

if __name__ == "__main__":
    host, port = CFG.get("host","127.0.0.1"), int(CFG.get("port",8000))
    print(f"WhatsApp Archive запущен: http://{host}:{port}")
    print("Остановить: Ctrl+C. Не закрывайте сетевой диск во время импорта.")
    try: ThreadingHTTPServer((host,port),Handler).serve_forever()
    except KeyboardInterrupt: print("\nСервер остановлен.")
