"""
app.py — Streamlit UI for Kisan Mitra 🌱

A single-page app where a smallholder farmer describes a crop problem (and can
optionally upload a leaf/plant photo), enters their location, and gets a
practical, weather-aware recommendation.

All the "thinking" lives in backend/agent.py — this file is only the UI.

This Streamlit app is kept as an optional fallback/demo. The primary UI is now
the React app in /frontend talking to the FastAPI backend (/backend/api.py).
Both reuse the exact same get_advice() from backend/agent.py.
"""

import os
import sys

# agent.py now lives in /backend. Add it to the import path so this fallback
# keeps working without moving app.py.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))

import streamlit as st

from agent import get_advice

# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Kisaan Mitra", page_icon="🌱", layout="centered")

st.title("🌱 Kisaan Mitra")
st.caption("Your crop's problem. Today's weather. One clear answer.")

# We keep the last answer in session_state so it survives reruns (e.g. when the
# user interacts with other widgets). No database, no persistence beyond this.
if "advice" not in st.session_state:
    st.session_state.advice = None
if "asked" not in st.session_state:
    st.session_state.asked = None  # the question we answered, for the chat bubble

# ---------------------------------------------------------------------------
# Input form
# ---------------------------------------------------------------------------
with st.form("advice_form"):
    question = st.text_area(
        "Describe the problem",
        placeholder="e.g. My tomato leaves have yellow spots and are curling. What should I do?",
        height=110,
    )

    col1, col2 = st.columns([1, 1])
    with col1:
        location = st.text_input("Your location (city)", placeholder="e.g. Nagpur")
    with col2:
        uploaded_image = st.file_uploader(
            "Photo of the plant/leaf (optional)", type=["jpg", "jpeg", "png"]
        )

    submitted = st.form_submit_button("🔍 Get Advice", use_container_width=True)

# Show a preview of the uploaded photo so the farmer knows it was received.
if uploaded_image is not None:
    st.image(uploaded_image, caption="Uploaded photo", width=280)

# ---------------------------------------------------------------------------
# Handle submission
# ---------------------------------------------------------------------------
if submitted:
    if not question and uploaded_image is None:
        st.warning("Please describe the problem or upload a photo (or both).")
    elif not location:
        st.warning("Please enter your location so I can check the weather.")
    else:
        # Read the image bytes + mime type if a photo was uploaded.
        image_bytes = None
        image_mime = "image/jpeg"
        if uploaded_image is not None:
            image_bytes = uploaded_image.getvalue()
            image_mime = uploaded_image.type or "image/jpeg"

        with st.spinner("Thinking — checking the weather and your crop..."):
            answer = get_advice(
                question=question,
                location=location,
                image_bytes=image_bytes,
                image_mime_type=image_mime,
                api_key=os.getenv("GEMINI_API_KEY"),
            )

        st.session_state.advice = answer
        st.session_state.asked = question or "(photo only)"

# ---------------------------------------------------------------------------
# Display the answer as a chat-style bubble
# ---------------------------------------------------------------------------
if st.session_state.advice:
    st.divider()
    # The farmer's message
    with st.chat_message("user"):
        st.write(st.session_state.asked)
    # The agent's response
    with st.chat_message("assistant", avatar="🌱"):
        st.markdown(st.session_state.advice)

# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.divider()
st.caption(
    "⚡ Powered by Gemini + Open-Meteo · Hackathon prototype (Agents for Good). "
    "Advice is AI-generated — verify with a local expert before major action."
)
