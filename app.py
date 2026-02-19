import os
import re
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta

import bcrypt
import pandas as pd
import plotly.express as px
import streamlit as st
from cryptography.fernet import Fernet
from dotenv import load_dotenv

from chatbot import LLM_Chatbot

# Load hidden environment variables from .env
load_dotenv()

# --- INTERNAL VAULT ENCRYPTION ---
# This simulates the server securely holding the master key in memory
if "fernet_key" not in st.session_state:
    st.session_state.fernet_key = Fernet.generate_key()
    cipher_suite = Fernet(st.session_state.fernet_key)

    # Securely fetch the master key from the .env file!
    raw_master_key = os.environ.get("MASTER_GROQ_KEY", "")

    # Encrypt it instantly in the server's memory
    st.session_state.encrypted_api_key = cipher_suite.encrypt(
        raw_master_key.encode('utf-8'))

# --- DATABASE FUNCTIONS ---


def init_db():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, password TEXT, first_name TEXT, middle_name TEXT, last_name TEXT, dob TEXT, gender TEXT)''')

    # Auto-Migration for New Billing/API & Gender Columns
    c.execute("PRAGMA table_info(users)")
    user_cols = [i[1] for i in c.fetchall()]
    if 'gender' not in user_cols:
        c.execute("ALTER TABLE users ADD COLUMN gender TEXT")
    if 'api_key' not in user_cols:
        c.execute("ALTER TABLE users ADD COLUMN api_key TEXT")
    if 'api_key_expiry' not in user_cols:
        c.execute("ALTER TABLE users ADD COLUMN api_key_expiry TEXT")
    if 'last_card' not in user_cols:
        c.execute("ALTER TABLE users ADD COLUMN last_card TEXT")
    if 'last_exp' not in user_cols:
        c.execute("ALTER TABLE users ADD COLUMN last_exp TEXT")

    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, 
        email TEXT, 
        date TEXT, 
        type TEXT, 
        category TEXT, 
        amount REAL, 
        is_deleted INTEGER DEFAULT 0, 
        deleted_at TEXT,
        is_recurring INTEGER DEFAULT 0,
        FOREIGN KEY(email) REFERENCES users(email)
    )''')

    c.execute("PRAGMA table_info(transactions)")
    cols = [i[1] for i in c.fetchall()]
    if 'is_deleted' not in cols:
        c.execute(
            "ALTER TABLE transactions ADD COLUMN is_deleted INTEGER DEFAULT 0")
    if 'deleted_at' not in cols:
        c.execute("ALTER TABLE transactions ADD COLUMN deleted_at TEXT")
    if 'is_recurring' not in cols:
        c.execute(
            "ALTER TABLE transactions ADD COLUMN is_recurring INTEGER DEFAULT 0")

    c.execute('''CREATE TABLE IF NOT EXISTS budgets (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT, category TEXT, limit_amount REAL, FOREIGN KEY(email) REFERENCES users(email))''')
    c.execute(
        '''CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, email TEXT)''')

    # Persistent Chat History Table
    c.execute('''CREATE TABLE IF NOT EXISTS chats (
        id INTEGER PRIMARY KEY AUTOINCREMENT, 
        email TEXT, 
        role TEXT, 
        content TEXT, 
        timestamp TEXT,
        FOREIGN KEY(email) REFERENCES users(email)
    )''')

    conn.commit()
    conn.close()

# --- CHAT DATABASE FUNCTIONS ---


