"""Local OCR (Tesseract) reader and checks. Nothing leaves this PC."""
import os
import re

import pypdfium2 as pdfium
import pytesseract

WIN = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if os.path.exists(WIN):
    pytesseract.pytesseract.tesseract_cmd = WIN

NUM = r"(\d[\d,]*(?:\.\d+)?)"


def number(text):
    return float(text.replace(",", "")) if text else None


def find(pattern, text, group=1):
    m = re.search(pattern, text, re.I | re.M)
    return number(m.group(group)) if m else None


def decimal(pattern, text):
    """Read 1.00 even when OCR sees 1,00."""
    m = re.search(pattern, text, re.M)
    return number(f"{m.group(1)}.{m.group(2)}") if m else None


def total(values):
    """Sum, or None if anything was not read (never guess)."""
    values = list(values)
    return round(sum(values), 2) if values and None not in values else None


def read_pages(data, progress=lambda done, count: None):
    """OCR the page top to find its type, then OCR only declaration and invoice pages in full."""
    pdf, pages, previous = pdfium.PdfDocument(data), [], ""
    for n in range(len(pdf)):
        image = pdf[n].render(scale=300 / 72, grayscale=True).to_pil()
        top = pytesseract.image_to_string(image.crop((0, 0, image.width, image.height // 5))).upper()
        kind = ("d" if re.search(r"SINGLE ADMINI?STRATIVE", top) else
                "i" if "COMMERCIAL INVOICE" in top else
                "?" if previous == "i" and "PACKING" not in top else "")
        if kind:
            text = pytesseract.image_to_string(image, config="--psm 4")
            if kind == "?":
                kind = "i" if re.search(r"HTS|GRAND TOTAL", text, re.I) else ""
            if kind:
                pages.append((n + 1, kind, text))
        previous = kind
        progress(n + 1, len(pdf))
    return pages


def declaration_items(text):
    starts = list(re.finditer(r"\b(6\d{7})(?:\W+00)?\W*$", text, re.M))
    items = []
    for i, m in enumerate(starts):
        block = text[m.end(): starts[i + 1].start() if i + 1 < len(starts) else len(text)]
        units = re.search(rf"\b(?:NAR|NPR|PR|KGM|U) {NUM} {NUM}", block)
        items.append({
            "hs": m.group(1)[:6],
            "qty": number(units.group(1)) if units else None,
            "amount": number(units.group(2)) if units else None,
            "gross": find(rf"KH\W*b\W*{NUM}", block),
            "net": decimal(r"(?:\b000|Containers)\W*(\d[\d,]*?)[.,](\d{2})\s*$", block),
            "cartons": find(r"Type\D{0,4}?(\d+)\s*CT", block),
        })
    return items


def invoices(pages):
    found, current = {}, None
    for text in pages:
        no = re.search(r"INV\.? ?NO\.? ?:? ?(\S+)", text, re.I)
        if no:
            current = found.setdefault(no.group(1), {"no": no.group(1), "lines": [], "text": ""})
        if current:
            current["text"] += text + "\n"
    for inv in found.values():
        text, hs = inv["text"], None
        for line in text.splitlines():
            head = re.search(r"HTS\.? ?CODE\W*(\d{6})", line, re.I)
            row = re.search(r"(?:^|\s)(\d[\d,]*) ([\d,]+\.\d{2}) ([\d,]+\.\d{2})\W*$", line)
            if head:
                hs = head.group(1)
            elif row and "TOTAL" not in line.upper():
                q, price, amount = map(number, row.groups())
                inv["lines"].append({"hs": hs, "qty": q, "price": price, "amount": amount})
        grand = re.search(r"GRAND TOTAL\W*(.*)$", text, re.I | re.M)
        figures = re.findall(NUM, grand.group(1)) if grand else []
        inv["total"] = number(figures[-1]) if figures and "." in figures[-1] else None
        inv["qty"] = number(figures[-2]) if len(figures) > 1 else total(l["qty"] for l in inv["lines"])
        inv["gross"] = find(rf"TOTAL G\.?W\.?\s*:?\s*{NUM}\s*KGS", text) or find(rf"^\s*{NUM} KGS,", text)
        inv["net"] = find(rf"TOTAL N\.?W\.?\s*:?\s*{NUM}", text)
        packed = find(r"TOTAL PACKED\s*:?\s*(\d+)", text)
        headings = sum(int(n) for n in re.findall(r"TOTAL\s*:\s*(\d+)\s*CARTONS", text, re.I))
        inv["cartons"] = None if headings and headings != packed else packed   # misread -> check by hand
    return list(found.values())


def compare(pages):
    dec_text = "\n".join(t for _, k, t in pages if k == "d")
    invs = invoices([t for _, k, t in pages if k == "i"])
    items = declaration_items(dec_text)
    if not items or not invs:
        raise ValueError("Could not read both a declaration and a commercial invoice. Check the scan is upright and clear.")
    rows = []

    def add(check, declared, invoiced, ok=None):
        missing = declared is None or invoiced is None
        if ok is None and not missing:
            ok = abs(declared - invoiced) < 0.005
        result = "Check by hand" if missing else "Match" if ok else "Different"
        show = lambda v: "not read" if v is None else f"{v:,.2f}".removesuffix(".00")
        rows.append({"Check": check, "Declaration": show(declared), "Invoice": show(invoiced), "Result": result})

    add("Total amount (USD)", find(rf"USD\W*{NUM}", dec_text), total(v["total"] for v in invs))
    for label, key in [("quantity", "qty"), ("gross weight, kg", "gross"),
                       ("net weight, kg", "net"), ("cartons", "cartons")]:
        add("Total " + label, total(i[key] for i in items), total(v[key] for v in invs))
    lines = [l for v in invs for l in v["lines"]]
    for hs in sorted({i["hs"] for i in items} | {l["hs"] for l in lines if l["hs"]}):
        for key, label in [("qty", "quantity"), ("amount", "amount")]:
            add(f"HS {hs} {label}", total(i[key] for i in items if i["hs"] == hs),
                total(l[key] for l in lines if l["hs"] == hs))
    for v in invs:
        add(f"{v['no']}: lines add up to Grand total", total(l["amount"] for l in v["lines"]), v["total"])
        for l in v["lines"]:
            if abs(l["qty"] * l["price"] - l["amount"]) > 0.011:
                add(f"{v['no']}: {l['qty']:g} x {l['price']}", round(l["qty"] * l["price"], 2), l["amount"])
        to = re.search(r"^BY (?:SEA|AIR|TRUCK|ROAD)\b.*\bTO +([A-Z ]+?)\s*$", v["text"], re.M)
        ok = bool(to) and to.group(1).upper() in dec_text.upper()
        rows.append({"Check": f"{v['no']}: destination", "Declaration": to.group(1) if ok else "not found",
                     "Invoice": to.group(1) if to else "not read", "Result": "Match" if ok else "Check by hand"})
    return rows
