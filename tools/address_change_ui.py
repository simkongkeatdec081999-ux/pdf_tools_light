"""Tool 5 - Change Address: replace the top-left header address block on EVERY page of a PDF.
The old text is truly removed (redacted), new text uses the same font / size / position."""
import io
import zipfile

import streamlit as st

try:
    import pymupdf as fitz  # PyMuPDF  -> requirements.txt must contain: pymupdf
except ImportError:  # show a clear message instead of crashing the whole app
    fitz = None

# ---------------------------------------------------------------- presets ---
PRESETS = {
    "wellcorp": [
        "WELLCORP HOLDINGS TRADING HK LTD",
        "FLAT 01-02, 18 F",
        "ALLIANCE BUILDING",
        "130-136 CONNAUGHT ROAD CENTRAL",
        "SHEUNG WAN, 00000",
        "HONG KONG",
        "Phone: +85256625419309",
    ],
    "trax": [
        "Trax Apparel (Cambodia) Co., Ltd.",
        "Phum Chong Thnal Khang Kert",
        "Sangkat Teuk Thla Khan Sen Sok",
        "Phnom Penh CAMBODIA",
        "Phone: 023-880442-3",
        "Fax:023-880534",
    ],
}
PRESET_LABELS = {
    "wellcorp": "Wellcorp Holdings (Hong Kong)",
    "trax": "Trax Apparel (Cambodia) - full address",
    "custom": "Custom (type your own)",
}
LABEL_PREFIXES = ("phone:", "fax:")   # drawn as grey label + black value

# Header block search area (fractions of page): top-left corner only,
# so the "Actual Manufacturer" / "Consignee" boxes below are never touched.
MAX_Y = 100          # points from top
MAX_X_FRAC = 0.5     # left half of page


def _find_header_spans(page):
    """Return spans that belong to the top-left header address block."""
    spans = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                x0, y0, x1, y1 = s["bbox"]
                if y1 <= MAX_Y and x0 < page.rect.width * MAX_X_FRAC and s["text"].strip():
                    spans.append(s)
    return spans


def change_address(pdf_bytes: bytes, new_lines: list[str], pad: float = 2.0,
                   tight: bool = False) -> bytes:
    """Replace the header address on all pages. Returns new PDF bytes.
    tight=True removes the blank gap between the company name and the address lines."""
    new_lines = [ln for ln in new_lines if ln.strip()]
    if not new_lines:
        raise ValueError("New address is empty.")

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    for page in doc:
        spans = _find_header_spans(page)
        if not spans:
            continue

        # geometry / style of the old block
        x0 = min(s["bbox"][0] for s in spans)
        y0 = min(s["bbox"][1] for s in spans)
        x1 = max(s["bbox"][2] for s in spans)
        y1 = max(s["bbox"][3] for s in spans)
        first = min(spans, key=lambda s: s["bbox"][1])
        rest = [s for s in spans if s is not first and s["bbox"][1] > first["bbox"][3] - 1]
        title_size = first["size"]
        body_size = rest[0]["size"] if rest else 7.0
        first_base = first["origin"][1]
        body_base0 = rest[0]["origin"][1] if rest else first_base + 9
        if tight:  # address lines start right under the company name
            body_base0 = first_base + body_size * 1.1
        # line pitch from old block
        ys = sorted({round(s["origin"][1], 1) for s in rest})
        pitch = (ys[-1] - ys[0]) / (len(ys) - 1) if len(ys) > 1 else 7.1
        # colour of the "Phone:" label in the original (kept for the new Phone label)
        label_col = next((s["color"] for s in spans if s["text"].startswith("Phone")), 0)

        # 1) remove old text (also wipes the invisible white '..' span)
        erase = fitz.Rect(x0 - pad, y0 - pad, max(x1, x0 + 260) + pad, y1 + pad)
        page.add_redact_annot(erase, fill=(1, 1, 1))
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                              graphics=fitz.PDF_REDACT_LINE_ART_NONE)

        # 2) write new block
        def rgb(c):
            return ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255)

        page.insert_text((x0, first_base), new_lines[0],
                         fontname="hebo", fontsize=title_size, color=(0, 0, 0))
        for i, line in enumerate(new_lines[1:]):
            y = body_base0 + i * pitch
            if line.lower().startswith(LABEL_PREFIXES):
                cut = line.index(":") + 1
                label, number = line[:cut], line[cut:]
                page.insert_text((x0, y), label, fontname="helv",
                                 fontsize=body_size, color=rgb(label_col))
                w = fitz.get_text_length(label, fontname="helv", fontsize=body_size)
                page.insert_text((x0 + w, y), number, fontname="helv",
                                 fontsize=body_size, color=(0, 0, 0))
            else:
                page.insert_text((x0, y), line, fontname="helv",
                                 fontsize=body_size, color=(0, 0, 0))

    out = io.BytesIO()
    doc.save(out, garbage=3, deflate=True)
    doc.close()
    return out.getvalue()