def save_chat_message(email, role, content):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("INSERT INTO chats (email, role, content, timestamp) VALUES (?, ?, ?, ?)",
              (email, role, content, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_chat_history(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute(
        "SELECT role, content FROM chats WHERE email=? ORDER BY timestamp ASC", (email,))
    rows = c.fetchall()
    conn.close()
    return [{"role": r[0], "content": r[1]} for r in rows]


def clear_chat_history(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM chats WHERE email=?", (email,))
    conn.commit()
    conn.close()

# --- SECURITY & BILLING FUNCTIONS ---


def hash_password(password):
    hashed_bytes = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    return hashed_bytes.decode('utf-8')


def check_password(plain_text, hashed_text):
    if isinstance(hashed_text, str):
        hashed_text = hashed_text.encode('utf-8')
    return bcrypt.checkpw(plain_text.encode('utf-8'), hashed_text)


def save_api_payment(email, api_key, expiry, card, exp):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("UPDATE users SET api_key=?, api_key_expiry=?, last_card=?, last_exp=? WHERE email=?",
              (api_key, expiry, card, exp, email))
    conn.commit()
    conn.close()


def get_user_api_info(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute(
        "SELECT api_key, api_key_expiry, last_card, last_exp FROM users WHERE email=?", (email,))
    res = c.fetchone()
    conn.close()
    return res if res else (None, None, "", "")

# --- LOGIN & SESSION ---


def create_session(email):
    token = str(uuid.uuid4())
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM sessions WHERE email=?", (email,))
    c.execute("INSERT INTO sessions (token, email) VALUES (?, ?)", (token, email))
    conn.commit()
    conn.close()
    return token


def get_session_user(token):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT email FROM sessions WHERE token=?", (token,))
    result = c.fetchone()
    conn.close()
    if result:
        return result[0]
    return None


def clear_session(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM sessions WHERE email=?", (email,))
    conn.commit()
    conn.close()


def create_user(email, password, first, middle, last, dob, gender):
    hashed_pw = hash_password(password)
    try:
        conn = sqlite3.connect('users.db')
        c = conn.cursor()
        c.execute("INSERT INTO users (email, password, first_name, middle_name, last_name, dob, gender) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (email, hashed_pw, first, middle, last, str(dob), gender))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False


def check_user(email, password):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (email,))
    user = c.fetchone()
    conn.close()
    if user:
        stored_hash = user[1]
        if check_password(password, stored_hash):
            return user
    return None


def get_user_details(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (email,))
    user = c.fetchone()
    conn.close()
    return user

# --- TRANSACTION FUNCTIONS ---


def add_transaction(email, date, type, category, amount, is_recurring=False):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("INSERT INTO transactions (email, date, type, category, amount, is_deleted, is_recurring) VALUES (?, ?, ?, ?, ?, 0, ?)",
              (email, str(date), type, category, amount, 1 if is_recurring else 0))
    conn.commit()
    conn.close()


def soft_delete_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    now = datetime.now().isoformat()
    c.execute("UPDATE transactions SET is_deleted=1, deleted_at=? WHERE id=?",
              (now, transaction_id))
    conn.commit()
    conn.close()


def restore_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute(
        "UPDATE transactions SET is_deleted=0, deleted_at=NULL WHERE id=?", (transaction_id,))
    conn.commit()
    conn.close()


def permanent_delete_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
    conn.commit()
    conn.close()


def process_recurring_transactions(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute(
        "SELECT * FROM transactions WHERE email=? AND is_recurring=1 AND is_deleted=0", (email,))
    recurring_items = c.fetchall()

    current_month_start = date.today().replace(day=1)
    added_count = 0

    for item in recurring_items:
        orig_date = datetime.strptime(item[2], "%Y-%m-%d").date()
        if orig_date < current_month_start:
            c.execute("""
                SELECT id FROM transactions 
                WHERE email=? AND category=? AND amount=? AND date LIKE ?
            """, (email, item[4], item[5], f"{current_month_start.strftime('%Y-%m')}%"))

            if not c.fetchone():
                new_date = date.today()
                c.execute("INSERT INTO transactions (email, date, type, category, amount, is_deleted, is_recurring) VALUES (?, ?, ?, ?, ?, 0, 1)",
                          (email, str(new_date), item[3], item[4], item[5]))
                added_count += 1

    conn.commit()
    conn.close()
    return added_count


def cleanup_recycle_bin():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    try:
        c.execute("SELECT id, deleted_at FROM transactions WHERE is_deleted=1")
        for tx_id, del_time_str in c.fetchall():
            if del_time_str:
                try:
                    if datetime.now() - datetime.fromisoformat(del_time_str) > timedelta(days=1):
                        c.execute(
                            "DELETE FROM transactions WHERE id=?", (tx_id,))
                except:
                    pass
        conn.commit()
    except:
        pass
    conn.close()


def get_active_transactions(email):
    conn = sqlite3.connect('users.db')
    df = pd.read_sql_query(
        "SELECT * FROM transactions WHERE email=? AND is_deleted=0", conn, params=(email,))
    conn.close()
    return df


def get_deleted_transactions(email):
    conn = sqlite3.connect('users.db')
    try:
        df = pd.read_sql_query(
            "SELECT * FROM transactions WHERE email=? AND is_deleted=1", conn, params=(email,))
    except:
        df = pd.DataFrame()
    conn.close()
    return df

# --- BUDGET FUNCTIONS ---


def set_budget(email, category, amount):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM budgets WHERE email=? AND category=?",
              (email, category))
    if c.fetchone():
        c.execute("UPDATE budgets SET limit_amount=? WHERE email=? AND category=?",
                  (amount, email, category))
    else:
        c.execute("INSERT INTO budgets (email, category, limit_amount) VALUES (?, ?, ?)",
                  (email, category, amount))
    conn.commit()
    conn.close()


def get_user_budgets(email):
    conn = sqlite3.connect('users.db')
    df = pd.read_sql_query(
        "SELECT * FROM budgets WHERE email=?", conn, params=(email,))
    conn.close()
    return df


def delete_budget(budget_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM budgets WHERE id=?", (budget_id,))
    conn.commit()
    conn.close()

# --- GAMIFICATION LOGIC ---


def calculate_financial_score(df, budgets_df):
    if df.empty:
        return 0, 0, 0
    inc = df[df['type'] == 'Income']['amount'].sum()
    exp = df[df['type'] == 'Expense']['amount'].sum()

    if inc == 0:
        savings_score = 0
    else:
        savings_rate = (inc - exp) / inc
        savings_score = min(max(savings_rate * 100, 0), 50)

    if budgets_df.empty:
        budget_score = 50
    else:
        adherence_points = 0
        total_cats = len(budgets_df)
        exp_grouped = df[df['type'] == 'Expense'].groupby('category')[
            'amount'].sum()
        for _, row in budgets_df.iterrows():
            if exp_grouped.get(row['category'], 0) <= row['limit_amount']:
                adherence_points += 1
        budget_score = (adherence_points / total_cats) * 50

    total_score = int(savings_score + budget_score)
    return total_score, int(savings_score), int(budget_score)


# --- CONFIG ---
st.set_page_config(page_title="SpendSmart Pro",
                   page_icon=":material/account_balance_wallet:", layout="wide")
init_db()

# --- STATE ---
if "chatbot" not in st.session_state:
    st.session_state.chatbot = LLM_Chatbot()
if "last_tx" not in st.session_state:
    st.session_state.last_tx = {"date": datetime.now(
    ), "type": "Expense", "category": "Food", "amount": None}

# --- PERSISTENT LOGIN ---
query_params = st.query_params
session_token = query_params.get("session", None)

if 'logged_in' not in st.session_state:
    st.session_state['logged_in'] = False

if not st.session_state['logged_in'] and session_token:
    user_email = get_session_user(session_token)
    if user_email:
        user_info = get_user_details(user_email)
        if user_info:
            st.session_state['logged_in'] = True
            st.session_state['user_info'] = user_info
            st.toast("Welcome back!")

if 'auth_mode' not in st.session_state:
    st.session_state['auth_mode'] = 'login'


def logout():
    if st.session_state['user_info']:
        clear_session(st.session_state['user_info'][0])
    st.query_params.clear()
    st.session_state['logged_in'] = False
    st.session_state['user_info'] = None
    st.rerun()


# --- MAIN APP ---
if st.session_state['logged_in']:
    user = st.session_state['user_info']
    user_email = user[0]
    first_name = user[2]
    user_gender = user[6] if (
        len(user) > 6 and user[6]) else "Prefer not to say"

    # CHECK API EXPIRATION & DECRYPT VAULT IF VALID
    api_info = get_user_api_info(user_email)
    active_access_token, api_expiry, saved_card, saved_exp = api_info

    is_api_active = False
    if active_access_token and api_expiry:
        if datetime.now() < datetime.fromisoformat(api_expiry):
            is_api_active = True
            cipher_suite = Fernet(st.session_state.fernet_key)
            decrypted_master_key = cipher_suite.decrypt(
                st.session_state.encrypted_api_key).decode('utf-8')
            os.environ["GROQ_API_KEY"] = decrypted_master_key
            st.session_state.chatbot = LLM_Chatbot()
        else:
            save_api_payment(user_email, None, None, saved_card, saved_exp)
            st.toast("Your Premium Access Token has expired. Please renew.")
            active_access_token = None

    # --- SIDEBAR ---
    with st.sidebar:
        st.header(f":material/person: {first_name}'s Space")
        st.subheader(":material/vpn_key: AI Setup")

        if is_api_active:
            st.success(
                f"Premium Active\nExpires: {datetime.fromisoformat(api_expiry).strftime('%d %b %Y, %H:%M')}")
            st.caption(f"**Access Token:** `{active_access_token}`")
        else:
            manual_key = st.text_input(
                "Access Token", type="password", placeholder="SPENDSMART_TKN_...")
            if manual_key:
                st.error(
                    "Please log in with the account that purchased this token.")

        # TIERED PAYMENT & SUBSCRIPTION MANAGEMENT
        with st.expander(":material/workspace_premium: Premium AI Access"):
            if is_api_active:
                days_left = (datetime.fromisoformat(
                    api_expiry) - datetime.now()).days
                refund_amt = max(0, days_left * 8)

                st.caption(
                    f"Cancel to receive a prorated refund of **₹{refund_amt}**.")
                if st.button(":material/cancel: Cancel Subscription", type="secondary", use_container_width=True):
                    save_api_payment(user_email, None, None,
                                     saved_card, saved_exp)
                    st.success(
                        f"Canceled! ₹{refund_amt} refunded to card ending in {saved_card[-4:]}.")
                    time.sleep(2)
                    st.rerun()

                st.divider()
                st.markdown("**Extend Plan:**")
            else:
                st.markdown("**Activate Premium Plan:**")

            plan = st.selectbox("Select Plan", [
                "1 Day - ₹20",
                "1 Month - ₹270",
                "6 Months - ₹3000",
                "1 Year - ₹5800"
            ], label_visibility="collapsed")

            card_num = st.text_input(
                "Card Number", value=saved_card if saved_card else "", placeholder="1234 5678 9012 3456")
            col_exp, col_cvv = st.columns(2)
            with col_exp:
                expiry = st.text_input(
                    "Expiry", value=saved_exp if saved_exp else "", placeholder="MM/YY")
            with col_cvv:
                cvv = st.text_input("CVV", type="password", placeholder="123")

            btn_label = ":material/autorenew: Renew / Extend" if is_api_active else ":material/credit_card: Pay Now"
            if st.button(btn_label, use_container_width=True, type="primary"):
                if card_num and expiry and cvv:
                    card_clean = card_num.replace(" ", "").replace("-", "")
                    is_valid = True
                    err_msg = ""

                    if not (card_clean.isdigit() and len(card_clean) == 16):
                        is_valid = False
                        err_msg = "Invalid Card. Must be 16 digits."
                    elif not (cvv.isdigit() and len(cvv) in [3, 4]):
                        is_valid = False
                        err_msg = "Invalid CVV. Must be 3 or 4 digits."
                    elif not re.match(r"^(0[1-9]|1[0-2])\/\d{2}$", expiry):
                        is_valid = False
                        err_msg = "Invalid Expiry. Must be in MM/YY format."
                    else:
                        try:
                            exp_m, exp_y = map(int, expiry.split('/'))
                            exp_y += 2000
                            if exp_y < datetime.now().year or (exp_y == datetime.now().year and exp_m < datetime.now().month):
                                is_valid = False
                                err_msg = "Your card has expired."
                        except Exception:
                            is_valid = False
                            err_msg = "Could not parse date."

                    if not is_valid:
                        st.error(f":material/warning: {err_msg}")
                    else:
                        with st.spinner("Processing transaction..."):
                            time.sleep(1.5)

                        if "1 Day" in plan:
                            delta = timedelta(days=1)
                        elif "1 Month" in plan:
                            delta = timedelta(days=30)
                        elif "6 Months" in plan:
                            delta = timedelta(days=180)
                        else:
                            delta = timedelta(days=365)

                        if is_api_active:
                            base_date = datetime.fromisoformat(api_expiry)
                        else:
                            base_date = datetime.now()

                        new_expiry_iso = (base_date + delta).isoformat()

                        generated_access_token = f"SPENDSMART_TKN_{uuid.uuid4().hex[:10].upper()}"

                        save_api_payment(
                            user_email, generated_access_token, new_expiry_iso, card_num, expiry)
                        st.success(
                            "Payment Successful! Time added to your account.")
                        time.sleep(1.5)
                        st.rerun()
                else:
                    st.error(
                        ":material/warning: Please fill all payment details.")

        st.divider()

        st.subheader(":material/add_circle: Add Transaction")
        enable_autofill = st.checkbox(":material/bolt: Autofill Last Input")
        is_rec = st.checkbox(":material/autorenew: Monthly Recurring?")

        default_date = st.session_state.last_tx["date"] if enable_autofill else datetime.now(
        )
        default_type = ["Expense", "Income"].index(
            st.session_state.last_tx["type"]) if enable_autofill else 0
        base_categories = ["Food", "Rent", "Salary", "Utilities",
                           "Entertainment", "Shopping", "Other", "+ Custom..."]

        # DYNAMIC UI: Removed st.form wrapper so custom field appears instantly
        d = st.date_input("Date", default_date)
        t = st.radio("Type", ["Expense", "Income"],
                     default_type, horizontal=True)
        cat = st.selectbox("Category", base_categories)

        if cat == "+ Custom...":
            c_final = st.text_input("Enter Custom Category")
        else:
            c_final = cat

        default_amount = st.session_state.last_tx["amount"] if enable_autofill else None
        a = st.number_input("Amount", min_value=0.0,
                            step=10.0, value=default_amount)

        if st.button("Save Transaction", use_container_width=True, type="primary"):
            if a is not None and a > 0 and c_final:
                add_transaction(user_email, d, t, c_final, a, is_rec)
                st.session_state.last_tx = {
                    "date": d, "type": t, "category": c_final, "amount": a}
                st.success("Saved!")
                st.rerun()
            else:
                st.error("Please enter a valid amount and category.")

        st.divider()
        if st.button(":material/logout: Logout", use_container_width=True):
            logout()

    # --- MAIN CONTENT ---
    st.title(f"SpendSmart Pro :material/verified_user:")

    tab1, tab2, tab3, tab4 = st.tabs([
        ":material/analytics: Analytics",
        ":material/account_balance_wallet: Budget Planner",
        ":material/delete: Recycle Bin",
        ":material/smart_toy: AI Advisor"
    ])

    df = get_active_transactions(user_email)
    budgets_df = get_user_budgets(user_email)

    # TAB 1: ANALYTICS
    with tab1:
        if not df.empty:
            score, sav_score, bud_score = calculate_financial_score(
                df, budgets_df)
            score_color = "red" if score < 50 else "orange" if score < 80 else "green"

            st.markdown(f"""
                <div style="padding: 15px; border-radius: 10px; background-color: #f0f2f6; text-align: center; margin-bottom: 5px;">
                    <h3 style="margin:0;"> Financial Health Score</h3>
                    <h1 style="color: {score_color}; font-size: 42px; margin: 0;">{score}/100</h1>
                    <small>{'Excellent! Keep it up!' if score >= 80 else 'Good start, but room to improve.' if score >= 50 else 'Critical: Review your spending.'}</small>
                </div>
            """, unsafe_allow_html=True)

            with st.expander(":material/info: How is my score calculated?"):
                st.markdown(f"""
                Your score is based on two main factors:
                * **Savings Rate ({sav_score}/50 pts):** You earn maximum points if your total expenses are half (or less) of your total income. Log more income or reduce expenses to boost this!
                * **Budget Adherence ({bud_score}/50 pts):** You earn points for every category where you stayed under your set budget limit. Go to the *Budget Planner* tab to check your limits!
                """)

            st.write("")

            inc = df[df['type'] == 'Income']['amount'].sum()
            exp = df[df['type'] == 'Expense']['amount'].sum()
            c1, c2, c3 = st.columns(3)
            c1.metric("Total Income", f"₹{inc:,.2f}")
            c2.metric("Total Expense", f"₹{exp:,.2f}")
            c3.metric("Net Balance", f"₹{inc-exp:,.2f}")
            st.divider()

            st.subheader(":material/trending_down: Monthly Burn Rate")
            if exp > 0:
                df['date_dt'] = pd.to_datetime(df['date'])
                current_month = datetime.now().strftime("%Y-%m")
                month_df = df[(df['date_dt'].dt.strftime(
                    "%Y-%m") == current_month) & (df['type'] == 'Expense')].sort_values('date')
                if not month_df.empty:
                    month_df['Cumulative Spend'] = month_df['amount'].cumsum()
                    st.plotly_chart(px.area(month_df, x='date', y='Cumulative Spend',
                                    title="Cumulative Spending this Month"), use_container_width=True)
                else:
                    st.info("No expenses this month to show burn rate.")
            st.divider()

            c_p, c_l = st.columns(2)
            with c_p:
                if exp > 0:
                    st.plotly_chart(px.pie(df[df['type'] == 'Expense'], values='amount',
                                    names='category', hole=0.4, title="Category Split"), use_container_width=True)
            with c_l:
                if exp > 0:
                    st.plotly_chart(px.bar(df[df['type'] == 'Expense'].groupby('date')['amount'].sum(
                    ).reset_index(), x='date', y='amount', title="Daily Spending"), use_container_width=True)

            st.subheader(":material/list_alt: Transaction Details")

            df_display = df.copy()
            df_display['date_dt'] = pd.to_datetime(df_display['date'])
            df_display['Month'] = df_display['date_dt'].dt.strftime('%Y-%m')
            df_display['Day'] = df_display['date_dt'].dt.strftime('%Y-%m-%d')
            df_display['Recurring'] = df_display['is_recurring'].apply(
                lambda x: "Yes" if x == 1 else "No")

            group_mode = st.radio("Organize Transactions by:", [
                                  "Flat List", "Day", "Month", "Category"], horizontal=True)

            if group_mode == "Flat List":
                df_display['Select'] = False
                edited_df = st.data_editor(df_display[['Select', 'id', 'date', 'type', 'category', 'amount', 'Recurring']], key="main_editor", hide_index=True, use_container_width=True, disabled=[
                                           "id", "date", "type", "category", "amount", "Recurring"], column_config={"Select": st.column_config.CheckboxColumn(required=True)})

                col_del, col_exp = st.columns([1, 4])
                with col_del:
                    if st.button(":material/delete: Trash Selected"):
                        ids = edited_df[edited_df['Select']]['id'].tolist()
                        if ids:
                            for i in ids:
                                soft_delete_transaction(i)
                            st.success(f"Moved {len(ids)} to Bin")
                            st.rerun()
                with col_exp:
                    csv = df.to_csv(index=False).encode('utf-8')
                    st.download_button(
                        ":material/download: Export CSV", csv, "data.csv", "text/csv")
            else:
                group_col = "Day" if group_mode == "Day" else "Month" if group_mode == "Month" else "category"
                groups = sorted(df_display[group_col].unique(
                ), reverse=(group_mode != "Category"))

                today_str = datetime.now().strftime('%Y-%m-%d')
                current_month_str = datetime.now().strftime('%Y-%m')

                for g in groups:
                    sub_df = df_display[df_display[group_col] == g]
                    inc_total = sub_df[sub_df['type']
                                       == 'Income']['amount'].sum()
                    exp_total = sub_df[sub_df['type']
                                       == 'Expense']['amount'].sum()

                    is_open = False
                    if group_mode == "Day" and g == today_str:
                        is_open = True
                    if group_mode == "Month" and g == current_month_str:
                        is_open = True

                    icon = ":material/calendar_today:" if group_mode in [
                        "Day", "Month"] else ":material/label:"
                    header_title = f"{icon} {g} | :material/arrow_downward: Expenses: ₹{exp_total:,.2f} | :material/arrow_upward: Income: ₹{inc_total:,.2f}"

                    with st.expander(header_title, expanded=is_open):
                        if exp_total > 0:
                            if group_mode in ["Day", "Month"]:
                                st.caption("Expense Breakdown by Category")
                                st.bar_chart(sub_df[sub_df['type'] == 'Expense'].groupby(
                                    'category')['amount'].sum())
                            else:
                                st.caption("Expense Trend over Time")
                                st.bar_chart(sub_df[sub_df['type'] == 'Expense'].groupby(
                                    'date')['amount'].sum())

                        sub_df['Select'] = False
                        editor_key = f"editor_{group_mode}_{g}"
                        edited_sub = st.data_editor(
                            sub_df[['Select', 'id', 'date', 'type',
                                    'category', 'amount', 'Recurring']],
                            key=editor_key, hide_index=True, use_container_width=True,
                            disabled=["id", "date", "type",
                                      "category", "amount", "Recurring"],
                            column_config={
                                "Select": st.column_config.CheckboxColumn(required=True)}
                        )

                        col_d, col_e = st.columns([1, 4])
                        with col_d:
                            if st.button(":material/delete: Trash Selected", key=f"trash_{group_mode}_{g}"):
                                ids = edited_sub[edited_sub['Select']
                                                 ]['id'].tolist()
                                if ids:
                                    for i in ids:
                                        soft_delete_transaction(i)
                                    st.success("Moved to Bin")
                                    st.rerun()

        else:
            st.info("No data available. Add a transaction to see analytics.")

    # TAB 2: BUDGETS
    with tab2:
        st.subheader("Set Category Limits")

        c1, c2 = st.columns(2)
        base_cats = ["Food", "Rent", "Utilities", "Entertainment", "Shopping"]
        history_cats = df['category'].unique().tolist() if not df.empty else []
        all_options = list(set(base_cats + history_cats)) + ["+ Custom..."]

        b_cat_choice = c1.selectbox("Category", all_options)

        if b_cat_choice == "+ Custom...":
            b_final_cat = c1.text_input("Enter New Category")
        else:
            b_final_cat = b_cat_choice

        b_lim = c2.number_input("Limit (₹)", min_value=0.0, value=None)

        if st.button("Set Budget", type="primary"):
            if b_final_cat and b_lim is not None and b_lim >= 0:
                set_budget(user_email, b_final_cat, b_lim)
                st.success(f"Budget for '{b_final_cat}' set!")
                st.rerun()
            else:
                st.error("Please enter a valid amount and category.")

        st.divider()
        if not budgets_df.empty:
            st.subheader("Active Budgets")
            exp_sum = df[df['type'] == 'Expense'].groupby(
                'category')['amount'].sum() if not df.empty else {}

            for _, r in budgets_df.iterrows():
                b_id = r['id']
                cat = r['category']
                limit = r['limit_amount']
                spent = exp_sum.get(cat, 0.0)
                p = min(spent / limit, 1.0) if limit > 0 else 0

                col_info, col_btn = st.columns([11, 1])
                with col_info:
                    st.write(f"**{cat}** (₹{spent:,.0f} / ₹{limit:,.0f})")
                    st.progress(p)
                with col_btn:
                    st.write("")
                    if st.button(":material/delete:", key=f"del_b_{b_id}", help=f"Delete {cat} budget"):
                        delete_budget(b_id)
                        st.rerun()
                st.write("")
        else:
            st.info("No budgets set.")

    # TAB 3: RECYCLE BIN
    with tab3:
        st.subheader("Recycle Bin")
        del_df = get_deleted_transactions(user_email)
        if not del_df.empty:
            del_df['Select'] = False
            res_editor = st.data_editor(del_df[['Select', 'id', 'date', 'category', 'amount']],
                                        key="res_editor", hide_index=True, use_container_width=True)

            c_r, c_d = st.columns(2)
            with c_r:
                if st.button(":material/restore_from_trash: Restore Selected"):
                    ids = res_editor[res_editor['Select']]['id'].tolist()
                    for i in ids:
                        restore_transaction(i)
                    st.success("Restored!")
                    st.rerun()
            with c_d:
                if st.button(":material/delete_forever: Permanently Delete"):
                    ids = res_editor[res_editor['Select']]['id'].tolist()
                    for i in ids:
                        permanent_delete_transaction(i)
                    st.success("Deleted permanently!")
                    st.rerun()
        else:
            st.info("Recycle bin is empty.")

    # TAB 4: ADVISOR
    with tab4:
        st.caption(
            "Ask specific questions about your spending. (Type **clear** to erase chat history)")

        if not df.empty:
            exp_df = df[df['type'] == 'Expense']
            summary = f"Income: ₹{df[df['type'] == 'Income']['amount'].sum()}\nExpenses: ₹{exp_df['amount'].sum()}\nBreakdown:\n{exp_df.groupby('category')['amount'].sum().to_string()}"
        else:
            summary = "No transactions recorded yet."
        budget_str = budgets_df.to_string() if not budgets_df.empty else "No budgets set."

        chat_history = get_chat_history(user_email)
        for msg in chat_history:
            st.chat_message(msg["role"]).write(msg["content"])

        if prompt := st.chat_input("Ask advisor"):
            if prompt.strip().lower() == "clear":
                clear_chat_history(user_email)
                if user_email in st.session_state.chatbot.history_store:
                    st.session_state.chatbot.history_store[user_email].messages = [
                    ]
                st.rerun()
            else:
                st.chat_message("user").write(prompt)
                save_chat_message(user_email, "user", prompt)

                if is_api_active:
                    with st.spinner("Thinking..."):
                        resp = st.session_state.chatbot.get_response(user_email, prompt, {
                            "financial_context": summary,
                            "budget_context": budget_str,
                            "name": first_name,
                            "gender": user_gender
                        })
                        st.chat_message("assistant").write(resp)
                        save_chat_message(user_email, "assistant", resp)
                else:
                    error_msg = ":material/warning: Please purchase a Premium Plan in the sidebar to chat with the AI."
                    st.error(error_msg)

else:
    # AUTH
    st.title("SpendSmart Pro :material/lock:")
    st.caption("Secured with BCrypt Encryption")
    if st.session_state.auth_mode == 'login':
        email = st.text_input("Email")
        pwd = st.text_input("Password", type="password")

        st.info("Move the trigger to exactly 69 to unlock the login button")
        slider_val = st.slider("Verification", 0, 100,
                               label_visibility="collapsed")

        if slider_val == 69:
            if st.button("Login", use_container_width=True, type="primary"):
                u = check_user(email, pwd)
                if u:
                    st.session_state.logged_in = True
                    st.session_state.user_info = u
                    st.query_params["session"] = create_session(email)
                    st.rerun()
                else:
                    st.error("Invalid Credentials")
        else:
            st.button(":material/lock: Login Locked",
                      disabled=True, use_container_width=True)

        if st.button("Create Account"):
            st.session_state.auth_mode = 'signup'
            st.rerun()

    else:
        st.button(":material/arrow_back: Back to Login",
                  on_click=lambda: st.session_state.update(auth_mode='login'))

        f = st.text_input("First Name")
        e = st.text_input("Email")
        p = st.text_input("Password", type="password")

        col_dob, col_gen = st.columns(2)
        with col_dob:
            dob = st.date_input("Date of Birth", min_value=datetime(
                1900, 1, 1), max_value=datetime.today())
        with col_gen:
            gender = st.selectbox(
                "Gender", ["Male", "Female", "Other", "Prefer not to say"])

        st.info("Move the trigger to exactly 69 to unlock the Sign Up button")
        slider_val = st.slider(
            "Verification", 0, 100, label_visibility="collapsed", key="signup_slider")

        if slider_val == 69:
            if st.button("Sign Up", use_container_width=True, type="primary"):
                if create_user(e, p, f, "", "", dob, gender):
                    st.success("Account created successfully! Please log in.")
                    time.sleep(1.5)
                    st.session_state.auth_mode = 'login'
                    st.rerun()
                else:
                    st.error("Email already exists.")
        else:
            st.button(":material/lock: Sign Up Locked",
                      disabled=True, use_container_width=True)
