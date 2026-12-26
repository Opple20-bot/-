from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pypdfium2 as pdfium

from . import ExtractError, Page

_BAD = re.compile(r"[\ufffd\ue000-\uf8ff\x00-\x08]")


def quality(text: str, has_image: bool) -> str:
    body = re.sub(r"\s", "", text)
    if len(body) < 15 and has_image:
        return "OCR필요"
    if len(body) >= 30:
        if len(_BAD.findall(body)) / len(body) > 0.05:
            return "글꼴깨짐의심"
        # 글꼴 대응표가 없는 PDF는 한글이 로마자 확장·결합문자로 나온다
        odd = sum(1 for c in body if "\u0080" <= c <= "\u024f" or "\u0400" <= c <= "\u0fff")
        if odd / len(body) > 0.3:
            return "글꼴깨짐의심"
    return ""


def _ocr(page, dpi=300) -> str:
    exe = shutil.which("tesseract")
    if not exe:
        raise ExtractError("OCR 프로그램(Tesseract)이 설치되어 있지 않습니다. README의 'OCR 설치'를 보세요.")
    with tempfile.TemporaryDirectory() as d:
        png = Path(d) / "p.png"
        page.render(scale=dpi / 72).to_pil().save(png)
        best = ""
        for psm in ("3", "4"):  # 자동 배치 분석은 짧은 쪽에서 글을 놓칠 때가 있어 두 방식 중 한글이 많이 읽힌 쪽을 쓴다
            r = subprocess.run([exe, str(png), "-", "-l", "kor+eng", "--psm", psm], capture_output=True, timeout=300)
            if r.returncode:
                raise ExtractError("OCR 실패: " + r.stderr.decode("utf-8", "replace")[:200])
            best = max(best, r.stdout.decode("utf-8", "replace"), key=lambda t: len(re.findall("[가-힣]{2,}", t)))
    return best


def read(path, ocr=False) -> list[Page]:
    try:
        doc = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as e:
        raise ExtractError("암호가 걸렸거나 손상된 PDF입니다." if "assword" in str(e) else f"PDF를 열 수 없습니다: {e}")
    out = []
    try:
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            text = tp.get_text_bounded().replace("\r\n", "\n").replace("\ufffe", "").replace("\x02", "")
            tp.close()
            img = any(True for _ in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3))
            flag, method = quality(text, img), "PDF텍스트"
            if flag and ocr:
                text, method = _ocr(page), "OCR"
                flag = "" if len(re.sub(r"\s", "", text)) >= 15 else "OCR필요"
            out.append(Page(i + 1, f"PDF {i + 1}쪽", text, method, flag))
            page.close()
    finally:
        doc.close()
    return out
