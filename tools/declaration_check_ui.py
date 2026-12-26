"""Declaration vs Invoice: compares a customs declaration with its commercial invoices."""
from pathlib import Path

import streamlit as st

PAGE = Path(__file__).with_name("declaration_check.html")
ONLINE = "https://claude.ai/artifact/WKfgCbrjMvw1srqD1A6GDC"   # reads scanned PDFs with Claude


def render():
    st.subheader("Declaration vs Invoice")
    st.write("Scanned PDF, or several invoices in one file? Use the online checker. "
             "Digital PDFs with one invoice each? Check them below, several at once.")
    st.link_button("Open online checker", ONLINE, type="primary")

    html = PAGE.read_text(encoding="utf-8")
    if hasattr(st, "iframe"):                      # newer Streamlit
        st.iframe(html, height=900)
    else:
        import streamlit.components.v1 as components
        components.html(html, height=900, scrolling=True)
