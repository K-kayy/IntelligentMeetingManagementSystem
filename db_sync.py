from datetime import datetime, timezone
import streamlit as st
from supabase import create_client


@st.cache_resource
def get_supabase():
    return create_client(
        st.secrets["supabase"]["url"],
        st.secrets["supabase"]["key"],
    )


@st.cache_data(ttl=2)
def fetch_remote_row(session_id: str = "default") -> dict | None:
    client = get_supabase()
    res = (
        client.table("meeting_state")
        .select("*")
        .eq("session_id", session_id)
        .execute()
    )
    return res.data[0] if res.data else None


def save_shared_state(state_payload: dict, session_id: str = "default") -> None:
    client = get_supabase()
    status_label = "open" if state_payload.get("voting_open") else "closed"
    client.table("meeting_state").upsert(
        {
            "session_id": session_id,
            "status": status_label,
            "payload": state_payload,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    ).execute()
    fetch_remote_row.clear()


def load_shared_state(session_id: str = "default") -> dict | None:
    row = fetch_remote_row(session_id=session_id)
    if not row:
        return None
    payload = row.get("payload")
    return payload if isinstance(payload, dict) and payload else None


def write_session_state(status: str, session_id: str = "default") -> None:
    current = load_shared_state(session_id=session_id) or {}
    current["status"] = status
    if status == "open":
        current["voting_open"] = True
    elif status == "closed":
        current["voting_open"] = False
    save_shared_state(current, session_id=session_id)


def read_session_state(session_id: str = "default") -> dict | None:
    return fetch_remote_row(session_id=session_id)