import re, zipfile, hashlib, shutil, unicodedata
from pathlib import Path
from datetime import datetime

# Common WhatsApp Android export prefixes:
# 31.12.2024, 23:59 - Name: message
# [31.12.24, 23:59:00] Name: message
# 12/31/24, 11:59 PM - Name: message
PREFIXES = [
    re.compile(r'^(?P<date>\d{1,2}[./-]\d{1,2}[./-]\d{2,4}),?\s+(?P<time>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[APap][Mm])?)\s+-\s+(?P<body>.*)$'),
    re.compile(r'^\[(?P<date>\d{1,2}[./-]\d{1,2}[./-]\d{2,4}),?\s+(?P<time>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[APap][Mm])?)\]\s+(?P<body>.*)$'),
]
DATE_FORMATS = [
    "%d.%m.%Y %H:%M", "%d.%m.%y %H:%M", "%d/%m/%Y %H:%M", "%d/%m/%y %H:%M",
    "%m/%d/%Y %H:%M", "%m/%d/%y %H:%M",
    "%d.%m.%Y %H:%M:%S", "%d.%m.%y %H:%M:%S", "%d/%m/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M:%S", "%m/%d/%y %H:%M:%S",
    "%m/%d/%y %I:%M %p", "%m/%d/%Y %I:%M %p",
    "%d.%m.%y %I:%M %p", "%d.%m.%Y %I:%M %p",
]

def parse_dt(date, time):
    value = f"{date} {time.strip()}"
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).isoformat(sep=" ")
        except ValueError:
            pass
    # Keep sortable-ish raw value if an uncommon locale is encountered.
    return value

def safe_name(name):
    name = unicodedata.normalize("NFKC", name).replace("\\", "/")
    return Path(name).name

def classify(name):
    ext = Path(name).suffix.lower()
    if ext in {".jpg",".jpeg",".png",".gif",".webp",".heic"}: return "photos"
    if ext in {".mp4",".mov",".3gp",".mkv",".avi"}: return "videos"
    if ext in {".opus",".ogg",".mp3",".m4a",".aac",".wav",".amr"}: return "audio"
    return "documents"

def extract_zip(zip_path, media_root, import_root, progress=None):
    extracted = Path(import_root) / (Path(zip_path).stem + "_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    extracted.mkdir(parents=True, exist_ok=True)
    media_map = {}
    txt_files = []
    with zipfile.ZipFile(zip_path) as zf:
        files = [info for info in zf.infolist() if not info.is_dir()]
        total = len(files)
        for index, info in enumerate(files, 1):
            # Prevent ZIP path traversal; flatten to basename for WhatsApp's usual export layout.
            name = safe_name(info.filename)
            if not name: continue
            target = extracted / name
            if target.exists():
                target = extracted / (target.stem + "_" + str(len(media_map)) + target.suffix)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if target.suffix.lower() == ".txt":
                txt_files.append(target)
            else:
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                category = classify(target.name)
                dest_dir = Path(media_root) / category
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / f"{digest[:20]}_{target.name}"
                if not dest.exists(): shutil.copy2(target, dest)
                media_map[target.name] = (f"media/{category}/{dest.name}", category)
            if progress and (index % 10 == 0 or index == total):
                progress(index, total)
    if not txt_files:
        raise ValueError("В ZIP не найден TXT-файл экспорта WhatsApp.")
    # Prefer the largest TXT if ZIP contains unrelated text files.
    txt = max(txt_files, key=lambda p: p.stat().st_size)
    return txt, media_map, extracted

def parse_export(txt_path, media_map, progress=None):
    raw = txt_path.read_text(encoding="utf-8-sig", errors="replace")
    lines = raw.splitlines()
    total_lines = len(lines)
    messages = []
    current = None
    for line_number, line in enumerate(lines, 1):
        match = None
        for pattern in PREFIXES:
            match = pattern.match(line)
            if match: break
        if match:
            if current: messages.append(current)
            dt = parse_dt(match.group("date"), match.group("time"))
            body = match.group("body")
            # Split sender from message at first colon; system events have no sender.
            if ": " in body:
                sender, text = body.split(": ", 1)
            else:
                sender, text = "", body
            current = {"timestamp":dt, "sender":sender.strip(), "text":text, "media_path":None, "media_type":None}
        elif current is not None:
            current["text"] += "\n" + line
        if progress and (line_number % 2000 == 0 or line_number == total_lines):
            progress(line_number, total_lines)
    if current: messages.append(current)

    for msg in messages:
        # Match attachment names mentioned in WhatsApp placeholder text.
        candidates = re.findall(r'[^\\/:*?"<>|\n]+\.(?:jpg|jpeg|png|gif|webp|heic|mp4|mov|3gp|opus|ogg|mp3|m4a|aac|wav|amr|pdf|docx?|xlsx?|pptx?)', msg["text"], re.I)
        for candidate in candidates:
            key = safe_name(candidate.strip())
            if key in media_map:
                msg["media_path"], msg["media_type"] = media_map[key]
                break
        # A media filename can also be present as a complete substring.
        if not msg["media_path"]:
            for key, (path, category) in media_map.items():
                if key.lower() in msg["text"].lower():
                    msg["media_path"], msg["media_type"] = path, category
                    break
    return messages
