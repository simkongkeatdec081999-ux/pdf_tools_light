"""Tool 7 - Address + Sign & Stamp: upload PDFs ONCE -> header address changed AND
stamp + signature added, in one run (re-uses the logic of tools 5 and 6)."""
import io
import zipfile

import streamlit as st

from tools import default_stamp as DS
from tools.address_change_ui import PRESETS, PRESET_LABELS, change_address
from tools.sign_stamp_ui import _unique, _upload_layer, add_stamp, fitz


COMPANIES = {
    0: ("TRAX APPAREL (CAMBODIA) CO., LTD.", "Trax Apparel (Cambodia) Co., Ltd(29H001)"),
    1: ("WELLCORP HOLDINGS TRADING HK LTD", "Wellcorp Holdings Trading HK Ltd"),
}


def render():
    st.subheader("⚡ Address + Sign & Stamp")
    if fitz is None:
        st.error("Missing package **pymupdf**. Add the line `pymupdf` to requirements.txt, "
                 "commit, then reboot the app.")
        return
    st.caption("One upload, both jobs: new header address on every page + stamp & signature "
               "on the signature block.")

    files = st.file_uploader("Upload PDF(s)", type="pdf", accept_multiple_files=True, key="both_files")

    with st.expander("1) Header address", expanded=True):
        def _apply_preset():
            key = st.session_state["both_preset"]
            if key in PRESETS:
                st.session_state["both_addr"] = "\n".join(PRESETS[key])

        if "both_addr" not in st.session_state:
            st.session_state["both_addr"] = "\n".join(PRESETS["wellcorp"])
        st.selectbox("Address preset", list(PRESET_LABELS), key="both_preset",
                     format_func=PRESET_LABELS.get, on_change=_apply_preset)
        text = st.text_area("New address (line 1 = bold company name, one row per line)",
                            height=190, key="both_addr")
        tight = st.checkbox("Remove space below company name", value=True, key="both_tight")
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    with st.expander("2) Stamp & signature", expanded=True):
        style = st.radio("Stamp style", ["Crisp text (vector) - sharp at any zoom",
                                         "Image - original scanned look"],
                         index=1, horizontal=True, key="both_style")
        vector = style.startswith("Crisp")
        t1, t2 = "For and on behalf of", "Wellcorp Holdings Trading HK Limited"
        if vector:
            v1, v2 = st.columns(2)
            t1 = v1.text_input("Stamp line 1", t1, key="both_t1")
            t2 = v2.text_input("Stamp line 2 (company)", t2, key="both_t2")
        c_a, c_b = st.columns(2)
        with c_a:
            stamp = (DS.stamp_png() if vector else
                     _upload_layer("Stamp image (optional - default: Wellcorp stamp)",
                                   "both_stamp", DS.stamp_png()))
        with c_b:
            sign = _upload_layer("Signature image (optional - default: built-in signature)",
                                 "both_sign", DS.sign_png())
        use_sign = st.checkbox("Add signature", value=True, key="both_use_sign")
        use_foot = st.checkbox("Add stamp footer (dotted line + “Authorized Signature(s)”)",
                               value=True, key="both_use_foot")
        s1, s2, s3 = st.columns(3)
        stamp_w = s1.slider("Stamp width (pt)", 100, 400, 195, 5, key="both_w")
        stamp_dx = s2.slider("Stamp: move right (pt)", -60, 120, 0, 1, key="both_dx")
        stamp_dy = s3.slider("Stamp: move down (pt)", -40, 60, 0, 1, key="both_dy")
        g1, g2, g3 = st.columns(3)
        sign_scale = g1.slider("Signature size (%)", 50, 200, 100, 5, key="both_sh", disabled=not use_sign)
        sign_dx = g2.slider("Signature: move right (pt)", -80, 120, 0, 1, key="both_sdx", disabled=not use_sign)
        sign_dy = g3.slider("Signature: move down (pt)", -40, 40, 0, 1, key="both_sdy", disabled=not use_sign)
        st.markdown("**Company on the signature block** - switches BOTH lines "
                    "(under “For and on behalf of” and “digitally signed and authorized by”)")
        company = st.radio("Company", ["1 - Trax", "2 - Wellcorp"], index=1, horizontal=True,
                           key="both_company", label_visibility="collapsed")
        cid = 0 if company.startswith("1") else 1
        preset = st.session_state.get("both_preset")
        if (preset == "trax" and cid == 1) or (preset == "wellcorp" and cid == 0):
            st.warning("Header address and signature-block company do not match "
                       "(one is Trax, the other Wellcorp).")
        n1, n2 = st.columns(2)
        new_name = n1.text_input("Line 1 - under “For and on behalf of”", COMPANIES[cid][0],
                                 key=f"both_line1_{cid}")
        signed_by = n2.text_input("Line 2 - “digitally signed and authorized by”", COMPANIES[cid][1],
                                  key=f"both_line2_{cid}")
        draw_stamp = st.checkbox("Add stamp & signature", value=(cid == 1), key=f"both_drawstamp_{cid}",
                                 help="On by default for Wellcorp, off for Trax.")
        last_only = st.radio("Stamp pages", ["Auto - every page that has the signature block",
                                             "Last page only"], key="both_pages").startswith("Last")

    suffix = st.text_input("File name suffix", "_PL", key="both_suffix",
                           help="PL267340.pdf  ->  PL267340_PL.pdf")

    if files and st.button("Run both jobs", type="primary", key="both_go"):
        results, used = [], set()
        bar = st.progress(0.0)
        for i, f in enumerate(files):
            try:
                data = change_address(f.getvalue(), lines, tight=tight)           # job 1
                data, notes = add_stamp(                                          # job 2
                    data, stamp, sign if use_sign else None,
                    DS.footer_png() if use_foot else None,
                    stamp_w=stamp_w, stamp_dx=stamp_dx, stamp_dy=stamp_dy,
                    sign_scale=sign_scale, sign_dx=sign_dx, sign_dy=sign_dy,
                    last_page_only=last_only, new_name=new_name, signed_by=signed_by,
                    draw_stamp=draw_stamp,
                    stamp_mode="vector" if vector else "image", stamp_text=(t1, t2))
                name = _unique(f.name.rsplit(".", 1)[0] + suffix + ".pdf", used)
                results.append((name, data, notes))
            except Exception as e:
                results.append((f.name, None, [str(e)]))
            bar.progress((i + 1) / len(files))
        bar.empty()
        st.session_state["both_results"] = results

    results = st.session_state.get("both_results")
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
                           file_name="address_signed_pdfs.zip", mime="application/zip",
                           type="primary", key="both_zip")
        for i, (n, d) in enumerate(ok):
            st.download_button(f"⬇️ {n}", d, file_name=n, mime="application/pdf",
                               key=f"both_dl_{i}")
