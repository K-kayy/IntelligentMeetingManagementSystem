import base64
from pathlib import Path
import streamlit as st
from meeting_engine import EMBLEM_CANDIDATES, LOGO_CANDIDATES, resolve_asset_path


def _image_to_data_uri(path: Path | None) -> str | None:
    if not path or not path.exists():
        return None
    suffix = path.suffix.lower()
    mime = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/png"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def apply_stitch_style():
    st.markdown(
        """
        <style>
          .stApp {
            background-color: #F7F9FB;
            color: #191C1E;
          }
          .stitch-top-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            margin-bottom: 12px;
            padding: 8px 4px;
          }
          .stitch-logo-img {
            height: 76px;
            width: auto;
            object-fit: contain;
          }
          .stitch-logo-placeholder {
            height: 76px;
            min-width: 76px;
            border: 1px dashed #6B6D78;
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.72rem;
            color: #444651;
            padding: 4px 8px;
            background: #ECEEF0;
          }
          .stitch-banner {
            background: linear-gradient(135deg, #00236F 0%, #1E3A8A 100%);
            color: #FFFFFF;
            border: 1px solid #00236F;
            border-radius: 10px;
            padding: 18px 22px;
            margin-bottom: 14px;
          }
          .stitch-meta {
            color: #B6C4FF;
            font-size: 0.85rem;
            font-weight: 600;
            letter-spacing: 0.03em;
          }
          .stitch-title {
            color: #FFFFFF;
            font-size: 1.5rem;
            font-weight: 700;
            margin: 4px 0;
          }
          .stitch-sub {
            color: #E1E1EF;
            font-size: 0.92rem;
            margin: 0;
          }
          .stitch-pill-ok {
            display: inline-block;
            background-color: #99EFE5;
            color: #004D47;
            font-weight: 700;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.85rem;
          }
          .stitch-pill-no {
            display: inline-block;
            background-color: #FFDAD6;
            color: #93000A;
            font-weight: 700;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.85rem;
          }
          .stitch-emblem-title {
            text-align: center;
            color: #00236F;
            font-weight: 700;
            font-size: 1.15rem;
            line-height: 1.4;
          }
          .stitch-emblem-sub {
            text-align: center;
            color: #1E3A8A;
            font-weight: 600;
            font-size: 0.95rem;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_stitch_header(
    session_tag: str,
    title_text: str,
    subtitle_text: str,
    quorum_ok: bool,
    present_count: int,
    total_members: int,
):
    logo_uri = _image_to_data_uri(resolve_asset_path(LOGO_CANDIDATES))
    emblem_uri = _image_to_data_uri(resolve_asset_path(EMBLEM_CANDIDATES))

    left_html = (
        f'<img src="{logo_uri}" alt="Pyidaungsu Hluttaw Logo" class="stitch-logo-img" />'
        if logo_uri
        else '<div class="stitch-logo-placeholder">Extract<br/>stitch_ui_for_mps.zip</div>'
    )
    right_html = (
        f'<img src="{emblem_uri}" alt="State Emblem" class="stitch-logo-img" />'
        if emblem_uri
        else '<div class="stitch-logo-placeholder">State<br/>Emblem</div>'
    )

    st.markdown(
        f"""
        <div class="stitch-top-row">
          <div>{left_html}</div>
          <div>
            <div class="stitch-emblem-title">
              ပြည်ထောင်စုသမ္မတမြန်မာနိုင်ငံတော် · The Republic of Union of Myanmar
            </div>
            <div class="stitch-emblem-sub">
              ပြည်ထောင်စုလွှတ်တော် · The Pyidaungsu Hluttaw
            </div>
          </div>
          <div>{right_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    badge_cls = "stitch-pill-ok" if quorum_ok else "stitch-pill-no"
    status_label = "MEETING OK (2/3 Quorum)" if quorum_ok else "MEETING NOT OK (< 2/3 Quorum)"

    st.markdown(
        f"""
        <div class="stitch-banner">
          <div class="stitch-meta">{session_tag} · တက်ရောက်သူ {present_count}/{total_members}</div>
          <div class="stitch-title">{title_text}</div>
          <p class="stitch-sub">{subtitle_text}</p>
          <div style="margin-top: 10px;">
            <span class="{badge_cls}">{status_label}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )