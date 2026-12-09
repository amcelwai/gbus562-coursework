"""Settings: model choice, token prices, API key status and Reset test data."""

from __future__ import annotations

import streamlit as st

import agent
import approvals
import settings
import ui

prefs = settings.load()
OTHER = "Other model id…"

if note := st.session_state.pop("set_toast", None):
    st.toast(note, icon=":material/check_circle:")

# ------------------------------------------------------------------ model and prices

with st.container(border=True):
    st.subheader("Model", anchor=False)
    choices = settings.MODEL_CHOICES + [OTHER]
    current = prefs["model"]
    choice = st.selectbox("Model used to draft replies", choices,
                          index=choices.index(current) if current in choices else len(choices) - 1,
                          key="set_model", help=f"Default: {settings.DEFAULT_MODEL}")
    model_id = choice
    if choice == OTHER:
        model_id = st.text_input("Model id", current if current not in settings.MODEL_CHOICES else "",
                                 key="set_model_other", placeholder="claude-…").strip()

    st.subheader("Prices", anchor=False)
    st.caption(f"US dollars per million tokens for **{model_id or 'this model'}**, from Anthropic's pricing "
               "page. AI Activity multiplies each call's tokens by these prices.")
    saved = prefs["prices"].get(model_id) or {}
    with st.container(horizontal=True):
        price_in = st.number_input("Input price ($ per 1M tokens)", min_value=0.0, step=0.1, format="%.2f",
                                   value=saved.get("input"), placeholder="Not set", key=f"set_in_{model_id}")
        price_out = st.number_input("Output price ($ per 1M tokens)", min_value=0.0, step=0.1, format="%.2f",
                                    value=saved.get("output"), placeholder="Not set", key=f"set_out_{model_id}")
    if (price_in is None) != (price_out is None):
        st.warning("Enter both prices, or leave both empty.", icon=":material/warning:")

    if st.button("Save settings", type="primary", icon=":material/save:", key="set_save",
                 disabled=not model_id or (price_in is None) != (price_out is None)):
        prefs["model"] = model_id
        if price_in is not None and price_out is not None:
            prefs["prices"][model_id] = {"input": price_in, "output": price_out}
        else:
            prefs["prices"].pop(model_id, None)
        settings.save(prefs)
        ui.mark_seen()
        st.session_state.set_toast = f"Saved. New drafts use {model_id}."
        st.rerun()
    if model_id != settings.DEFAULT_MODEL:
        st.caption(f"The project default is {settings.DEFAULT_MODEL}.")

# ------------------------------------------------------------------ API key

with st.container(border=True):
    st.subheader("Claude API key", anchor=False)
    source = agent.key_source()
    if source:
        st.success(f"Found: {source}. The key is only read on the server and is never shown, saved or logged.",
                   icon=":material/key:")
    else:
        st.error("No API key found. Set ANTHROPIC_API_KEY, or put API-Key.txt in the folder above the repo.",
                 title="Drafting won't work", icon=":material/key_off:")

# ------------------------------------------------------------------ reset


@st.dialog("Reset test data")
def reset_dialog() -> None:
    st.write("This restores the calendar from calendar_original.json and clears every approval status and "
             "the Sent folder. Settings, inbox emails and both run logs (log.jsonl, calls.jsonl) are not touched.")
    with st.container(horizontal=True):
        if st.button("Reset", type="primary", icon=":material/restart_alt:", key="reset-yes"):
            approvals.reset_test_data()
            ui.mark_seen()
            st.session_state.set_toast = "Test data reset."
            st.rerun()
        if st.button("Keep my data", type="tertiary", key="reset-no"):
            st.rerun()


with st.container(border=True):
    st.subheader("Test data", anchor=False)
    st.caption("Put the calendar back to the start and clear approvals and Sent, so the same email can be run "
               "again from the same calendar. The run logs are never changed.")
    if st.button("Reset test data", icon=":material/restart_alt:", key="reset-open"):
        reset_dialog()
