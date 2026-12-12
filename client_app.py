from pathlib import Path
import uuid
import streamlit as st
from meeting_engine import MeetingEngine, style_seating_dataframe
from stitch_theme import apply_stitch_style, render_stitch_header

st.set_page_config(page_title="Client Dashboard — Quorum & Voting", layout="wide")
apply_stitch_style()

if "voter_id" not in st.session_state:
    st.session_state.voter_id = f"voter_{uuid.uuid4().hex[:8]}"


@st.cache_resource
def get_engine() -> MeetingEngine:
    # Client reads the live frame published by the server process; only server opens camera index 1
    return MeetingEngine(enable_camera=False)


engine = get_engine()
members_info = engine.get_members_info()
member_names = [m["Name"] for m in members_info]


@st.fragment(run_every="1s")
def live_client_view():
    snap = engine.get_summary()

    render_stitch_header(
        session_tag="CLIENT PORTAL · MEMBER ATTENDANCE & VOTING",
        title_text="တိုက်ရိုက် အစည်းအဝေးနှင့် မဲပေးခန်းမ · Live Meeting & Voting Room",
        subtitle_text="မျက်နှာစိစစ်တက်ရောက်မှု၊ အစည်းအဝေးအထမြောက်မှု (၂/၃)၊ မိုက်ခရိုဖုန်းတောင်းဆိုမှုနှင့် မဲပေးခြင်း",
        quorum_ok=snap["quorum_ok"],
        present_count=snap["present_count"],
        total_members=snap["total_members"],
    )

    col_cam, col_vote = st.columns([1.2, 1])

    with col_cam:
        st.subheader("Attendance Camera · မျက်နှာစိစစ် ကင်မရာ")
        frame_bgr, cam_err = engine.get_frame_copy()
        if frame_bgr is not None:
            st.image(frame_bgr, channels="BGR", width="stretch")
        elif cam_err:
            st.warning(cam_err)
        else:
            st.info("Waiting for server camera stream... Make sure `server_app.py` is running.")

        st.markdown("### Request to Speak (Mic) · ဆွေးနွေးရန် မိုက်ခရိုဖုန်း တောင်းဆိုမှု")
        if member_names:
            selected_member = st.selectbox(
                "Select Member / ကိုယ်စားလှယ် ရွေးချယ်ရန်",
                options=member_names,
                key="client_member_select",
            )
            speaker = st.text_input(
                "Or Type Custom Name (Optional)",
                value="",
                placeholder=selected_member,
                key="client_speaker_input",
            )
            effective_speaker = speaker.strip() or selected_member
        else:
            effective_speaker = st.text_input(
                "Representative Name / ကိုယ်စားလှယ်အမည်",
                value="",
                placeholder="Enter your name",
                key="client_speaker_input",
            )

        topic = st.text_input(
            "Speaking Topic / ဆွေးနွေးမည့် အကြောင်းအရာ",
            value="",
            placeholder="Enter discussion topic",
            key="client_topic_input",
        )
        if st.button("Request Microphone · မိုက်ခရိုဖုန်း တောင်းဆိုမည်", key="client_mic_btn"):
            engine.request_mic(effective_speaker, topic)
            st.toast("Mic request sent to server.")

        if snap["mic_requests"]:
            st.caption(
                "Speaker Queue: "
                + " | ".join(
                    f"{idx + 1}. {m['name']} ({m['seat']}) — {m['topic']}"
                    for idx, m in enumerate(snap["mic_requests"])
                )
            )
        else:
            st.caption("Speaker Queue: None")

        if snap["discussion_log"]:
            st.markdown("#### Floor Discussion Log · ဆွေးနွေးချက် မှတ်တမ်း")
            for entry in snap["discussion_log"][-6:]:
                st.write(f"**[{entry['time']}] {entry['speaker']}:** {entry['note']}")

    with col_vote:
        st.subheader("Live Voting · တိုက်ရိုက် မဲပေးခြင်း")
        if snap["question"]:
            st.info(f"**Question / အဆို:** {snap['question']}")
        else:
            st.caption("Waiting for server to upload a question...")

        st.write(f"**Voting Status:** {'Open / မဲပေးနေဆဲ' if snap['voting_open'] else 'Closed / ပိတ်သိမ်းထားသည်'}")
        can_vote = bool(snap["voting_open"] and snap["question"])

        b1, b2, b3 = st.columns(3)
        if b1.button("Yes · ထောက်ခံ", disabled=not can_vote, width="stretch", key="vote_yes"):
            ok, msg = engine.cast_vote(st.session_state.voter_id, "Yes")
            (st.success if ok else st.warning)(msg)
        if b2.button("No · ကန့်ကွက်", disabled=not can_vote, width="stretch", key="vote_no"):
            ok, msg = engine.cast_vote(st.session_state.voter_id, "No")
            (st.success if ok else st.warning)(msg)
        if b3.button("Abstain · ကြားနေ", disabled=not can_vote, width="stretch", key="vote_abstain"):
            ok, msg = engine.cast_vote(st.session_state.voter_id, "Abstain")
            (st.success if ok else st.warning)(msg)

        st.divider()
        st.subheader("Live Vote Totals · မဲရလဒ်စာရင်း")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Votes", snap["total_votes"])
        m2.metric("Yes · ထောက်ခံ", snap["yes_count"])
        m3.metric("No · ကန့်ကွက်", snap["no_count"])
        m4.metric("Abstain · ကြားနေ", snap["abstain_count"])

        st.divider()
        st.subheader("Meeting Summary File · အစည်းအဝေး အကျဉ်းချုပ်ဖိုင်")
        if st.button("Prepare Latest Summary File", width="stretch", key="client_prep_summary"):
            d_path, c_path = engine.export_summary_files()
            st.session_state.client_summary_files = (str(d_path), str(c_path))
        elif "client_summary_files" not in st.session_state:
            d_path, c_path = engine.get_latest_summary_files(create_if_missing=False)
            if d_path and c_path:
                st.session_state.client_summary_files = (str(d_path), str(c_path))

        if "client_summary_files" in st.session_state:
            d_path = Path(st.session_state.client_summary_files[0])
            c_path = Path(st.session_state.client_summary_files[1])
            dl1, dl2 = st.columns(2)
            if d_path.exists():
                dl1.download_button(
                    label="Download .docx",
                    data=d_path.read_bytes(),
                    file_name=d_path.name,
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    width="stretch",
                    key="client_dl_docx",
                )
            if c_path.exists():
                dl2.download_button(
                    label="Download .csv",
                    data=c_path.read_bytes(),
                    file_name=c_path.name,
                    mime="text/csv",
                    width="stretch",
                    key="client_dl_csv",
                )
        else:
            st.caption("Click **Prepare Latest Summary File** or wait for the server to export a summary.")

    st.divider()
    st.subheader("Seating Plan Attendance (Green = PRESENT, Red = ABSENT)")
    seat_df = engine.get_seating_dataframe()
    st.dataframe(style_seating_dataframe(seat_df), width="stretch", hide_index=True)


live_client_view()