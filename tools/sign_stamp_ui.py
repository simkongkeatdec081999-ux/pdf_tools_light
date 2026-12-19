"""Tool 6 - Sign & Stamp: put a company stamp + signature image on the signature block
("For and on behalf of ... / Authorized Signature") of every PDF, and optionally swap the
company name printed under "For and on behalf of".  Original PDF layout is kept."""
import base64
import io
import zipfile

import streamlit as st

try:
    import pymupdf as fitz  # PyMuPDF -> requirements.txt must contain: pymupdf
except ImportError:
    fitz = None

from tools.default_stamp import STAMP_B64

ANCHOR = "For and on behalf of"
NAME_LINE_H = 11.0          # distance from the anchor line to the bottom of the company-name line


def default_stamp() -> bytes:
    return base64.b64decode("".join(STAMP_B64))


def white_to_transparent(img_bytes: bytes) -> bytes:
    """Make a white / near-white background transparent (for scanned JPG/PNG stamps)."""
    from PIL import Image
    import numpy as np
    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    a = np.array(im)
    lum = a[..., :3].min(axis=2).astype(float)
    alpha = np.clip((238 - lum) / (238 - 200), 0, 1) * 255      # 238+ -> clear, <200 -> solid
    a[..., 3] = np.minimum(a[..., 3], alpha.astype("uint8"))
    out = io.BytesIO()
    Image.fromarray(a, "RGBA").save(out, "PNG")
    return out.getvalue()


def add_stamp(pdf_bytes: bytes, stamp: bytes, *, width=230.0, dx=0.0, dy=-5.0,
              last_page_only=False, new_name: str = "", size_hint=7.0):
    """Returns (pdf_bytes, notes). notes = list of messages about skipped pages."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    from PIL import Image
    iw, ih = Image.open(io.BytesIO(stamp)).size
    height = width * ih / iw
    notes, done = [], 0
    pages = [doc[-1]] if last_page_only else list(doc)

    for page in pages:
        hits = page.search_for(ANCHOR)
        if not hits:
            if last_page_only:
                notes.append(f"page {page.number + 1}: signature block ('{ANCHOR}') not found")
            continue
        r = hits[-1]                                   # lowest one on the page

        # 1) swap company name printed under "For and on behalf of"
        if new_name.strip():
            line_rect = fitz.Rect(r.x0 - 2, r.y1 - 0.5, r.x0 + 330, r.y1 + NAME_LINE_H + 2)
            spans = [s for b in page.get_text("dict", clip=line_rect)["blocks"]
                     for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()]
            if spans:
                page.add_redact_annot(line_rect, fill=(1, 1, 1))
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                                      graphics=fitz.PDF_REDACT_LINE_ART_NONE)
                sp = spans[0]
                page.insert_text(sp["origin"], new_name.strip(), fontname="helv",
                                 fontsize=sp["size"] or size_hint, color=(0, 0, 0))

        # 2) stamp + signature, top-left just under the company-name line
        x0 = r.x0 - 4 + dx
        y0 = r.y1 + NAME_LINE_H + 2 + dy
        page.insert_image(fitz.Rect(x0, y0, x0 + width, y0 + height), stream=stamp,
                          overlay=True, keep_proportion=True)
        done += 1

    if not done:
        notes.append("no signature block found - nothing stamped")
    out = io.BytesIO()
    doc.save(out, garbage=3, deflate=True)
    doc.close()
    return out.getvalue(), notes


def _unique(name, used):
    base, ext = name.rsplit(".", 1)
    out, n = name, 2
    while out in used:
        out, n = f"{base} ({n}).{ext}", n + 1
    used.add(out)
    return out


def render():
    st.subheader("✍️ Sign & Stamp")
    if fitz is None:
        st.error("Missing package **pymupdf**. Add the line `pymupdf` to requirements.txt, "
                 "commit, then reboot the app.")
        return
    st.caption("Adds the stamp + signature under “For and on behalf of” (every page that has "
               "the signature block). Tip: run **Change Address** first, then upload those PDFs here.")

    files = st.file_uploader("Upload PDF(s)", type="pdf", accept_multiple_files=True,
                             key="stp_files")

    up = st.file_uploader("Stamp / signature image (optional - default is the Wellcorp stamp)",
                          type=["png", "jpg", "jpeg"], key="stp_img")
    if up is not None:
        stamp = up.getvalue()
        if st.checkbox("Remove white background", value=not up.name.lower().endswith(".png"),
                       key="stp_white"):
            stamp = white_to_transparent(stamp)
    else:
        stamp = default_stamp()
    st.image(stamp, width=260, caption="Stamp preview")

    c1, c2, c3 = st.columns(3)
    width = c1.slider("Stamp width (pt)", 120, 400, 230, 5, key="stp_w")
    dx = c2.slider("Move right (pt)", -60, 120, 0, 1, key="stp_dx")
    dy = c3.slider("Move down (pt)", -60, 80, -5, 1, key="stp_dy")

    replace = st.checkbox("Also change company name under “For and on behalf of”", value=True,
                          key="stp_rep")
    new_name = st.text_input("Company name", "WELLCORP HOLDINGS TRADING HK LTD",
                             disabled=not replace, key="stp_name")
    last_only = st.radio("Pages", ["Auto - every page that has the signature block",
                                   "Last page only"], key="stp_pages").startswith("Last")
    suffix = st.text_input("File name suffix", "_signed", key="stp_suffix")

    if files and st.button("Add sign & stamp", type="primary", key="stp_go"):
        results, used = [], set()
        bar = st.progress(0.0)
        for i, f in enumerate(files):
            try:
                data, notes = add_stamp(f.getvalue(), stamp, width=width, dx=dx, dy=dy,
                                        last_page_only=last_only,
                                        new_name=new_name if replace else "")
                name = _unique(f.name.rsplit(".", 1)[0] + suffix + ".pdf", used)
                results.append((name, data, notes))
            except Exception as e:
                results.append((f.name, None, [str(e)]))
            bar.progress((i + 1) / len(files))
        bar.empty()
        st.session_state["stp_results"] = results

    results = st.session_state.get("stp_results")
    if not results:
        return
    ok = [(n, d) for n, d, _ in results if d]
    for n, d, notes in results:
        for msg in notes:
            (st.warning if d else st.error)(f"{n}: {msg}")
    if ok:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, d in ok:
                z.writestr(n, d)
        st.success(f"Done - {len(ok)} file(s)")
        st.download_button(f"📦 Save all ({len(ok)} PDFs) as ZIP", buf.getvalue(),
                           file_name="signed_pdfs.zip", mime="application/zip",
                           type="primary", key="stp_zip")
        for i, (n, d) in enumerate(ok):
            st.download_button(f"⬇️ {n}", d, file_name=n, mime="application/pdf",
                               key=f"stp_dl_{i}")
