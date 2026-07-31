from pathlib import Path

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json"}
MAX_CHARS_PER_FILE = 20_000
MAX_TOTAL_CHARS = 80_000


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    try:
        if suffix in TEXT_EXTENSIONS:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        if suffix == ".docx":
            from docx import Document

            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs)
    except Exception as e:
        return f"[could not read {path.name}: {e}]"
    return ""


def collect_text(paths: list[Path]) -> str:
    chunks = []
    total = 0
    for path in paths:
        if not path.is_file():
            continue
        text = extract_text(path)[:MAX_CHARS_PER_FILE]
        if not text.strip():
            continue
        chunk = f"--- {path.name} ---\n{text}"
        if total + len(chunk) > MAX_TOTAL_CHARS:
            break
        chunks.append(chunk)
        total += len(chunk)
    return "\n\n".join(chunks)


def list_folder_files(folder: str) -> list[Path]:
    p = Path(folder).expanduser()
    if not p.is_dir():
        return []
    supported = TEXT_EXTENSIONS | {".pdf", ".docx"}
    return [f for f in sorted(p.iterdir()) if f.is_file() and f.suffix.lower() in supported]
