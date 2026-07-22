"""Streamlit frontend for AI-Tutor."""

from __future__ import annotations

import os
from typing import Optional, cast

import streamlit as st

from ai_tutor.ui.client import ApiClient, safe_markdown_link

API_URL = os.getenv("AI_TUTOR_API", "http://localhost:8000")
# Demo API key sent as X-API-Key when the backend enforces API_KEY.
API_KEY = os.getenv("AI_TUTOR_API_KEY", "")


@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient(API_URL, api_key=API_KEY)


def _topic_selector(client: ApiClient) -> str | None:
    topics = client.list_topics()
    if not topics:
        st.info("No topics yet. Create one in the sidebar.")
        return None
    names = [t["name"] for t in topics]
    choice = st.sidebar.selectbox("Topic", names)
    by_name = {t["name"]: t["id"] for t in topics}
    return cast(Optional[str], by_name[choice])


def tab_ask(client: ApiClient, topic_id: str | None) -> None:
    if not topic_id:
        return
    st.header("Ask (web-grounded)")
    q = st.text_area("Your question", height=80)
    max_sources = st.slider("Max sources", 1, 10, 6)
    if st.button("Ask", key="ask_btn") and q.strip():
        with st.spinner("Searching + answering..."):
            resp = client.ask(topic_id, q, max_sources)
        st.markdown(resp["answer"])
        if resp.get("sources"):
            st.subheader("Sources")
            for i, s in enumerate(resp["sources"], 1):
                st.markdown(f"{i}. {safe_markdown_link(s['title'], s['url'], s['source'])}")
        else:
            st.caption("No web sources used (answered from model knowledge).")


def tab_notes(client: ApiClient, topic_id: str | None) -> None:
    if not topic_id:
        return
    st.header("Notes")
    with st.form("new_note", clear_on_submit=True):
        title = st.text_input("Title")
        body = st.text_area("Body", height=120)
        tags = st.text_input("Tags (comma separated)")
        if st.form_submit_button("Save note"):
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]
            client.create_note(topic_id, title, body, tag_list)
            st.success("Note saved.")
    st.divider()
    q = st.text_input("Search notes")
    notes = client.list_notes(topic_id, q or None)
    for n in notes:
        with st.expander(f"{n['title']}  ·  {', '.join(n.get('tags', []))}"):
            st.write(n["body"])
            col1, col2 = st.columns(2)
            with col1:
                if st.button("Delete", key=f"del_{n['id']}"):
                    client.delete_note(n["id"])
                    st.rerun()
            with col2:
                if st.button("Edit", key=f"edit_{n['id']}"):
                    st.session_state["edit_id"] = n["id"]
            if st.session_state.get("edit_id") == n["id"]:
                new_body = st.text_area("Edit body", value=n["body"], key=f"eb_{n['id']}")
                if st.button("Save edit", key=f"se_{n['id']}"):
                    client.update_note(n["id"], body=new_body)
                    st.session_state.pop("edit_id")
                    st.rerun()


def tab_revise(client: ApiClient, topic_id: str | None) -> None:
    if not topic_id:
        return
    st.header("Revision")
    if st.button("Generate revision summary"):
        with st.spinner("Summarizing notes..."):
            resp = client.revision(topic_id)
        st.subheader("Summary")
        st.write(resp["summary"])
        if resp.get("key_points"):
            st.subheader("Key points")
            for p in resp["key_points"]:
                st.markdown(f"- {p}")
        st.caption(f"Based on {resp.get('note_count', 0)} notes.")


def main() -> None:
    st.set_page_config(page_title="AI-Tutor", layout="wide")
    st.title("AI-Tutor")
    st.caption("Web-grounded study companion for PhD students.")
    client = get_client()
    try:
        health = client.health()
        st.sidebar.success(f"API ok · providers: {', '.join(health.get('providers', []))}")
    except Exception:
        st.sidebar.error("API unreachable. Start the backend on :8000.")
        st.stop()

    with st.sidebar:
        st.subheader("Create topic")
        new_name = st.text_input("Topic name")
        new_desc = st.text_input("Description (optional)")
        if st.button("Add topic") and new_name.strip():
            client.create_topic(new_name.strip(), new_desc.strip() or None)
            st.rerun()

    topic_id = _topic_selector(client)
    if not topic_id:
        st.stop()
    tab = st.tabs(["Ask", "Notes", "Revise"])
    with tab[0]:
        tab_ask(client, topic_id)
    with tab[1]:
        tab_notes(client, topic_id)
    with tab[2]:
        tab_revise(client, topic_id)


if __name__ == "__main__":
    main()
