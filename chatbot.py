import os
import json
from typing import Dict, Any
from dotenv import load_dotenv
from langchain_community.chat_message_histories import ChatMessageHistory
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_groq import ChatGroq

# Load environment variables if you have a .env file
load_dotenv()

# Limit conversation history to keep the AI focused
MAX_HISTORY_MESSAGES = 10 

class LLM_Chatbot:
    def __init__(self):
        # Initialize Groq Model
        # Ensure you provide the API Key in the app sidebar or .env
        self.llm = ChatGroq(
            model=os.environ.get("GROQ_MODEL", "llama3-8b-8192"), 
            temperature=0.5, # Balanced creativity and factual accuracy
            api_key=os.environ.get("GROQ_API_KEY")
        )
        self.chain = self._build_chain()
        self.history_store: Dict[str, ChatMessageHistory] = {}
        
    def _generate_system_prompt(self, user_data: Dict[str, Any]) -> str:
        """Generates the persona and context for the AI."""
        financial_context = user_data.get('financial_context', 'No transactions found.')
        budget_context = user_data.get('budget_context', 'No budgets set.')
        user_name = user_data.get('name', 'User')

        system_prompt = (
            f"You are **SpendSmart AI**, the personal CFO for {user_name}.\n"
            f"### FINANCIAL DATA:\n{financial_context}\n\n"
            f"### BUDGET GOALS:\n{budget_context}\n\n"
            f"**Your Rules:**\n"
            f"1. Compare spending strictly against the Budget Goals provided.\n"
            f"2. If they are over budget, be stern and warn them.\n"
            f"3. If they are under budget, congratulate them.\n"
            f"4. Use Markdown formatting (bolding, lists) for readability."
        )
        return system_prompt

    def _build_chain(self):
        """Constructs the LangChain processing pipeline."""
        prompt = ChatPromptTemplate.from_messages([
            MessagesPlaceholder(variable_name="system_message"), 
            MessagesPlaceholder(variable_name="history"),
            ("human", "{input}"),
        ])
        return prompt | self.llm | StrOutputParser()
    
    def _get_session_history(self, session_id: str) -> ChatMessageHistory:
        """Retrieves or creates chat history for a specific user session."""
        if session_id not in self.history_store:
            self.history_store[session_id] = ChatMessageHistory()
        return self.history_store[session_id]

    def get_response(self, conversation_id: str, user_message: str, user_data: Dict[str, Any]) -> str:
        """Main method to get a chat response from the AI."""
        session_id = str(conversation_id)
        system_text = self._generate_system_prompt(user_data)
        history = self._get_session_history(session_id)
        
        try:
            # Invoke the chain with context, history, and user input
            result = self.chain.invoke({
                "input": user_message,
                "system_message": [SystemMessage(content=system_text)],
                "history": history.messages
            })
        except Exception as e:
            result = f"I encountered an error connecting to the AI service: {e}"

        # Update history
        history.add_user_message(user_message)
        history.add_ai_message(result)
        self._trim_history_buffer(history)
        
        return result

    def _trim_history_buffer(self, history: ChatMessageHistory, max_messages: int = MAX_HISTORY_MESSAGES) -> None:
        """Keeps conversation history manageable."""
        if len(history.messages) > max_messages:
            history.messages = history.messages[-max_messages:]

    def generate_spending_review(self, transactions_summary: str, budget_summary: str) -> str:
        """
        Special feature: Audits the spending and returns a structured report.
        """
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
            # We use a direct invocation here, bypassing the chat history for a fresh audit
            messages = [SystemMessage(content=system_text), HumanMessage(content="Audit my finances please.")]
            response = self.llm.invoke(messages)
            return response.content
        except Exception as e:
            return f"Error generating review: {e}"