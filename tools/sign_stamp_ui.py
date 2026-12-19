"""Tool 6 - Sign & Stamp: put a company stamp + signature image on the signature block
("For and on behalf of ... / Authorized Signature") of every PDF, and optionally swap the
company name printed under "For and on behalf of".  Original PDF layout is kept."""
import io
import zipfile

import streamlit as st

try:
    import pymupdf as fitz  # PyMuPDF -> requirements.txt must contain: pymupdf
except ImportError:
    fitz = None

from tools import default_stamp as DS

ANCHOR = "For and on behalf of"
SIGN_LABEL = "Authorized Signature"
NAME_LINE_H = 11.0          # distance from the anchor line to the bottom of the company-name line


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


STAMP_BLUE = (0.27, 0.46, 0.85)


def _vector_stamp(page, x0, y0, width, line1, line2, color=STAMP_BLUE):
    """Crisp, resolution-independent stamp text (no pixels, no missing letters)."""
    fs2 = width / fitz.get_text_length(line2, fontname="tibo", fontsize=1)
    fs1 = fs2 * 0.92
    b1 = y0 + fs1 * 0.9
    b2 = b1 + fs2 * 1.12
    page.insert_text((x0, b1), line1, fontname="tibi", fontsize=fs1, color=color)
    page.insert_text((x0, b2), line2, fontname="tibo", fontsize=fs2, color=color)
    return b2 + fs2 * 0.25


def _vector_footer(page, x0, y, width, text="Authorized Signature(s)", color=STAMP_BLUE):
    """Dotted line + right-aligned 'Authorized Signature(s)' (vector)."""
    page.draw_line((x0, y), (x0 + width, y), color=color, width=1.3,
                   dashes="[0.1 1.9] 0", lineCap=1)
    fs = 8.0
    tw = fitz.get_text_length(text, fontname="tibi", fontsize=fs)
    page.insert_text((x0 + width - tw, y + fs + 2), text, fontname="tibi", fontsize=fs, color=color)


def _size(img: bytes):
    from PIL import Image
    return Image.open(io.BytesIO(img)).size


