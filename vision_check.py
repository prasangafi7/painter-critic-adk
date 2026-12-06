import asyncio

from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from agents import model, attach_canvas            # reuse the SAME model and eyes
from painter_tools import fill_background, draw_circle

# A secret picture the model is never told about in text
fill_background("white")
draw_circle(40, 160, 25, "purple")                  # purple circle, bottom-left

checker = LlmAgent(
    name="vision_check",
    model=model,
    instruction="Describe the image you are shown. Be precise about colors and positions.",
    #before_model_callback=attach_canvas,            # the only way it can know
)

async def main():
    runner = InMemoryRunner(agent=checker, app_name="vision_check")
    session = await runner.session_service.create_session(app_name="vision_check", user_id="student")
    msg = types.Content(role="user", parts=[types.Part(
        text="What shape and color is on the canvas, and in which corner?")])
    async for event in runner.run_async(user_id="student", session_id=session.id, new_message=msg):
        for part in (event.content.parts if event.content else []):
            if part.text:
                print(f"[{event.author}] {part.text}")


asyncio.run(main())
