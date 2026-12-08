import asyncio
import os

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import InMemoryRunner
from google.genai import types

load_dotenv()  # copy the values in .env into os.environ

# 1. MODEL: how ADK talks to the Lehmus server (through LiteLLM)
MODEL_ID = os.environ.get("LEHMUS_MODEL", "jwwqblcgkizlhxjjbkcp")   # set in .env

model = LiteLlm(
    model=f"openai/{MODEL_ID}",
    api_base=os.environ["LEHMUS_API_BASE"],
    api_key=os.environ["LEHMUS_API_KEY"],
)

# 2. AGENT: a model plus a role (instruction). It has no tools yet.
agent = LlmAgent(
    name="hello_agent",
    model=model,
    instruction="You are a helpful assistant. Answer in one short sentence.",
)

async def main():
    # 3. RUNNER: the engine that runs agents and records every event
    runner = InMemoryRunner(agent=agent, app_name="hello_app")

    # 4. SESSION: one conversation. It stores the history and the shared `state` dict.
    session = await runner.session_service.create_session(
        app_name="hello_app", user_id="student"
    )

    # 5. MESSAGE: ADK messages are Content objects made of Parts (text, images...)
    msg = types.Content(role="user", parts=[types.Part(text="What is the capital of France?")])

    # 6. RUN: the runner yields a stream of Events (model replies, tool calls, ...)
    async for event in runner.run_async(
        user_id="student", session_id=session.id, new_message=msg
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    print(f"[{event.author}] {part.text}")

asyncio.run(main())