def add_stamp(pdf_bytes: bytes, stamp: bytes, sign: bytes | None = None,
              footer: bytes | None = None, *, stamp_w=200.0, stamp_dx=0.0, stamp_dy=2.0,
              sign_h=38.0, sign_dx=0.0, sign_dy=0.0, foot_dy=0.0,
              last_page_only=False, new_name: str = "", stamp_mode: str = "image",
              stamp_text=("For and on behalf of", "Wellcorp Holdings Trading HK Limited")):
    """Returns (pdf_bytes, notes). notes = messages about skipped pages.
    Layers (bottom -> top): stamp text, optional footer (dotted line + 'Authorized Signature(s)'),
    handwritten signature crossing the printed signature line."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    vector = stamp_mode == "vector"
    iw, ih = _size(stamp) if stamp else (1, 1)
    stamp_h = stamp_w * ih / iw
    notes, done = [], 0
    pages = [doc[-1]] if last_page_only else list(doc)

    for page in pages:
        hits = page.search_for(ANCHOR)
        if not hits:
            if last_page_only:
                notes.append(f"page {page.number + 1}: signature block ('{ANCHOR}') not found")
            continue
        r = hits[-1]                                   # lowest one on the page
        labels = [h for h in page.search_for(SIGN_LABEL) if h.y0 > r.y1]
        label = labels[0] if labels else None
        line_y = label.y0 - 2 if label else r.y1 + 50  # y of the printed signature line

        # 1) swap company name printed under "For and on behalf of"
        if new_name.strip():
            line_rect = fitz.Rect(r.x0 - 2, r.y1 - 0.5, r.x0 + 330, r.y1 + NAME_LINE_H + 2)
            spans = [sp for b in page.get_text("dict", clip=line_rect)["blocks"]
                     for l in b.get("lines", []) for sp in l["spans"] if sp["text"].strip()]
            if spans:
                page.add_redact_annot(line_rect, fill=(1, 1, 1))
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                                      graphics=fitz.PDF_REDACT_LINE_ART_NONE)
                sp = spans[0]
                page.insert_text(sp["origin"], new_name.strip(), fontname="helv",
                                 fontsize=sp["size"] or 7.0, color=(0, 0, 0))

        # 2) stamp text, just under the company-name line
        x0 = r.x0 - 4 + stamp_dx
        y0 = r.y1 + NAME_LINE_H + 2 + stamp_dy
        if vector:
            _vector_stamp(page, x0, y0, stamp_w, stamp_text[0], stamp_text[1])
        else:
            page.insert_image(fitz.Rect(x0, y0, x0 + stamp_w, y0 + stamp_h), stream=stamp,
                              overlay=True, keep_proportion=True)

        # 3) optional footer (dotted line + "Authorized Signature(s)") under the printed label
        if footer and vector:
            _vector_footer(page, x0, (label.y1 if label else line_y + 10) + 4 + foot_dy, stamp_w)
        elif footer:
            fw_, fh_ = _size(footer)
            fw = stamp_w * DS.FOOT_W
            fh = fw * fh_ / fw_
            fx = x0 + stamp_w * DS.FOOT_DX
            fy = (label.y1 if label else line_y + 10) + 3 + foot_dy
            page.insert_image(fitz.Rect(fx, fy, fx + fw, fy + fh), stream=footer,
                              overlay=True, keep_proportion=True)

        # 4) handwritten signature: centred horizontally on the stamp and vertically in the
        #    space between the company-name line and the printed signature line
        if sign:
            sw_, sh_ = _size(sign)
            sw = sign_h * sw_ / sh_
            cx = x0 + stamp_w / 2 + sign_dx
            cy = ((r.y1 + NAME_LINE_H) + line_y) / 2 + sign_dy
            page.insert_image(fitz.Rect(cx - sw / 2, cy - sign_h / 2, cx + sw / 2, cy + sign_h / 2),
                              stream=sign, overlay=True, keep_proportion=True)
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


def _upload_layer(label, key, default_bytes):
    """Optional own image; falls back to the built-in layer."""
    up = st.file_uploader(label, type=["png", "jpg", "jpeg"], key=key)
    if up is None:
        return default_bytes
    data = up.getvalue()
    if st.checkbox("Remove white background", value=not up.name.lower().endswith(".png"),
                   key=key + "_white"):
        data = white_to_transparent(data)
    return data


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

    c_a, c_b = st.columns(2)
    with c_a:
        stamp = _upload_layer("Stamp image (optional - default: Wellcorp stamp)", "stp_stamp",
                              DS.stamp_png())
    with c_b:
        sign = _upload_layer("Signature image (optional - default: built-in signature)", "stp_sign",
                             DS.sign_png())
    use_sign = st.checkbox("Add signature", value=True, key="stp_use_sign")
    use_foot = st.checkbox("Add stamp footer (dotted line + “Authorized Signature(s)”)",
                           value=False, key="stp_use_foot",
                           help="Off by default - the PDF already prints its own Authorized Signature label.")
    pv = st.columns(3)
    pv[0].image(stamp, width=220, caption="Stamp")
    if use_sign:
        pv[1].image(sign, width=70, caption="Signature")

    st.markdown("**Position & size**")
    s1, s2, s3 = st.columns(3)
    stamp_w = s1.slider("Stamp width (pt)", 100, 400, 200, 5, key="stp_w")
    stamp_dx = s2.slider("Stamp: move right (pt)", -60, 120, 0, 1, key="stp_dx")
    stamp_dy = s3.slider("Stamp: move down (pt)", -40, 60, 2, 1, key="stp_dy")
    g1, g2, g3 = st.columns(3)
    sign_h = g1.slider("Signature height (pt)", 20, 120, 38, 1, key="stp_sh", disabled=not use_sign)
    sign_dx = g2.slider("Signature: move right (pt)", -80, 120, 0, 1, key="stp_sdx", disabled=not use_sign)
    sign_dy = g3.slider("Signature: move down (pt)", -40, 40, 0, 1, key="stp_sdy", disabled=not use_sign)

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
                data, notes = add_stamp(
                    f.getvalue(), stamp, sign if use_sign else None,
                    DS.footer_png() if use_foot else None,
                    stamp_w=stamp_w, stamp_dx=stamp_dx, stamp_dy=stamp_dy,
                    sign_h=sign_h, sign_dx=sign_dx, sign_dy=sign_dy,
                    last_page_only=last_only, new_name=new_name if replace else "")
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
