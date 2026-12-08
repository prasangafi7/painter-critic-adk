import io
import os

from dotenv import load_dotenv
from google.adk.agents import LlmAgent, LoopAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.lite_llm import LiteLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.tools import exit_loop
from google.genai import types
from PIL import Image, ImageDraw, ImageFont                    # GRID

from painter_tools import canvas, PAINTER_TOOLS, CRITIC_TOOLS
from prompts import CRITIC_INSTRUCTION, PAINTER_INSTRUCTION

load_dotenv()

# ---------- The model: the same "brain" for both agents ----------
MODEL_ID = os.environ.get("LEHMUS_MODEL", "jwwqblcgkizlhxjjbkcp")   # set in .env

model = LiteLlm(
    model=f"openai/{MODEL_ID}",
    api_base=os.environ["LEHMUS_API_BASE"],
    api_key=os.environ["LEHMUS_API_KEY"],
)

OUTPUT_DIR = "rounds"
MAX_ROUNDS = 30
MAX_CRITIC_CHECKS = 6   # pixel/scan checks the Critic may make per review

# GRID: settings for the measuring grid shown to the models
GRID_SCALE = 3     # show the canvas 3x larger (200 -> 600 px)
GRID_STEP = 20     # a grid line every 20 canvas pixels
GRID_MARGIN = 30   # white border for the coordinate labels


# ---------- Callback: save the canvas after every Painter turn ----------
def save_round(callback_context: CallbackContext):
    """Runs automatically after every Painter turn: saves rounds/round_XXX.png."""
    n = callback_context.state.get("round", 0) + 1
    callback_context.state["round"] = n
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    canvas.save(f"{OUTPUT_DIR}/round_{n:03d}.png")      # the CLEAN image, no grid
    print(f"--- saved {OUTPUT_DIR}/round_{n:03d}.png ---")
    return None


# GRID: an enlarged copy of the canvas with grid lines and coordinate labels
def with_grid(img: Image.Image) -> Image.Image:
    """Return an enlarged copy with a labelled grid. The real canvas is not changed."""
    size = img.width
    big = img.resize((size * GRID_SCALE, size * GRID_SCALE), Image.NEAREST)  # NEAREST keeps edges sharp
    side = size * GRID_SCALE + 2 * GRID_MARGIN
    out = Image.new("RGB", (side, side), "white")
    out.paste(big, (GRID_MARGIN, GRID_MARGIN))
    draw = ImageDraw.Draw(out)
    font = ImageFont.load_default()
    for v in range(0, size + 1, GRID_STEP):
        p = GRID_MARGIN + v * GRID_SCALE
        draw.line([(p, GRID_MARGIN), (p, GRID_MARGIN + size * GRID_SCALE)], fill=(128, 128, 128), width=1)
        draw.line([(GRID_MARGIN, p), (GRID_MARGIN + size * GRID_SCALE, p)], fill=(128, 128, 128), width=1)
        draw.text((p - 8, 8), str(v), fill="black", font=font)   # x labels along the top
        draw.text((2, p - 6), str(v), fill="black", font=font)   # y labels down the left side
    return out


# GRID: the note sent with every image, built from the constants so it can never drift
GRID_NOTE = (
    f"This is the current 200x200 canvas, shown {GRID_SCALE}x enlarged with a measuring grid. "
    f"The numbers along the top (x) and left side (y) are canvas coordinates; "
    f"grid lines are every {GRID_STEP} pixels. Use them to read positions. "
    "The grid and labels are only a measuring aid, NOT part of the painting."
)


# ---------- Callback: the "eyes" (adds the current canvas to the request) ----------
def attach_canvas(callback_context: CallbackContext, llm_request: LlmRequest):
    """Runs before EVERY model call: shows the model the current canvas, with a grid."""
    buffer = io.BytesIO()
    with_grid(canvas).save(buffer, format="PNG")                 # GRID: send the gridded copy
    llm_request.contents.append(
        types.Content(
            role="user",
            parts=[
                types.Part(text=GRID_NOTE),
                types.Part.from_bytes(data=buffer.getvalue(), mime_type="image/png"),
            ],
        )
    )
    return None


# ---------- The Critic's "fresh eyes" ----------
CRITIC_TOOL_NAMES = {t.__name__ for t in CRITIC_TOOLS} | {"exit_loop"}


def _is_own_tool_step(content: types.Content) -> bool:
    """True for the Critic's OWN tool calls and their results in this review."""
    for part in content.parts or []:
        call = part.function_call or part.function_response
        if call and call.name in CRITIC_TOOL_NAMES:
            return True
    return False


def critic_view(callback_context: CallbackContext, llm_request: LlmRequest):
    """Critic sees the current canvas plus its OWN checks: no Painter summary, no history.

    Order of the request: [canvas image] -> [critic tool call] -> [tool result] -> ...
    Without keeping its own steps, the Critic would never see what its
    measurements returned and would just measure again.
    """
    own_steps = [c for c in llm_request.contents if _is_own_tool_step(c)]
    llm_request.contents = []
    attach_canvas(callback_context, llm_request)      # the image comes first
    llm_request.contents.extend(own_steps)            # then its own checks, in order
    return None


# ---------- The Critic's check limit ----------
def limit_checks(tool, args, tool_context):
    """Runs before every Critic tool call: at most MAX_CRITIC_CHECKS checks per review.

    Enforced in code, not only in the prompt, so the Critic keeps LOOKING at the
    image instead of measuring everything. exit_loop is never limited.
    """
    if tool.name == "exit_loop":
        return None
    review = tool_context.state.get("round", 0)
    if tool_context.state.get("checks_review") != review:   # a new review: reset the counter
        tool_context.state["checks_review"] = review
        tool_context.state["checks_used"] = 0
    used = tool_context.state["checks_used"]
    if used >= MAX_CRITIC_CHECKS:
        return {"result": f"Error: check limit reached ({MAX_CRITIC_CHECKS} per review). "
                          "No more checks: write your feedback from the image and the results you have."}
    tool_context.state["checks_used"] = used + 1
    return None                                         # None = run the tool normally


# ---------- Agent 1: the Painter ----------
painter = LlmAgent(
    name="painter",
    model=model,
    instruction=PAINTER_INSTRUCTION,
    tools=PAINTER_TOOLS,
    before_model_callback=attach_canvas,
    after_agent_callback=save_round,
)

# ---------- Agent 2: the Critic ----------
critic = LlmAgent(
    name="critic",
    model=model,
    instruction=CRITIC_INSTRUCTION,
    tools=[*CRITIC_TOOLS, exit_loop],                  # read-only checks + stop; no drawing
    output_key="feedback",
    before_model_callback=critic_view,
    before_tool_callback=limit_checks,
    include_contents="none",
)

# ---------- The loop: Painter -> Critic, repeated ----------
painting_loop = LoopAgent(
    name="painting_loop",
    sub_agents=[painter, critic],
    max_iterations=MAX_ROUNDS,
)