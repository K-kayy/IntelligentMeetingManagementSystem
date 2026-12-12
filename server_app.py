from pathlib import Path
import streamlit as st
from meeting_engine import MeetingEngine, style_seating_dataframe
from stitch_theme import apply_stitch_style, render_stitch_header

st.set_page_config(page_title="Server Dashboard — Quorum & Voting Control", layout="wide")
apply_stitch_style()

# Optional admin passcode (set to "" if you only want admin member selection)
ADMIN_PASSCODE = "admin123"


@st.cache_resource
def get_engine() -> MeetingEngine:
    return MeetingEngine(enable_camera=True)


engine = get_engine()
members_info = engine.get_members_info()
admin_members = [m for m in members_info if int(m.get("is_admin", 0)) == 1]


def check_admin_access() -> bool:
    if "admin_authenticated" not in st.session_state:
        st.session_state.admin_authenticated = False

    if st.session_state.admin_authenticated:
        return True

    st.subheader("Admin Verification · စီမံခန့်ခွဲသူ အတည်ပြုခြင်း")
    if admin_members:
        admin_labels = [f"{a['Member_ID']} — {a['Name']} ({a['Seat']})" for a in admin_members]
        st.selectbox("Admin Account", options=admin_labels, key="admin_acct_select")
    code_input = st.text_input("Admin Passcode", type="password", key="admin_pass_input")
    if st.button("Unlock Server Controls", type="primary", key="btn_unlock_admin"):
        if not ADMIN_PASSCODE or code_input == ADMIN_PASSCODE:
            st.session_state.admin_authenticated = True
            st.rerun()
        else:
            st.error("Invalid passcode.")
    return False


@st.fragment(run_every="1s")
def live_server_view():
    snap = engine.get_summary()

    render_stitch_header(
        session_tag="SERVER CONTROL · ADMIN & QUORUM MANAGEMENT",
        title_text="Server Control Dashboard · အစည်းအဝေး ထိန်းချုပ်မှု ခန်းမ",
        subtitle_text="AI Face Check-In, 2/3 Quorum Verification, Motion Upload/Close, Discussion Log & Summary Export",
        quorum_ok=snap["quorum_ok"],
        present_count=snap["present_count"],
        total_members=snap["total_members"],
    )

    if not check_admin_access():
        return

    left, right = st.columns([1.2, 1])

    with left:
        st.subheader("AI Camera Check-In · AI မျက်နှာစိစစ်ခြင်း")
        frame_bgr, cam_err = engine.get_frame_copy()
        if cam_err:
            st.warning(cam_err)
        elif frame_bgr is not None:
            st.image(frame_bgr, channels="BGR", width="stretch")
        else:
            st.info("Starting camera stream...")

        st.subheader("Seat Attendance (Present vs. Absent)")
        c_pres, c_abs = st.columns(2)
        with c_pres:
            st.markdown(f"**Present ({snap['present_count']})**")
            st.write(", ".join(snap["present_members"]) if snap["present_members"] else "None")
        with c_abs:
            st.markdown(f"**Absent ({snap['absent_count']})**")
            st.write(", ".join(snap["absent_members"]) if snap["absent_members"] else "None")

        st.markdown("### Speaker Queue & Floor Discussion Log")
        if snap["mic_requests"]:
            for idx, m in enumerate(snap["mic_requests"], start=1):
                st.write(f"{idx}. **{m['name']}** (Seat `{m['seat']}`, `{m['time']}`) — *{m['topic']}*")
        else:
            st.caption("No microphone requests yet.")

        note_speaker = st.text_input("Speaker / Chair Name", value="", placeholder="e.g., Chair / Member name", key="note_speaker_input")
        note_text = st.text_input("Add Discussion Note / Transcript Entry", value="", placeholder="Enter spoken point or discussion note...", key="note_text_input")
        if st.button("Add Discussion Note", key="btn_add_note"):
            engine.add_discussion_note(note_speaker, note_text)
            st.toast("Discussion note recorded.")

        if snap["discussion_log"]:
            for entry in snap["discussion_log"][-6:]:
                st.caption(f"[{entry['time']}] {entry['speaker']}: {entry['note']}")

    with right:
        st.subheader("Upload & Close Voting Question")
        q_text = st.text_input(
            "Voting / Discussion Question",
            placeholder="Type your question here...",
            key="server_q_input",
        )
        b_up, b_close = st.columns(2)
        if b_up.button("Upload Question", type="primary", width="stretch", key="btn_upload_q"):
            if q_text.strip():
                engine.upload_question(q_text)
                st.success("Question uploaded and voting opened.")
            else:
                st.warning("Please enter a question first.")

        if b_close.button("Close Voting", width="stretch", key="btn_close_v"):
            engine.close_voting()
            st.info("Voting closed.")

        clear_mics = st.checkbox("Also clear speaking/mic queue on reset", value=False, key="chk_clear_mics")
        clear_disc = st.checkbox("Also clear floor discussion log on reset", value=False, key="chk_clear_disc")
        if st.button("Reset Voting / New Session", width="stretch", key="btn_reset_round"):
            engine.reset_voting_round(clear_mic_requests=clear_mics, clear_discussion=clear_disc)
            st.session_state.pop("last_export", None)
            st.info("Voting round reset. Ready for a new question or session.")

        st.write(f"**Active Question:** {snap['question'] or 'None'}")
        st.write(f"**Voting State:** {'Open' if snap['voting_open'] else 'Closed'}")

        st.divider()
        st.subheader("Voting Summary")
        s1, s2 = st.columns(2)
        s1.metric("Total No. of Members", snap["total_members"])
        s2.metric("Total Voting Members", snap["total_votes"])

        v1, v2, v3 = st.columns(3)
        v1.metric("Total Yes · ထောက်ခံ", snap["yes_count"])
        v2.metric("Total No · ကန့်ကွက်", snap["no_count"])
        v3.metric("Total Abstain · ကြားနေ", snap["abstain_count"])

        st.divider()
        if st.button("Generate Summary File (.docx & .csv)", type="primary", width="stretch", key="btn_export"):
            docx_path, csv_path = engine.export_summary_files()
            st.session_state.last_export = (str(docx_path), str(csv_path))

        if "last_export" in st.session_state:
            d_path_str, c_path_str = st.session_state.last_export
            d_path = Path(d_path_str)
            c_path = Path(c_path_str)
            st.success(f"Generated in `outputs/`:\n- `{d_path.name}`\n- `{c_path.name}`")

            dl1, dl2 = st.columns(2)
            if d_path.exists():
                dl1.download_button(
                    label="Download .docx",
                    data=d_path.read_bytes(),
                    file_name=d_path.name,
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    width="stretch",
                    key="dl_docx_btn",
                )
            if c_path.exists():
                dl2.download_button(
                    label="Download .csv",
                    data=c_path.read_bytes(),
                    file_name=c_path.name,
                    mime="text/csv",
                    width="stretch",
                    key="dl_csv_btn",
                )

    st.divider()
    st.subheader("Seating Plan Attendance (Green = PRESENT, Red = ABSENT)")
    seat_df = engine.get_seating_dataframe()
    st.dataframe(style_seating_dataframe(seat_df), width="stretch", hide_index=True)


live_server_view()