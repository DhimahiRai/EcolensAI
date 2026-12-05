"""Electricity bill text extraction, OCR fallback, and Indian utility bill parser."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

SUPPORTED_BILL_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_BILL_BYTES = 20 * 1024 * 1024

MONTH_LOOKUP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

INDIAN_DISCOMS = (
    "BESCOM", "MESCOM", "HESCOM", "GESCOM", "CESCOM",
    "MSEDCL", "TATA POWER", "ADANI ELECTRICITY", "BSES RAJDHANI",
    "BSES YAMUNA", "BSES", "TPDDL", "CESC", "TANGEDCO", "KSEB",
    "UPPCL", "DHBVN", "UHBVN", "WBSEDCL", "PSPCL", "APDCL",
    "DGVCL", "MGVCL", "PGVCL", "UGVCL", "TORRENT POWER",
    "TSSPDCL", "TSNPDCL", "TGSPDCL", "TGNPDCL", "APSPDCL",
    "JVVNL", "AVVNL", "JDVVNL", "NBPDCL", "SBPDCL", "NDMC",
)

_MACOS_VISION_SWIFT = r"""
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else { exit(1) }
let path = args[1]
guard let image = NSImage(contentsOfFile: path),
      let cgImage = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    exit(2)
}
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
try handler.perform([request])
let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
print(lines.joined(separator: "\n"))
"""


@dataclass
class BillExtractionResult:
    """Structured extraction output shown to the user before saving."""

    filename: str
    file_type: str
    file_size_bytes: int
    extraction_method: str
    extraction_status: str  # "extracted", "partial", "needs_manual_entry", "error"
    raw_text: str = ""
    extracted_month: int | None = None
    extracted_year: int | None = None
    extracted_kwh: float | None = None
    extracted_amount_inr: float | None = None
    consumer_number: str = ""
    utility_provider: str = ""
    confidence_note: str = ""
    warnings: list[str] = field(default_factory=list)


def _clean_number(raw: str) -> float | None:
    cleaned = re.sub(r"[,\s]", "", raw or "")
    try:
        val = float(cleaned)
        return val if val >= 0 else None
    except ValueError:
        return None


def _run_ocr_on_image(image: Image.Image) -> tuple[str, str, str | None]:
    """Run Tesseract OCR if installed, else macOS Vision OCR fallback."""
    if shutil.which("tesseract"):
        try:
            import pytesseract

            text = pytesseract.image_to_string(image)
            return text.strip(), "tesseract_ocr", None
        except Exception as exc:  # pragma: no cover - runtime dependent
            return "", "tesseract_ocr_failed", f"Tesseract OCR failed: {exc}"

    if sys.platform == "darwin" and shutil.which("swift"):
        tmp_img_path = None
        tmp_swift_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as img_f:
                tmp_img_path = img_f.name
                image.convert("RGB").save(tmp_img_path, format="PNG")
            with tempfile.NamedTemporaryFile(
                suffix=".swift", mode="w", encoding="utf-8", delete=False
            ) as sw_f:
                tmp_swift_path = sw_f.name
                sw_f.write(_MACOS_VISION_SWIFT)

            proc = subprocess.run(
                ["swift", tmp_swift_path, tmp_img_path],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip(), "macos_vision_ocr", None
        except Exception as exc:  # pragma: no cover - runtime dependent
            return (
                "",
                "ocr_unavailable",
                f"Automatic OCR was unavailable ({exc}). Please enter values manually below.",
            )
        finally:
            for path in (tmp_img_path, tmp_swift_path):
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

    return (
        "",
        "ocr_unavailable",
        "Tesseract OCR binary is not installed on this system. Please review and enter bill details manually.",
    )


def _extract_text_from_pdf(file_bytes: bytes) -> tuple[str, str, list[str]]:
    """Extract embedded text from PDF, falling back to pypdf and rendered-page OCR."""
    warnings: list[str] = []
    text_chunks: list[str] = []

    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages[:5]:
                page_txt = page.extract_text() or ""
                if page_txt.strip():
                    text_chunks.append(page_txt)
        if text_chunks:
            return "\n".join(text_chunks).strip(), "pdfplumber_text", warnings
    except Exception as exc:
        warnings.append(f"pdfplumber could not parse embedded text ({exc}); trying fallback.")

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(file_bytes))
        for page in reader.pages[:5]:
            page_txt = page.extract_text() or ""
            if page_txt.strip():
                text_chunks.append(page_txt)
        if text_chunks:
            return "\n".join(text_chunks).strip(), "pypdf_text", warnings
    except Exception as exc:
        warnings.append(f"pypdf fallback failed ({exc}).")

    # Scanned PDF fallback via pypdfium2 -> PIL -> OCR
    try:
        import pypdfium2 as pdfium

        pdf_doc = pdfium.PdfDocument(file_bytes)
        ocr_chunks: list[str] = []
        used_method = "ocr_unavailable"
        for idx in range(min(len(pdf_doc), 3)):
            page = pdf_doc[idx]
            bitmap = page.render(scale=2.0)
            pil_img = bitmap.to_pil()
            txt, method, warn = _run_ocr_on_image(pil_img)
            used_method = method
            if warn:
                warnings.append(warn)
            if txt:
                ocr_chunks.append(txt)
        if ocr_chunks:
            return "\n".join(ocr_chunks).strip(), f"pdf_{used_method}", warnings
        return "", f"pdf_{used_method}", warnings
    except Exception as exc:
        warnings.append(f"Could not render scanned PDF pages for OCR ({exc}).")
        return "", "pdf_extraction_failed", warnings


def parse_bill_text(raw_text: str) -> dict[str, Any]:
    """Parse Indian electricity bill text for period, kWh, amount, consumer number, and utility."""
    text = raw_text or ""
    normalized = re.sub(r"[ \t]+", " ", text)

    # 1. Utility provider
    upper_text = normalized.upper()
    utility_provider = ""
    for discom in INDIAN_DISCOMS:
        if discom in upper_text:
            utility_provider = discom.title() if discom.islower() else discom
            break

    # 2. Consumer / CA / Account number
    consumer_number = ""
    consumer_patterns = [
        r"(?:Consumer\s*(?:No|Number|ID)|CA\s*(?:No|Number)|Account\s*(?:No|Number)|Service\s*(?:No|Number)|RR\s*No|K\s*No)\s*[:#\-]?\s*([A-Z0-9\-\/]{5,24})",
    ]
    for pat in consumer_patterns:
        match = re.search(pat, normalized, re.IGNORECASE)
        if match:
            consumer_number = match.group(1).strip()
            break

    # 3. Electricity consumption in kWh / Units
    extracted_kwh: float | None = None
    kwh_patterns = [
        r"(?:Units?\s*Consumed|Total\s*Consumption|Energy\s*Consumed|Billed\s*Units|Consumption|Net\s*Units|Units?\s*Billed)\s*[:=\-]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:kWh|Units?)?",
        r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*kWh\b",
        r"(?:kWh)\s*[:=\-]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)",
    ]
    for pat in kwh_patterns:
        match = re.search(pat, normalized, re.IGNORECASE)
        if match:
            val = _clean_number(match.group(1))
            if val is not None and val < 10_000_000:
                extracted_kwh = round(val, 2)
                break

    # 4. Bill amount in INR
    extracted_amount: float | None = None
    amount_patterns = [
        r"(?:Total\s*Amount\s*Payable|Net\s*(?:Amount\s*)?Payable|Amount\s*Payable|Bill\s*Amount|Total\s*Bill\s*Amount|Current\s*Bill\s*Amount|Total\s*Due)\s*[:=\-]?\s*(?:Rs\.?|INR|₹)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
        r"(?:Rs\.?|INR|₹)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    ]
    for pat in amount_patterns:
        match = re.search(pat, normalized, re.IGNORECASE)
        if match:
            val = _clean_number(match.group(1))
            if val is not None and val < 100_000_000:
                extracted_amount = round(val, 2)
                break

    # 5. Billing month and year
    extracted_month: int | None = None
    extracted_year: int | None = None

    # Pattern A: "Billing Month: Mar 2026" or "For the month of February, 2026"
    month_name_pat = (
        r"(?:Billing\s*(?:Month|Period)|Bill\s*Month|For\s*(?:the\s*)?Month\s*(?:of)?|Period)\s*[:\-]?\s*"
        r"([A-Za-z]{3,9})[\s,\-\/]+(20\d{2})"
    )
    m_match = re.search(month_name_pat, normalized, re.IGNORECASE)
    if m_match:
        m_name = m_match.group(1).lower()
        if m_name in MONTH_LOOKUP:
            extracted_month = MONTH_LOOKUP[m_name]
            extracted_year = int(m_match.group(2))

    # Pattern B: Any "MonthName YYYY"
    if extracted_month is None:
        any_month_pat = r"\b(" + "|".join(MONTH_LOOKUP.keys()) + r")[\s,\-\/]+(20\d{2})\b"
        m2 = re.search(any_month_pat, normalized, re.IGNORECASE)
        if m2:
            extracted_month = MONTH_LOOKUP[m2.group(1).lower()]
            extracted_year = int(m2.group(2))

    # Pattern C: Numeric date like DD/MM/YYYY or YYYY-MM-DD near "Bill Date" / "Billing Period"
    if extracted_month is None:
        date_pat = r"(?:Bill\s*Date|Billing\s*(?:Date|Period)|Due\s*Date)\s*[:\-]?\s*(\d{1,2})[\/\-](\d{1,2})[\/\-](20\d{2})"
        d_match = re.search(date_pat, normalized, re.IGNORECASE)
        if d_match:
            mm = int(d_match.group(2))
            yy = int(d_match.group(3))
            if 1 <= mm <= 12:
                extracted_month = mm
                extracted_year = yy

    if extracted_month is None:
        iso_pat = r"\b(20\d{2})[\/\-](\d{2})[\/\-](\d{2})\b"
        iso_match = re.search(iso_pat, normalized)
        if iso_match:
            yy = int(iso_match.group(1))
            mm = int(iso_match.group(2))
            if 1 <= mm <= 12:
                extracted_month = mm
                extracted_year = yy

    return {
        "extracted_month": extracted_month,
        "extracted_year": extracted_year,
        "extracted_kwh": extracted_kwh,
        "extracted_amount_inr": extracted_amount,
        "consumer_number": consumer_number,
        "utility_provider": utility_provider,
    }


def extract_bill_data(filename: str, file_bytes: bytes) -> BillExtractionResult:
    """Validate an uploaded PDF/JPG/PNG bill, extract text, and parse fields safely."""
    clean_name = Path(filename or "uploaded_bill").name
    ext = Path(clean_name).suffix.lower()

    if ext not in SUPPORTED_BILL_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{ext or 'unknown'}'. "
            "Please upload a PDF, JPG, JPEG, or PNG electricity bill."
        )

    if not file_bytes:
        raise ValueError("Uploaded file is empty. Please upload a valid electricity bill.")

    if len(file_bytes) > MAX_BILL_BYTES:
        raise ValueError("Uploaded file exceeds the 20 MB size limit.")

    raw_text = ""
    method = ""
    warnings: list[str] = []

    if ext == ".pdf":
        raw_text, method, pdf_warnings = _extract_text_from_pdf(file_bytes)
        warnings.extend(pdf_warnings)
    else:
        try:
            with Image.open(io.BytesIO(file_bytes)) as img:
                img.verify()
            with Image.open(io.BytesIO(file_bytes)) as img_loaded:
                rgb_img = img_loaded.convert("RGB")
                raw_text, method, ocr_warn = _run_ocr_on_image(rgb_img)
                if ocr_warn:
                    warnings.append(ocr_warn)
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError(
                f"Unreadable or corrupted image file '{clean_name}': {exc}"
            ) from exc

    parsed = parse_bill_text(raw_text)

    found_fields: list[str] = []
    missing_fields: list[str] = []
    for label, key in (
        ("kWh", "extracted_kwh"),
        ("month", "extracted_month"),
        ("year", "extracted_year"),
        ("amount", "extracted_amount_inr"),
    ):
        if parsed[key] is not None:
            found_fields.append(label)
        else:
            missing_fields.append(label)

    if not raw_text.strip():
        status = "needs_manual_entry"
        confidence_note = (
            "No readable text could be extracted automatically. "
            "Verify the file or enter the bill values manually in the confirmation form."
        )
    elif parsed["extracted_kwh"] is not None and parsed["extracted_month"] is not None and parsed["extracted_year"] is not None:
        status = "extracted"
        confidence_note = (
            f"Extracted {', '.join(found_fields)} using {method}. "
            "Please review and confirm all fields before saving."
        )
    else:
        status = "partial"
        confidence_note = (
            f"Partially extracted ({', '.join(found_fields) or 'text only'}); "
            f"missing {', '.join(missing_fields)}. Please verify and complete the form before saving."
        )

    return BillExtractionResult(
        filename=clean_name,
        file_type=ext.lstrip("."),
        file_size_bytes=len(file_bytes),
        extraction_method=method or "none",
        extraction_status=status,
        raw_text=raw_text,
        extracted_month=parsed["extracted_month"],
        extracted_year=parsed["extracted_year"],
        extracted_kwh=parsed["extracted_kwh"],
        extracted_amount_inr=parsed["extracted_amount_inr"],
        consumer_number=parsed["consumer_number"],
        utility_provider=parsed["utility_provider"],
        confidence_note=confidence_note,
        warnings=warnings,
    )
