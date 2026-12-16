"""Documents page: what the assistant can read, ingestion warnings, upload and re-index."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from documind.config import get_settings
from documind.ingest import SUPPORTED, list_source_files, load_manifest
from documind.ui import get_engine, rebuild

settings = get_settings()
st.title("Documents")
st.caption(f"Source folder: `{settings.raw_dir}`. Use public or permissioned university documents only.")

with st.expander("Add documents", expanded=not list_source_files(settings.raw_dir) if settings.raw_dir.exists() else True):
    files = st.file_uploader("Handbooks, regulations, course outlines", type=[e.lstrip(".") for e in SUPPORTED],
                             accept_multiple_files=True)
    if files and st.button("Save to the corpus"):
        settings.raw_dir.mkdir(parents=True, exist_ok=True)
        for f in files:
            (settings.raw_dir / f.name).write_bytes(f.getbuffer())
        st.success(f"Saved {len(files)} file(s). Re-index to include them.")

if st.button("Re-index all documents", type="primary"):
    log = st.empty()
    lines: list[str] = []

    def _log(msg: str) -> None:
        lines.append(str(msg))
        log.code("\n".join(lines[-15:]))

    try:
        with st.spinner("Extracting, chunking and embedding ..."):
            rebuild(_log)
        st.success("Index rebuilt.")
    except FileNotFoundError as exc:
        st.error(str(exc))

manifest = load_manifest(settings)
if not manifest:
    st.info("Nothing indexed yet.")
    st.stop()

docs = pd.DataFrame(manifest["documents"])
c1, c2, c3 = st.columns(3)
c1.metric("Documents", len(docs))
c2.metric("Passages (chunks)", manifest["total_chunks"])
c3.metric("Pages", int(docs["pages"].fillna(0).sum()) if "pages" in docs else 0)
st.caption(f"Indexed {manifest['built_at']}; chunks of up to {manifest['chunking']['max_chars']} characters with "
           f"{manifest['chunking']['overlap_chars']} characters of overlap.")
show = docs[[c for c in ["doc_id", "title", "kind", "pages", "chunks", "sections"] if c in docs]]
st.dataframe(show, hide_index=True, width="stretch")

warn_rows = [(d["doc_id"], w) for d in manifest["documents"] for w in d.get("warnings", [])]
errors = [(d["doc_id"], d["error"]) for d in manifest["documents"] if d.get("error")]
if errors:
    st.error("Some files could not be read:\n\n" + "\n".join(f"- `{d}`: {e}" for d, e in errors))
if warn_rows:
    with st.expander(f"{len(warn_rows)} ingestion warning(s)"):
        for d, w in warn_rows:
            st.markdown(f"- `{d}`: {w}")

engine = get_engine()
if engine:
    st.subheader("Browse passages")
    doc = st.selectbox("Document", sorted({c.doc_id for c in engine.chunks}))
    chunks = [c for c in engine.chunks if c.doc_id == doc]
    table = pd.DataFrame([{"chunk": c.chunk_id.split("::")[-1], "pages": c.page_label, "section": c.section,
                           "chars": len(c.text), "start": c.text[:90]} for c in chunks])
    st.dataframe(table, hide_index=True, width="stretch", height=min(320, 35 * (len(table) + 1) + 3))
    pick = st.number_input("Show chunk", 0, max(0, len(chunks) - 1), 0)
    if chunks:
        c = chunks[int(pick)]
        st.caption(c.citation_label)
        st.text(c.text)
