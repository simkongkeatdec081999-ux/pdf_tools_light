"""PDF Tools Suite (light tools) - runs ONE tool at a time to keep CPU low. No OCR needed:
   1. Invoice PDF Renamer  (C266489_INV.pdf -> C266489.pdf by the Invoice Number inside)
   2. Bill Apply DAMCO     (ETD loading plan + invoice workbooks -> one waybill sheet per invoice)
   3. FCR Splitter         (combined FCR PDF + ETD Excel -> one FCR PDF per invoice, original layout)
   4. Checklist Invoice Swap (adidas customs checklist PDF -> one copy per invoice number)
   5. Change Address       (replace the header address block on every page of a PDF)
   6. Sign & Stamp         (add stamp + signature under "For and on behalf of")
   7. Address + Sign & Stamp (both jobs in one upload)

Run:  streamlit run app.py
"""
import importlib

import streamlit as st

st.set_page_config(page_title="PDF Tools - Light", page_icon="🧰", layout="wide")   # must be the first Streamlit call

TOOLS = {
    "🏷️ Invoice PDF Renamer": "inv_rename_ui",
    "📦 Bill Apply DAMCO": "billapply_ui",
    "📑 FCR Splitter": "fcr_split_ui",
    "📋 Checklist Invoice Swap": "checklist_swap_ui",
    "📝 Change Address": "address_change_ui",
    "✍️ Sign & Stamp": "sign_stamp_ui",
    "⚡ Address + Sign & Stamp": "address_stamp_ui",
}

st.title("🧰 PDF Tools - Light")
choice = st.radio("Tool", list(TOOLS), horizontal=True, label_visibility="collapsed", key="tool_choice")

importlib.import_module(f"tools.{TOOLS[choice]}").render()
