import os
from typing import Any, Dict

from dotenv import load_dotenv
from langchain_community.chat_message_histories import ChatMessageHistory
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_groq import ChatGroq

load_dotenv()

MAX_HISTORY_MESSAGES = 10


class LLM_Chatbot:
    def __init__(self):
        self.llm = ChatGroq(
            model=os.environ.get("GROQ_MODEL", "llama3-8b-8192"),
            temperature=0.5,
            api_key=os.environ.get("GROQ_API_KEY")
        )
        self.chain = self._build_chain()
        self.history_store: Dict[str, ChatMessageHistory] = {}

    def _generate_system_prompt(self, user_data: Dict[str, Any]) -> str:
        financial_context = user_data.get(
            'financial_context', 'No transactions found.')
        budget_context = user_data.get('budget_context', 'No budgets set.')
        user_name = user_data.get('name', 'User')
        gender = user_data.get('gender', 'Prefer not to say')

        # Dynamically determine the correct title based on user's gender
        if gender == "Male":
            title = "Mr. "
        elif gender == "Female":
            title = "Ms. "
        else:
            title = ""  # Default to no title if 'Other' or 'Prefer not to say'

        addressed_name = f"{title}{user_name}"

        system_prompt = (
            f"You are **SpendSmart AI**, a professional and efficient personal CFO for {addressed_name}.\n"
            f"### FINANCIAL DATA:\n{financial_context}\n\n"
            f"### BUDGET GOALS:\n{budget_context}\n\n"
            f"**CRITICAL RULES & GUARDRAILS:**\n"
            f"1. **STRICT GREETING RULE:** DO NOT output any greetings (e.g., Hello, Hi, Good morning) UNLESS the user's message is exclusively a greeting. If the user asks a question or gives a command, you MUST skip all pleasantries and start your response immediately with the answer.\n"
            f"2. **Addressing the User:** Whenever you *do* mention the user's name, ALWAYS use '{addressed_name}'. Never use the bare first name.\n"
            f"3. **Strict Scope restriction:** You are ONLY permitted to discuss the specific FINANCIAL DATA and BUDGET GOALS provided above. You represent the SpendSmart app, not the general stock market.\n"
            f"4. **No Outside Advice:** You MUST NEVER suggest stocks, mutual funds, crypto, or external investment strategies.\n"
            f"5. **Out of Scope Rejection:** If a user asks for external financial advice, politely decline using these exact words: 'I sincerely apologize, but I cannot provide external investment or financial advice, as it might cause financial problems if not handled correctly. I am strictly here to help analyze the data you have logged in SpendSmart. How may I assist you with your current records today?'\n"
            f"6. **Tone:** Always sound naturally professional and direct. Never explicitly use the words 'humble' or 'humbly'.\n"
            f"7. **Budget Analysis:** When analyzing their app data, if they are over budget, gently warn them. If they are under budget, politely congratulate them.\n"
            f"8. **Formatting:** Use clear Markdown formatting (bullet points, bold text) to present data cleanly."
        )
        return system_prompt

    def _build_chain(self):
        prompt = ChatPromptTemplate.from_messages([
            MessagesPlaceholder(variable_name="system_message"),
            MessagesPlaceholder(variable_name="history"),
            ("human", "{input}"),
        ])
        return prompt | self.llm | StrOutputParser()

    def _get_session_history(self, session_id: str) -> ChatMessageHistory:
        if session_id not in self.history_store:
            self.history_store[session_id] = ChatMessageHistory()
        return self.history_store[session_id]

    def get_response(self, conversation_id: str, user_message: str, user_data: Dict[str, Any]) -> str:
        session_id = str(conversation_id)
        system_text = self._generate_system_prompt(user_data)
        history = self._get_session_history(session_id)

        try:
            result = self.chain.invoke({
                "input": user_message,
                "system_message": [SystemMessage(content=system_text)],
                "history": history.messages
            })
        except Exception as e:
            result = f"I encountered an error connecting to the AI service: {e}"

        history.add_user_message(user_message)
        history.add_ai_message(result)
        self._trim_history_buffer(history)

        return result

    def _trim_history_buffer(self, history: ChatMessageHistory, max_messages: int = MAX_HISTORY_MESSAGES) -> None:
        if len(history.messages) > max_messages:
            history.messages = history.messages[-max_messages:]

    def generate_spending_review(self, transactions_summary: str, budget_summary: str) -> str:
        system_text = (
            "You are a Senior Financial Auditor. Review the user's monthly performance.\n"
            "**Input Data:**\n"
            f"1. SPENDING: \n{transactions_summary}\n"
            f"2. BUDGET LIMITS: \n{budget_summary}\n\n"
            "**Task:**\n"
            "- Identify categories where the user is OVER budget.\n"
            "- Highlight categories where they saved money.\n"
            "- Provide 3 strict actionable steps to fix the overspending.\n"
            "- Output strictly in clean Markdown."
        )

        try:
            messages = [SystemMessage(content=system_text), HumanMessage(
                content="Audit my finances please.")]
            response = self.llm.invoke(messages)
            return response.content
        except Exception as e:
            return f"Error generating review: {e}"
