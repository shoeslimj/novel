"""
services/analysis/file_parser.py

txt / docx / epub → 순수 텍스트 추출

설계 원칙:
  - 챕터 경계를 최대한 감지해서 보존
  - 불필요한 메타데이터(목차, 판권 등) 제거
  - 인코딩 오류 방어 처리
"""

from __future__ import annotations
from pathlib import Path
import re


# ────────────────────────────────────────────────────────────
#  공통 후처리
# ────────────────────────────────────────────────────────────

def _clean_text(text: str) -> str:
    """공통 텍스트 정리"""
    # 연속 공백/빈줄 정리
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    # BOM, 제어문자 제거
    text = text.replace('\ufeff', '').replace('\r\n', '\n').replace('\r', '\n')
    return text.strip()


def _detect_chapter_boundaries(text: str) -> list[tuple[int, str]]:
    """
    챕터 경계 감지
    Returns: [(char_offset, chapter_title), ...]
    """
    patterns = [
        r'(?m)^(?:제?\s*\d+\s*화|Chapter\s*\d+|챕터\s*\d+|CHAPTER\s*\d+)[\s\S]{0,50}$',
        r'(?m)^\s*[\-=]{3,}\s*$',  # 구분선
    ]
    boundaries = []
    for pattern in patterns:
        for m in re.finditer(pattern, text):
            boundaries.append((m.start(), m.group().strip()))
    boundaries.sort(key=lambda x: x[0])
    return boundaries


# ────────────────────────────────────────────────────────────
#  TXT
# ────────────────────────────────────────────────────────────

def parse_txt(path: Path) -> dict:
    """txt 파일 파싱"""
    # 인코딩 순서대로 시도
    for encoding in ['utf-8', 'utf-8-sig', 'cp949', 'euc-kr']:
        try:
            text = path.read_text(encoding=encoding)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        # 최후 수단: 오류 무시
        text = path.read_bytes().decode('utf-8', errors='replace')

    text = _clean_text(text)
    chapters = _detect_chapter_boundaries(text)

    return {
        "raw_text": text,
        "total_chars": len(text),
        "chapter_boundaries": chapters,
        "source_file": path.name,
        "format": "txt",
    }


# ────────────────────────────────────────────────────────────
#  DOCX
# ────────────────────────────────────────────────────────────

def parse_docx(path: Path) -> dict:
    """docx 파일 파싱 (python-docx 필요)"""
    try:
        import docx
    except ImportError:
        raise RuntimeError("python-docx 미설치: pip install python-docx")

    doc = docx.Document(str(path))
    paragraphs = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        # 제목 스타일이면 챕터 힌트
        if para.style.name.startswith('Heading'):
            paragraphs.append(f"\n\n{text}\n")
        else:
            paragraphs.append(text)

    text = _clean_text('\n'.join(paragraphs))
    chapters = _detect_chapter_boundaries(text)

    return {
        "raw_text": text,
        "total_chars": len(text),
        "chapter_boundaries": chapters,
        "source_file": path.name,
        "format": "docx",
    }


# ────────────────────────────────────────────────────────────
#  EPUB
# ────────────────────────────────────────────────────────────

def parse_epub(path: Path) -> dict:
    """epub 파일 파싱 (ebooklib + beautifulsoup4 필요)"""
    try:
        import ebooklib
        from ebooklib import epub
        from bs4 import BeautifulSoup
    except ImportError:
        raise RuntimeError("ebooklib/bs4 미설치: pip install ebooklib beautifulsoup4")

    book = epub.read_epub(str(path))
    chapters_text = []

    for item in book.get_items():
        if item.get_type() == ebooklib.ITEM_DOCUMENT:
            soup = BeautifulSoup(item.get_content(), 'html.parser')
            # 목차/판권 페이지 스킵 (내용이 너무 짧으면)
            text = soup.get_text('\n')
            if len(text.strip()) > 200:
                chapters_text.append(text)

    text = _clean_text('\n\n'.join(chapters_text))
    chapters = _detect_chapter_boundaries(text)

    return {
        "raw_text": text,
        "total_chars": len(text),
        "chapter_boundaries": chapters,
        "source_file": path.name,
        "format": "epub",
    }


# ────────────────────────────────────────────────────────────
#  통합 파서
# ────────────────────────────────────────────────────────────

def parse_file(path: Path) -> dict:
    """파일 확장자에 따라 자동 파서 선택"""
    suffix = path.suffix.lower()
    if suffix == '.txt':
        return parse_txt(path)
    elif suffix == '.docx':
        return parse_docx(path)
    elif suffix == '.epub':
        return parse_epub(path)
    else:
        raise ValueError(f"지원하지 않는 파일 형식: {suffix} (txt/docx/epub 가능)")


def split_into_chunks(text: str, chunk_size: int = 4000, overlap: int = 300) -> list[dict]:
    """
    텍스트를 분석용 청크로 분할

    overlap: 청크 간 겹치는 문자 수 (문맥 연속성 유지)
    문장 경계에서 자르도록 처리
    """
    chunks = []
    pos = 0
    idx = 0

    while pos < len(text):
        end = min(pos + chunk_size, len(text))

        # 문장 경계에서 자르기 (마침표/느낌표/물음표 다음)
        if end < len(text):
            # end 위치 근처에서 문장 끝 찾기
            search_start = max(pos, end - 200)
            sentence_end = -1
            for i in range(end, search_start, -1):
                if text[i] in '.!?\n' and (i + 1 >= len(text) or text[i + 1] in ' \n'):
                    sentence_end = i + 1
                    break
            if sentence_end > 0:
                end = sentence_end

        chunk_text = text[pos:end].strip()
        if chunk_text:
            chunks.append({
                "index": idx,
                "text": chunk_text,
                "char_start": pos,
                "char_end": end,
                "char_count": len(chunk_text),
            })
            idx += 1

        # 다음 청크 시작 (overlap만큼 뒤로)
        pos = end - overlap if end < len(text) else len(text)

    return chunks