def _unique(name, used):
    """Avoid duplicate file names (same PDF uploaded twice) -> name (2).pdf"""
    base, ext = name.rsplit(".", 1)
    out, n = name, 2
    while out in used:
        out, n = f"{base} ({n}).{ext}", n + 1
    used.add(out)
    return out


def render():
    st.subheader("📝 Change Address")
    if fitz is None:
        st.error("Missing package **pymupdf**. Add the line `pymupdf` to requirements.txt, "
                 "commit, then reboot the app.")
        return
    st.caption("Replaces the top-left header address on every page. "
               "Actual Manufacturer / Consignee boxes are not touched.")

    files = st.file_uploader("Upload PDF(s)", type="pdf", accept_multiple_files=True,
                             key="addr_files")
    def _apply_preset():
        key = st.session_state["addr_preset"]
        if key in PRESETS:
            st.session_state["addr_text"] = "\n".join(PRESETS[key])

    if "addr_text" not in st.session_state:
        st.session_state["addr_text"] = "\n".join(PRESETS["wellcorp"])
    st.selectbox("Address preset", list(PRESET_LABELS), key="addr_preset",
                 format_func=PRESET_LABELS.get, on_change=_apply_preset)
    text = st.text_area("New address (line 1 = bold company name, one row per line)",
                        height=200, key="addr_text")
    suffix = st.text_input("File name suffix", "_PL", key="addr_suffix",
                           help="PL267340.pdf  ->  PL267340_PL.pdf")
    tight = st.checkbox("Remove space below company name", value=True, key="addr_tight",
                        help="Moves the address lines up so there is no gap under the bold name.")
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    if files and st.button("Change address", type="primary", key="addr_go"):
        results, used = [], set()
        bar = st.progress(0.0)
        for i, f in enumerate(files):
            try:
                out = change_address(f.getvalue(), lines, tight=tight)
                name = _unique(f.name.rsplit(".", 1)[0] + suffix + ".pdf", used)
                results.append((name, out, None))
            except Exception as e:
                results.append((f.name, None, str(e)))
            bar.progress((i + 1) / len(files))
        bar.empty()
        st.session_state["addr_results"] = results   # keep after download clicks

    results = st.session_state.get("addr_results")
    if not results:
        return

    ok = [(n, d) for n, d, e in results if d]
    for n, d, e in results:
        if e:
            st.error(f"{n}: {e}")

    if ok:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, d in ok:
                z.writestr(n, d)
        st.success(f"Done - {len(ok)} file(s)")
        st.download_button(f"📦 Save all ({len(ok)} PDFs) as ZIP", buf.getvalue(),
                           file_name="address_changed_pdfs.zip", mime="application/zip",
                           type="primary", key="addr_zip")
        for i, (n, d) in enumerate(ok):
            st.download_button(f"⬇️ {n}", d, file_name=n, mime="application/pdf",
                               key=f"addr_dl_{i}")
