from datetime import datetime
from pathlib import Path
import uuid
import streamlit as st
from db_sync import load_shared_state, save_shared_state
from meeting_engine import MeetingEngine, style_seating_dataframe
from stitch_theme import apply_stitch_style, render_stitch_header

st.set_page_config(page_title="Client Dashboard — Quorum & Voting", layout="wide")
apply_stitch_style()

SESSION_ID = "default"

if "voter_id" not in st.session_state:
    st.session_state.voter_id = f"voter_{uuid.uuid4().hex[:8]}"


@st.cache_resource
def get_engine() -> MeetingEngine:
    return MeetingEngine(enable_camera=False)


engine = get_engine()
members_info = engine.get_members_info()
member_names = [m["Name"] for m in members_info]


def get_merged_state() -> dict:
    base = {
        "question": "",
        "voting_open": False,
        "quorum_ok": False,
        "present_count": 0,
        "absent_count": len(members_info),
        "total_members": len(members_info),
        "present_members": [],
        "absent_members": member_names,
        "total_votes": 0,
        "yes_count": 0,
        "no_count": 0,
        "abstain_count": 0,
        "mic_requests": [],
        "discussion_log": [],
        "votes_by_voter": {},
    }
    remote = load_shared_state(SESSION_ID)
    if remote:
        base.update(remote)
    return base


def submit_vote_to_db(voter_id: str, choice: str) -> tuple[bool, str]:
    state = get_merged_state()
    if not state.get("voting_open") or not state.get("question"):
        return False, "Voting is currently closed or no question is active."

    votes_by_voter = dict(state.get("votes_by_voter") or {})
    votes_by_voter[voter_id] = choice

    yes_count = sum(1 for v in votes_by_voter.values() if v == "Yes")
    no_count = sum(1 for v in votes_by_voter.values() if v == "No")
    abstain_count = sum(1 for v in votes_by_voter.values() if v == "Abstain")
    total_votes = len(votes_by_voter)

    state["votes_by_voter"] = votes_by_voter
    state["yes_count"] = yes_count
    state["no_count"] = no_count
    state["abstain_count"] = abstain_count
    state["total_votes"] = total_votes

    save_shared_state(state, session_id=SESSION_ID)
    return True, f"Recorded vote: {choice}"


def submit_mic_request_to_db(speaker_name: str, topic: str) -> tuple[bool, str]:
    clean_name = (speaker_name or "").strip()
    clean_topic = (topic or "").strip()
    if not clean_name:
        return False, "Please select or enter a name first."

    seat_label = "N/A"
    for m in members_info:
        if m.get("Name") == clean_name:
            seat_label = m.get("Seat", "N/A")
            break

    state = get_merged_state()
    queue = list(state.get("mic_requests") or [])
    queue.append(
        {
            "name": clean_name,
            "seat": seat_label,
            "topic": clean_topic or "General remark",
            "time": datetime.now().strftime("%H:%M:%S"),
        }
    )
    state["mic_requests"] = queue
    save_shared_state(state, session_id=SESSION_ID)
    return True, "Mic request sent."


@st.fragment(run_every="2s")
def live_client_view():
    snap = get_merged_state()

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
            st.info("Live state syncs via Supabase across server and client apps.")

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
            ok, msg = submit_mic_request_to_db(effective_speaker, topic)
            (st.toast if ok else st.warning)(msg)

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
            ok, msg = submit_vote_to_db(st.session_state.voter_id, "Yes")
            (st.success if ok else st.warning)(msg)
        if b2.button("No · ကန့်ကွက်", disabled=not can_vote, width="stretch", key="vote_no"):
            ok, msg = submit_vote_to_db(st.session_state.voter_id, "No")
            (st.success if ok else st.warning)(msg)
        if b3.button("Abstain · ကြားနေ", disabled=not can_vote, width="stretch", key="vote_abstain"):
            ok, msg = submit_vote_to_db(st.session_state.voter_id, "Abstain")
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