import asyncio
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)  # LoopAgent prints a notice in 2.14.1

from google.adk.runners import InMemoryRunner
from google.genai import types

from agents import painting_loop

APP = "painter_critic"
USER = "student"
LOG_FILE = "conversation_log.txt"


def log(line: str, file) -> None:
    """Print a line to the terminal AND write it to the log file."""
    print(line)
    file.write(line + "\n")
    file.flush()  # write now, so the log survives even if the run is stopped


async def main():
    runner = InMemoryRunner(agent=painting_loop, app_name=APP)
    session = await runner.session_service.create_session(app_name=APP, user_id=USER)
    msg = types.Content(role="user", parts=[types.Part(text="Start painting.")])

    with open(LOG_FILE, "w", encoding="utf-8") as f:
        round_no = 0
        previous_author = None

        async for event in runner.run_async(user_id=USER, session_id=session.id, new_message=msg):
            # a new round starts whenever the painter speaks right after the critic (or first)
            if event.author == "painter" and previous_author != "painter":
                round_no += 1
                log(f"\n========== ROUND {round_no} ==========", f)
            if event.author == "critic" and previous_author != "critic":
                log(f"---------- critic review of round {round_no} ----------", f)
            previous_author = event.author

            for part in (event.content.parts if event.content else []):
                if part.text:
                    log(f"[{event.author}] {part.text}", f)
                if part.function_call:
                    log(f"[{event.author}] TOOL CALL: {part.function_call.name}({part.function_call.args})", f)
                if part.function_response:
                    log(f"    -> RESULT: {part.function_response.response}", f)

            if event.actions and event.actions.escalate:
                log("=== The critic called exit_loop: painting finished ===", f)

        log(f"\n=== Done after {round_no} round(s). Images are in the rounds/ folder. ===", f)


if __name__ == "__main__":
    asyncio.run(main())