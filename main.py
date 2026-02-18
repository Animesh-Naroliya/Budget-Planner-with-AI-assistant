import streamlit as st
from database import DatabaseManager
from views import AuthPage, DashboardPage

# 1. Streamlit Page Configuration
st.set_page_config(page_title="SpendSmart OOP", layout="wide")

# 2. Session State Initialization
if 'logged_in' not in st.session_state:
    st.session_state['logged_in'] = False
if 'user_info' not in st.session_state:
    st.session_state['user_info'] = None

# 3. Initialize Database
db = DatabaseManager("users.db")

# 4. Main Controller Logic
def main():
    if st.session_state['logged_in']:
        # Instantiate and render the Dashboard Object
        dashboard = DashboardPage(db, st.session_state['user_info'])
        dashboard.render()
    else:
        # Instantiate and render the Auth Object
        auth = AuthPage(db)
        auth.render()

if __name__ == "__main__":
    main()