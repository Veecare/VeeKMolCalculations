import streamlit as st
import pandas as pd
import os
import random
import re
from datetime import datetime

# ======================================================
# Page config
# ======================================================
st.set_page_config(page_title="Chemistry Quiz Trainer", layout="wide")

# ======================================================
# Constants
# ======================================================
PROGRESS_FILE = "student_progress.csv"
PROGRESS_COLUMNS = [
    "Timestamp",
    "Question",
    "Topic",
    "Difficulty",
    "Student Raw Answer",
    "Student Response",
    "Is Correct",
    "Correct Answer",
]

# ======================================================
# Initialize session state
# ======================================================
def init_state():
    defaults = {
        "current_index": 0,
        "correct_count": 0,
        "total_attempts": 0,
        "last_answer": "",
        "last_filters": (None, None),
        "filtered_questions": [],
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

init_state()

# ======================================================
# Progress helpers
# ======================================================
def ensure_progress_csv():
    """Ensure progress CSV exists and has required columns."""
    if os.path.exists(PROGRESS_FILE):
        df = pd.read_csv(PROGRESS_FILE)
        # Add any missing columns with sensible defaults
        for col in PROGRESS_COLUMNS:
            if col not in df.columns:
                if col == "Timestamp":
                    df[col] = pd.NaT
                elif col == "Is Correct":
                    df[col] = False
                else:
                    df[col] = ""
        # Reorder columns
        df = df[PROGRESS_COLUMNS]
        df.to_csv(PROGRESS_FILE, index=False)
    else:
        df = pd.DataFrame(columns=PROGRESS_COLUMNS)
        df.to_csv(PROGRESS_FILE, index=False)

def load_progress() -> pd.DataFrame:
    ensure_progress_csv()
    df = pd.read_csv(PROGRESS_FILE)
    # Coerce Timestamp to datetime if present
    if "Timestamp" in df.columns:
        with pd.option_context("mode.chained_assignment", None):
            try:
                df["Timestamp"] = pd.to_datetime(df["Timestamp"])
            except Exception:
                df["Timestamp"] = pd.NaT
    return df

def append_progress(row: dict):
    df = load_progress()
    # Clean row to known columns
    clean = {col: row.get(col, "") for col in PROGRESS_COLUMNS}
    df = pd.concat([df, pd.DataFrame([clean])], ignore_index=True)
    df.to_csv(PROGRESS_FILE, index=False)

# ======================================================
# Question bank (sample set; extend as needed)
# ======================================================
question_bank = [
    # Structure 1.4.1 — Mole
    {"topic": "Moles & Avogadro", "difficulty": "Easy", "question": "How many particles are in 2 mol of CO2?", "answer": "1.204e24 particles"},
    {"topic": "Moles & Avogadro", "difficulty": "Easy", "question": "Convert 0.5 mol of H2O to number of molecules.", "answer": "3.01e23 molecules"},
    {"topic": "Moles & Avogadro", "difficulty": "Medium", "question": "How many atoms are in 3 mol of O2?", "answer": "3.61e24 atoms"},
    {"topic": "Moles & Avogadro", "difficulty": "Medium", "question": "Number of entities in 1.25 mol of NaCl?", "answer": "7.53e23 entities"},
    {"topic": "Moles & Avogadro", "difficulty": "Hard", "question": "Convert 4.5 mol of electrons to number of electrons.", "answer": "2.71e24 electrons"},

    # Structure 1.4.2 — Relative Mass
    {"topic": "Relative Mass", "difficulty": "Easy", "question": "Calculate Mr of H2O.", "answer": "18.0 g/mol"},
    {"topic": "Relative Mass", "difficulty": "Easy", "question": "Calculate Mr of CO2.", "answer": "44.0 g/mol"},
    {"topic": "Relative Mass", "difficulty": "Medium", "question": "Calculate Mr of Na2SO4.", "answer": "142.0 g/mol"},
    {"topic": "Relative Mass", "difficulty": "Medium", "question": "Calculate Mr of C6H12O6.", "answer": "180.0 g/mol"},
    {"topic": "Relative Mass", "difficulty": "Hard", "question": "Mr of Al2(SO4)3?", "answer": "342.0 g/mol"},
]

# ======================================================
# Sidebar controls
# ======================================================
st.sidebar.title("Practice Filters")
selected_topic = st.sidebar.selectbox(
    "Select topic", ["All"] + sorted(set(q["topic"] for q in question_bank))
)
selected_difficulty = st.sidebar.selectbox(
    "Select difficulty", ["All", "Easy", "Medium", "Hard"]
)

# ======================================================
# Dynamic filtering
# ======================================================
current_filters = (selected_topic, selected_difficulty)
if ("filtered_questions" not in st.session_state) or (
    current_filters != st.session_state["last_filters"]
):
    st.session_state["filtered_questions"] = [
        q
        for q in question_bank
        if (selected_topic == "All" or q["topic"] == selected_topic)
        and (selected_difficulty == "All" or q["difficulty"] == selected_difficulty)
    ]
    random.shuffle(st.session_state["filtered_questions"])
    st.session_state["current_index"] = 0
    st.session_state["last_answer"] = ""
    st.session_state["last_filters"] = current_filters

# ======================================================
# Answer checking (robust numeric + unit handling)
# ======================================================
def check_answer(student_input: str, correct_answer: str, tol: float = 0.005):
    """
    Returns:
      (True, None)                  -> fully correct
      (None, expected_unit: str)    -> numeric ok within tol, but unit wrong/missing
      (False, expected_unit_or_None)-> incorrect
    """
    def normalize_unit(u: str) -> str:
        u = (u or "").strip().lower()
        u = u.replace("×", "x").replace("·", " ").replace("−", "-")
        u = re.sub(r"[\,\(\)\[\]\{\}]", "", u)  # keep dots for g/mol pattern below
        u = re.sub(r"\s+", " ", u).strip()
        canon = {
            "mol": "mol", "mole": "mol", "moles": "mol",
            "atom": "atom", "atoms": "atom",
            "electron": "electron", "electrons": "electron",
            "molecule": "entity", "molecules": "entity",
            "particle": "entity", "particles": "entity",
            "entity": "entity", "entities": "entity",
            "g/mol": "g/mol", "g per mol": "g/mol",
            "g mol^-1": "g/mol", "g mol-1": "g/mol",
            "gram per mole": "g/mol", "grams per mole": "g/mol",
        }
        if u in canon:
            return canon[u]
        if re.fullmatch(r"g\s*/\s*mol", u):
            return "g/mol"
        if re.fullmatch(r"g\s*mol\s*\^?-?1", u):
            return "g/mol"
        return u

    def extract_value_and_unit(s: str):
        if s is None:
            return None, ""
        t = s.strip().replace("×", "x")
        # accept decimal comma when no dot present
        if t.count(",") == 1 and t.count(".") == 0:
            t = t.replace(",", ".")
        # a) a x 10^b
        m = re.search(r"([+-]?\d+(?:\.\d+)?)\s*(?:[x\*]\s*10\s*\^?\s*([+-]?\d+))", t, flags=re.I)
        if m:
            return float(m.group(1)) * (10 ** int(m.group(2))), t[m.end():].strip()
        # b) 10^b (implicit coefficient 1)
        m = re.search(r"\b10\s*\^?\s*([+-]?\d+)", t, flags=re.I)
        if m:
            return 10 ** int(m.group(1)), t[m.end():].strip()
        # c) aEb
        m = re.search(r"([+-]?\d*\.?\d+)\s*[eE]\s*([+-]?\d+)", t)
        if m:
            return float(m.group(1)) * (10 ** int(m.group(2))), t[m.end():].strip()
        # d) plain float/int
        m = re.search(r"([+-]?\d+(?:\.\d+)?)", t)
        if m:
            return float(m.group(1)), t[m.end():].strip()
        return None, t.strip()

    s_val, s_unit_raw = extract_value_and_unit(student_input)
    c_val, c_unit_raw = extract_value_and_unit(correct_answer)

    # Non-numeric fallback
    if s_val is None or c_val is None:
        return (student_input or "").strip().lower() == (correct_answer or "").strip().lower(), None

    # Numeric comparison with tolerance (guard c_val=0)
    if c_val == 0:
        numeric_ok = abs(s_val) <= tol
    else:
        numeric_ok = abs(s_val - c_val) / abs(c_val) <= tol

    s_unit = normalize_unit(s_unit_raw)
    c_unit = normalize_unit(c_unit_raw)

    if numeric_ok:
        if c_unit and s_unit != c_unit:
            return None, c_unit
        return True, None
    else:
        return False, c_unit if c_unit else None

# ======================================================
# Header
# ======================================================
st.title("🧪 Chemistry Quiz Trainer")
st.caption("Robust answer checking, progress tracking, and built-in analytics.")

# ======================================================
# Main question panel
# ======================================================
if len(st.session_state["filtered_questions"]) == 0:
    st.warning("No questions available for this selection!")
else:
    idx = st.session_state["current_index"] % len(st.session_state["filtered_questions"])
    q = st.session_state["filtered_questions"][idx]

    with st.container(border=True):
        st.markdown(f"**Topic:** {q['topic']} &nbsp;&nbsp; | &nbsp;&nbsp; **Difficulty:** {q['difficulty']}")
        st.markdown(f"**Question:** {q['question']}")

        st.session_state["last_answer"] = st.text_input(
            "Type your answer here:",
            value=st.session_state["last_answer"],
            key=f"input_{idx}",
            placeholder="e.g., 1.204 × 10^24 particles  or  18 g/mol",
        )

        cols = st.columns([1, 1, 1.2])
        submit = cols[0].button("Submit Answer", use_container_width=True)
        next_q = cols[1].button("Next Question", use_container_width=True)
        prev_q = cols[2].button("Previous Question", use_container_width=True)

        if submit:
            st.session_state["total_attempts"] += 1
            result, expected_unit = check_answer(st.session_state["last_answer"], q["answer"])

            if result is True:
                st.session_state["correct_count"] += 1
                st.success("✅ Correct!")
                student_response_label = "Correct"
                is_correct = True
                st.session_state["last_answer"] = ""  # clear on correct
            elif result is None:
                st.warning(f"🟨 Almost correct — expected unit: **{expected_unit}**")
                student_response_label = "Almost correct"
                is_correct = False
            else:
                st.error(f"❌ Incorrect. Correct answer: **{q['answer']}**")
                student_response_label = "Incorrect"
                is_correct = False

            # Save progress
            append_progress({
                "Timestamp": datetime.now().isoformat(timespec="seconds"),
                "Question": q["question"],
                "Topic": q["topic"],
                "Difficulty": q["difficulty"],
                "Student Raw Answer": st.session_state["last_answer"],
                "Student Response": student_response_label,
                "Is Correct": is_correct,
                "Correct Answer": q["answer"],
            })

        if next_q:
            st.session_state["current_index"] += 1
            st.session_state["last_answer"] = ""
            try:
                st.rerun()
            except Exception:
                st.experimental_rerun()

        if prev_q:
            st.session_state["current_index"] = max(0, st.session_state["current_index"] - 1)
            st.session_state["last_answer"] = ""
            try:
                st.rerun()
            except Exception:
                st.experimental_rerun()

# ======================================================
# Sidebar progress + controls
# ======================================================
st.sidebar.markdown("---")
st.sidebar.subheader("Progress")
overall_accuracy = (
    (st.session_state["correct_count"] / st.session_state["total_attempts"]) * 100
    if st.session_state["total_attempts"] > 0
    else 0.0
)
st.sidebar.metric("Correct", st.session_state["correct_count"])
st.sidebar.metric("Attempts", st.session_state["total_attempts"])
st.sidebar.metric("Accuracy", f"{overall_accuracy:.1f}%")

# Reset / Export
with st.sidebar.expander("⚙️ Data Controls", expanded=False):
    colA, colB = st.columns(2)
    reset = colA.button("Reset Progress", use_container_width=True)
    export = colB.button("Reload Data", use_container_width=True)

    if reset:
        if os.path.exists(PROGRESS_FILE):
            os.remove(PROGRESS_FILE)
        st.session_state["correct_count"] = 0
        st.session_state["total_attempts"] = 0
        st.session_state["current_index"] = 0
        st.session_state["last_answer"] = ""
        st.session_state["last_filters"] = (None, None)
        ensure_progress_csv()
        st.success("Progress has been reset. Start a new session now.")
        try:
            st.rerun()
        except Exception:
            st.experimental_rerun()

    if export:
        # Reload dataframe from disk to reflect any external edits
        _ = load_progress()
        st.info("Progress data reloaded from disk.")

# Provide a download button for the CSV
progress_df = load_progress()
csv_bytes = progress_df.to_csv(index=False).encode("utf-8")
st.sidebar.download_button(
    "⬇️ Download Progress CSV",
    data=csv_bytes,
    file_name="student_progress.csv",
    mime="text/csv",
    use_container_width=True,
)

# ======================================================
# Analytics section (main area)
# ======================================================
st.markdown("---")
st.header("📊 Analytics")

if progress_df.empty or progress_df["Question"].isna().all():
    st.info("No attempts recorded yet. Answer some questions to see analytics!")
else:
    # Derive a tidy frame for calculations
    df = progress_df.copy()
    # Normalize types
    if "Timestamp" in df:
        try:
            df["Timestamp"] = pd.to_datetime(df["Timestamp"])
        except Exception:
            pass

    # Overall KPIs
    total = len(df)
    correct = int(df["Is Correct"].sum()) if "Is Correct" in df else int((df["Student Response"] == "Correct").sum())
    accuracy = (correct / total * 100.0) if total else 0.0
    st.success(f"**Overall:** {correct}/{total} correct  —  {accuracy:.1f}%")

    tabs = st.tabs(["By Topic", "By Difficulty", "Over Time", "Raw Log"])

    # By Topic
    with tabs[0]:
        group_cols = ["Topic"]
        agg = df.groupby(group_cols).agg(
            Attempts=("Question", "count"),
            Correct=("Is Correct", "sum")
        ).reset_index()
        # if Is Correct missing (shouldn't happen), fallback
        if "Correct" not in agg or agg["Correct"].isna().all():
            agg = df.groupby(group_cols).agg(
                Attempts=("Question", "count"),
                Correct=("Student Response", lambda s: (s == "Correct").sum())
            ).reset_index()
        agg["Accuracy %"] = (agg["Correct"] / agg["Attempts"] * 100).round(1)
        st.dataframe(agg.sort_values("Accuracy %", ascending=False), use_container_width=True)
        # Chart
        try:
            chart_df = agg.set_index("Topic")["Accuracy %"]
            st.bar_chart(chart_df)
        except Exception:
            pass

    # By Difficulty
    with tabs[1]:
        group_cols = ["Difficulty"]
        agg = df.groupby(group_cols).agg(
            Attempts=("Question", "count"),
            Correct=("Is Correct", "sum")
        ).reset_index()
        if "Correct" not in agg or agg["Correct"].isna().all():
            agg = df.groupby(group_cols).agg(
                Attempts=("Question", "count"),
                Correct=("Student Response", lambda s: (s == "Correct").sum())
            ).reset_index()
        agg["Accuracy %"] = (agg["Correct"] / agg["Attempts"] * 100).round(1)
        st.dataframe(agg.sort_values("Difficulty"), use_container_width=True)
        try:
            chart_df = agg.set_index("Difficulty")["Accuracy %"]
            st.bar_chart(chart_df)
        except Exception:
            pass

    # Over Time (daily accuracy)
    with tabs[2]:
        if "Timestamp" in df and df["Timestamp"].notna().any():
            df["Date"] = df["Timestamp"].dt.date
            daily = df.groupby("Date").agg(
                Attempts=("Question", "count"),
                Correct=("Is Correct", "sum")
            ).reset_index()
            if "Correct" not in daily or daily["Correct"].isna().all():
                daily["Correct"] = df.groupby("Date")["Student Response"].apply(lambda s: (s == "Correct").sum()).values
            daily["Accuracy %"] = (daily["Correct"] / daily["Attempts"] * 100).round(1)
            st.dataframe(daily, use_container_width=True)
            try:
                st.line_chart(daily.set_index("Date")["Accuracy %"])
            except Exception:
                pass
        else:
            st.info("No timestamps available yet. New submissions will include timestamps automatically.")

    # Raw Log
    with tabs[3]:
        st.dataframe(df.sort_values("Timestamp", na_position="last"), use_container_width=True)

# Footer note
st.caption("Tip: Answers accept formats like `1.204e24`, `1.204 × 10^24`, `10^24`, and units like `g/mol`, `g mol^-1`, `molecules/particles` etc.")
