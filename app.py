import streamlit as st
from app.ui.pages import render_app

st.set_page_config(page_title="AI会社 会議システム", layout="wide")
render_app()
