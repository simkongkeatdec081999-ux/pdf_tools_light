"""Declaration vs Invoice: reads scanned PDFs on this PC with Tesseract OCR."""
import streamlit as st

from tools.declaration_ocr import compare, read_pages


@st.cache_data(show_spinner=False, max_entries=20)
def check(data):
    bar = st.progress(0.0, "Reading pages...")
    pages = read_pages(data, lambda done, count: bar.progress(done / count, f"Reading page {done} of {count}"))
    bar.empty()
    return compare(pages)


def render():
    st.subheader("Declaration vs Invoice")
    files = st.file_uploader("PDFs, each with its declaration and invoices", type="pdf",
                             accept_multiple_files=True)
    show_all = st.toggle("Show matching checks")
    for f in files or []:
        try:
            rows = check(f.getvalue())
        except Exception as error:   # one bad file must not stop the rest
            st.error(f"{f.name}: {error}")
            continue
        problems = [r for r in rows if r["Result"] != "Match"]
        icon = "🔴" if problems else "🟢"
        with st.expander(f"{icon} {f.name}: {len(problems)} to check, {len(rows) - len(problems)} match",
                         expanded=bool(problems)):
            if show_all or problems:
                st.dataframe(rows if show_all else problems, hide_index=True)
            else:
                st.success("Everything checked matches.")
    st.caption("Not checked here: consignee address and customs value in KHR.")
