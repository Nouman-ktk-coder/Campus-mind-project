"""DocuMind: university policy and course-document assistant.  Run: streamlit run app.py"""
import streamlit as st

st.set_page_config(page_title="DocuMind: University Assistant", page_icon=":material/school:", layout="wide")

nav = st.navigation(
    [
        st.Page("views/ask.py", title="Ask", icon=":material/chat:", default=True),
        st.Page("views/documents.py", title="Documents", icon=":material/description:"),
        st.Page("views/evaluation.py", title="Evaluation", icon=":material/monitoring:"),
    ]
)
nav.run()
