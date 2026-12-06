# Painter & Critic: Two AI Agents That Draw and Critique Each Other

A multi-agent system built with **Google's Agent Development Kit (ADK)** in which two AI agents work together, round by round, to produce a drawing:

- 🎨 **Painter** draws on a 200×200 canvas by calling drawing tools.
- 🧐 **Critic** **looks at the actual image** (multimodal vision), scores it, and gives precise, coordinate-level feedback, or decides the drawing is finished and stops the loop.

Both agents run on **Gemma 4 31B**, a multimodal model with tool calling, through an OpenAI-compatible endpoint connected via **LiteLLM**.

| Round 1: score 8 | Round 2: score 10, done |
|:---:|:---:|
| <img src="runs/run2_success/rounds/round_001.png" width="220"> | <img src="runs/run2_success/rounds/round_002.png" width="220"> |
| The Critic sees the walls are **maroon**, not brown | The Painter repaints them **sienna** and redraws the door and window on top |

<sub>Example from run 2 (`runs/run2_success/`). The final submitted run is in `rounds/`; see [Results](#results).</sub>

> Built as a project for the **AI Engineering** course at the **University of Oulu**.

---

## Table of contents
1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [Design decisions](#design-decisions)
4. [How to run](#how-to-run)
5. [Results](#results)
6. [Observations: what went well, what went wrong](#observations)
7. [How the design evolved (run history)](#how-the-design-evolved)
8. [Limitations and future work](#limitations-and-future-work)
9. [What I learned](#what-i-learned)
10. [Project structure](#project-structure)

---

## What it does

Each **round** has exactly two steps:

1. **Painter** draws, or fixes, the picture using shape tools. After its turn, the canvas is saved automatically as `rounds/round_XXX.png`.
2. **Critic** receives the rendered image, compares it with the subject, and writes structured feedback: observations, a checklist, a score from 1 to 10, and up to 3 concrete fixes.

The Critic's feedback is injected into the Painter's instruction for the next round. The loop ends when the Critic calls ADK's built-in `exit_loop` tool, or after **30 rounds**.

### Subject prompt (final version)
> - **Sky:** light blue, the whole background.
> - **Grass:** green, covers the bottom of the picture.
> - **House:** brown walls, red triangular roof, standing on the grass. For brown use 'sienna' or '#8B5A2B'; the color name 'brown' renders reddish maroon and is wrong.
> - **Door:** dark brown ('saddlebrown' or '#5D4037'), in the middle of the wall.
> - **Window:** one square, at least 16×16 pixels, white with a thin dark cross dividing it into four equal panes. It sits between the left wall edge and the door, fully inside the wall, with at least 4 pixels of wall between it and the door, the roof and the wall edge.
> - **Sun:** yellow circle in the top right corner of the sky.

The subject is written as a **checklist** on purpose: the Critic judges against it item by item. Earlier runs used a longer subject that also included a tree (see [run history](#how-the-design-evolved)).

---

## Architecture

```mermaid
flowchart LR
    U([Start painting]) --> L
    subgraph L["LoopAgent (max_iterations = 30)"]
        direction LR
        P["🎨 Painter (LlmAgent)<br/>tools: 5 drawing tools"] -->|after_agent_callback<br/>save round_XXX.png| C["🧐 Critic (LlmAgent)<br/>tool: exit_loop"]
        C -->|"output_key='feedback'<br/>→ {feedback?} in Painter prompt"| P
    end
    CV[("Canvas<br/>200×200 PNG")] -. "before_model_callback:<br/>image + measuring grid" .-> P
    CV -. "critic_view:<br/>image ONLY" .-> C
    C -->|exit_loop → escalate| E([Done])
```

| Component | ADK feature | Role |
|---|---|---|
| `painter` | `LlmAgent` with 5 tools | draws and fixes the picture |
| `critic` | `LlmAgent` with `exit_loop` only | judges the image, gives feedback, decides when to stop |
| `painting_loop` | `LoopAgent(sub_agents=[painter, critic], max_iterations=30)` | orchestrates the rounds (no manual Python loop) |
| `attach_canvas` | `before_model_callback` | attaches the current canvas (with a grid) to **every** model call |
| `critic_view` | `before_model_callback` | gives the Critic **only** the image: no history, no Painter summary |
| `save_round` | `after_agent_callback` | saves `round_XXX.png` after every Painter turn and counts rounds in `state["round"]` |
| feedback channel | `output_key="feedback"` → `{feedback?}` | the Critic's text is stored in session state and placed into the Painter's instruction |

---

## Design decisions

### 1. Pattern: Generator–Critic (Evaluator–Optimizer) loop
One agent **generates**, a second **evaluates**, and they iterate. Models rarely spot their own mistakes. In this project the Painter consistently described its own picture as correct ("a brown house…") even when it wasn't. A second agent with a **different role, different inputs and different tools** catches what the generator misses.

`LoopAgent` was chosen over a custom `Workflow` because the process is a simple fixed cycle (Painter → Critic), and `LoopAgent` provides exactly the two controls needed: `max_iterations` for the 30-round cap, and early exit through `exit_loop` (escalation). The rounds are orchestrated entirely by ADK. `main.py` only consumes the event stream for logging.

### 2. Distinct roles, enforced in code, not only in prompts
| | Painter | Critic |
|---|---|---|
| Tools | `fill_background`, `draw_rectangle`, `draw_circle`, `draw_triangle`, `draw_line` | `exit_loop` only |
| Sees | its own history (tool calls, errors) **plus** the current image | **only** the current image |
| Why | it needs tool results to self-correct, and its own exact coordinates to cover or move shapes | it must judge what is **visible**, not what the Painter **claims** |

The Critic cannot draw, so it cannot "fix" things itself. The Painter cannot stop the loop.

### 3. Tools: what and why
| Tool | Used for | Why it exists |
|---|---|---|
| `fill_background(color)` | sky | one call paints the whole canvas |
| `draw_rectangle(x1, y1, x2, y2, color)` | grass, walls, door, window; also **erasing** (painting the background color over a shape) | the workhorse. Corners may be given in any order |
| `draw_circle(x, y, radius, color)` | sun | round shapes |
| `draw_triangle(…3 points…, color)` | roof | the only non-rectangular polygon needed |
| `draw_line(x1, y1, x2, y2, color, width)` | window cross | thin details |

- **Shape tools, not single pixels:** one call changes hundreds of pixels, so progress is visible every round.
- **Every tool validates its input** and returns a short text result. Invalid input returns a clear `Error: …` instead of crashing, so the model can read it and **retry**. Shapes that leave the canvas return a `Warning: … clipped`, so intentional and accidental clipping can be told apart.
- **Deliberately not given to the Painter:** `draw_text` (it could "label" a shape instead of drawing it), `get_pixel_color` (a test helper), and `save_canvas`. **Saving is done by code** (`after_agent_callback`), so no round image can be forgotten, misnamed or written to an odd path.

### 4. Multimodal input: both agents see the real image
`attach_canvas` runs before **every** model call. It renders the canvas to PNG in memory and appends it as an image `Part` (`types.Part.from_bytes(..., mime_type="image/png")`). ADK's LiteLLM integration converts this to the OpenAI vision format (`image_url` with a base64 data URL). Because it runs before every call, the Painter sees its progress **after each batch of tool calls**, not just once per round. The image is added to the **request only**, never stored in the session history, so 30 rounds don't accumulate 30 images.

The image sent to the models is **enlarged 3× with a labelled 20-px grid** (a "ruler"), which measurably improved the Critic's position estimates (see [Observations](#observations)). The saved `round_XXX.png` files are the **clean** 200×200 canvas.

### 5. When does the Critic stop?
The Critic calls `exit_loop` **only** when every checklist item passes and the score is **≥ 8 (whole numbers)**:
- The **checklist** prevents stopping too early, since one ❌ blocks DONE.
- A threshold of **8, not 10**, prevents endless nitpicking.
- The **30-round cap** is enforced separately by `LoopAgent(max_iterations=30)`, not by the model.

The Critic also writes a `VERDICT: DONE/CONTINUE` line. That's for the log only: **text doesn't stop anything; the tool call does.**

### 6. Prompts live in Markdown files
`prompts/painter.md` and `prompts/critic.md` hold the instructions, and `prompts.py` loads them. Prompts are treated as **content**, separate from code. They're edited far more often than the code, and they read well on GitHub. ADK fills only two placeholders: `{feedback?}` (Painter) and `{round?}` (Critic). The `?` makes them optional, so round 1 (no feedback yet) doesn't crash.

---

## How to run

### Requirements
- **Python 3.11+**. Tested with **3.12**. (On Python 3.14 one dependency, `watchdog`, had no prebuilt macOS wheel and failed to compile, so use 3.12 or 3.13.)
- Access to the **Lehmus AI** endpoint (University of Oulu network or VPN) and an API key.
- Pinned versions: `google-adk==2.14.1`, `litellm==1.109.1` (see `requirements.txt`).

### Setup
```bash
git clone https://github.com/prasangafi7/painter-critic-adk.git
cd painter-critic-adk
python3.12 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -c "import google.adk; print(google.adk.__version__)"   # → 2.14.1
cp .env.example .env                 # then put your own API key in .env
```
`.env` is listed in `.gitignore`, so the key never reaches git.

### Run the Painter–Critic loop
```bash
python main.py
```
- Prints the full Painter ↔ Critic conversation (tool calls, tool results, feedback, verdicts) and writes it to **`conversation_log.txt`**.
- Saves one image per round: **`rounds/round_001.png`, `round_002.png`, …**
- Delete the old `rounds/` folder before a new run (`rm -rf rounds`). A new run overwrites images only up to its own last round.

### Sanity checks (optional)
| Command | What it checks | Needs VPN |
|---|---|---|
| `python painter_tools.py` | drawing tools and error handling; writes `test_canvas.png` | no |
| `python prompts.py` | both prompt files load | no |
| `python hello_agent.py` | model connection through ADK and LiteLLM | yes |
| `python vision_check.py` | the model **sees** the image (see below) | yes |
| `python vision_check.py --no-image` | control experiment without the image | yes |

---

## Results

### Final run (`rounds/`, `conversation_log.txt`)
| Round 1: score 7 | Round 2: score 8 | Round 3: score 10, DONE |
|:---:|:---:|:---:|
| <img src="rounds/round_001.png" width="200"> | <img src="rounds/round_002.png" width="200"> | <img src="rounds/round_003.png" width="200"> |

The final configuration (grid, image-only Critic, simplified subject) drew a correct picture **in round 1**. The Critic's three rounds of feedback here were mostly **false alarms**: it called the `#8B5A2B` walls "maroon", and reported a 4-px window–door gap as 0 px. That's an honest result, and it's discussed under [what went wrong](#what-went-wrong). Runs 2 and 3 show the clearest **visible** improvement driven by feedback.

### Vision proof experiment (`vision_check.py`)
A purple circle is drawn in the bottom-left corner. The model is asked *"What shape and color is on the canvas, and in which corner?"*. The question contains no hint.

| Condition | Model's answer |
|---|---|
| Image attached | "There is a **purple circle** in the **bottom-left** corner of the canvas." ✅ |
| No image (control) | "There is a small, **red** circle located in the **top-left** corner…" ❌ |

With the image, the answer is exactly right. Without it, the model **hallucinates** a confident but wrong answer instead of saying it can't see. This confirms the agents' judgements come from the image, and it shows why a "blind" Critic would be dangerous.

---

<a id="observations"></a>
## Observations: what went well, what went wrong

### What went well
- **Feedback drives real changes.** In runs 2 and 3, the Critic spotted the maroon walls, gave exact repair steps (`draw_rectangle … sienna`, then redraw the door and window on top), and the Painter applied them in the next round: **8 → 10**.
- **The agents self-correct from tool errors.** The Painter often called `draw_circle` with `x1`/`y1` instead of `x`/`y` (e.g. `runs/run2_success`). ADK returned *"mandatory input parameters are not present: x, y"*, and the Painter retried correctly in the next step. In a development test it also used an invalid color (`darkbrown`), read the tool's own error message, and retried with `#5D4037`.
- **The Critic reasons about layering.** It warned unprompted: *"this will cover the window and door, so they must be redrawn."*
- **The Painter resisted bad feedback.** When the Critic gave wrong coordinates for a shape, the Painter used its own exact coordinates from earlier tool calls to cover and move it.
- **The grid improved measurement.** Comparing the Critic's readings with the Painter's real tool calls: before the grid, errors reached **~50 px** (run 3: tree reported at x=88 when it was drawn at x=35). With the grid (final run) they were **mostly 0–10 px** (door x 88–108 vs. drawn 90–110; sun centre x 150 vs. 160).

<a id="what-went-wrong"></a>
### What went wrong (and what I changed)
| Problem | Evidence | Cause | Fix |
|---|---|---|---|
| **Critic accepted a flawed picture in round 1** (10/10) | run 1 | **Anchoring**: the Critic also received the Painter's summary ("a brown house") and echoed it | `critic_view`: the Critic receives **only the image** |
| **`'brown'` renders as maroon** | every early run | `brown` is `#A52A2A` in Pillow/CSS. The model's idea of a color ≠ the pixels | an "OBSERVATIONS before judging" step, plus naming `sienna` / `#8B5A2B` |
| **Spec gaps** | tree overlapping house; window touching door; window cross lost | the Critic only enforces what the subject **says** | precise, checkable subject: "at least 4 px of wall", "at least 16×16", "four panes" |
| **Hallucinated positions** | run 3: a tree overlap that didn't exist (tree reported at x=88, drawn at x=35) | vision models estimate coordinates poorly on a small image | 3× enlarged image with a labelled grid |
| **Fixes causing new problems** | run 4: moving the tree canopy made the trunk disappear (round 4); covering it left a sky-colored "bite" in the grass (round 5) | each fix is local, and the Critic didn't re-check neighbours well | the "redraw what you cover" rule; still a weakness |
| **Tree oscillation** | `runs/run4_…`: the Critic asked to move the tree by 2–5 px in almost every round (scores 9, 8, 9, 9, 9), so it never settled | "erasing" by painting the background color fails when a shape sits on **two** backgrounds | removed the tree from the subject to focus on the loop |
| **Over-correction** | final run: real brown called "maroon"; a 4 px gap called 0 px; a 2 px gap accepted as ~5 px | the "be strict about color" rule pushed the Critic from too lenient to too strict, and measurement is still imprecise | open problem (see future work) |
| **Parallel tool calls change the layer order** | development test: a failed `draw_circle` (tree) was retried **after** the window, so the tree covered the window | the model sends ~10 calls in one batch, and retries land on top | noted; the image after each batch lets the model notice |

---

<a id="how-the-design-evolved"></a>
## How the design evolved (run history)
Every run is kept in `runs/` (log plus images) as evidence of the iterative development.

| Run | Rounds | Scores | What changed before this run | Key lesson |
|---|---|---|---|---|
| `run1_critic_too_lenient` | 1 | 10 | first full loop | the Critic echoed the Painter's claims (no images saved) |
| `run2_success` | 2 | 8 → 10 | image-only Critic, OBSERVATIONS step, precise subject | feedback → visible fix (maroon → sienna) |
| `run3_window_cross` | 3 | 8 → 8 → 10 | window cross required | a hallucinated tree overlap; spec gaps |
| `run4_tree_oscillation_interrupted` | 6 (stopped during round 6; round 6 image not kept) | 9, 8, 9, 9, 9 | stricter spacing rules | over-precise rules + an imprecise Critic = oscillation |
| **final (`rounds/`)** | 3 | 7 → 8 → 10 | measuring grid, no tree | better measurement, but over-strict judging |

---

## Limitations and future work
- **Precise measurement is the bottleneck.** A future version could give the Critic a **measurement tool** (e.g. "gap between two colored regions"), keeping the judgement visual but grounding the numbers.
- **Calibrated strictness.** The Critic swings between too lenient and too strict. Ideas: run several Critic samples and take the majority verdict, or require two consecutive DONEs.
- **A real eraser / layers.** A `redraw` model (keeping a list of shapes and re-rendering) would avoid the "paint the background color over it" problem.
- **Richer subjects** once the loop is stable: trees, clouds, perspective.
- Migrate from `LoopAgent` (deprecated in ADK 2.x) to ADK's `Workflow`.

---

## What I learned
I approached this project as a learning exercise: before writing each part, I worked through questions about *why* it should work that way, and I tested my answers by running small experiments. The main things I took away:

- **How a two-agent system really works.** Two agents can share the same model and still behave completely differently. What separates them is their instructions, their tools and what they are allowed to see. I learned to enforce roles in code, not only in prompts: the Critic has no drawing tools, and the Painter cannot stop the loop.
- **Tools, callbacks and state are different jobs.** Tools are actions the model *chooses* to take; callbacks are code the framework *always* runs (saving each round, attaching the image); session state is the shared notebook that carries the Critic's feedback to the Painter. Knowing which job belongs where made the system reliable.
- **Prompt sharpening is iterative and driven by evidence.** My first Critic prompt looked fine, but it gave 10/10 to a picture with maroon walls. Each run exposed a gap: the Critic echoing the Painter's summary, `'brown'` rendering as maroon, a window touching the door. I learned to diagnose the *cause* first and then change one thing at a time: the inputs, a "describe before you judge" step, or a more precise subject.
- **An agent only checks what the specification says.** Several "bugs" were really missing rules, so I learned to write requirements that can be checked ("at least 4 pixels of wall") instead of vague ones ("nicely placed").
- **Evaluate the evaluator.** The control experiment showed that without the image, the model confidently invents an answer instead of saying it cannot see. Comparing the Critic's coordinates with the Painter's real tool calls taught me to measure an AI judge rather than trust it, and fixing one weakness (too lenient) can create the opposite one (too strict).
- **Engineering habits.** Reading errors from the bottom up, testing layer by layer (tools → prompts → agent → full loop), checking what is actually on disk when the code "looks right", and keeping secrets out of git with `.env`, `.gitignore` and a check before every push.

Next time I would set up the measurement (the grid and the comparison with the real coordinates) from the start, because most of my debugging came down to the Critic misreading positions.

---

## Project structure
```
painter-critic-adk/
├── main.py                 # entry point: runs the loop, prints and saves the conversation log
├── agents.py               # model, callbacks (eyes, grid, saving), Painter, Critic, LoopAgent
├── painter_tools.py        # 200×200 canvas + drawing tools (self-test: python painter_tools.py)
├── prompts.py              # loads prompts/*.md
├── prompts/
│   ├── painter.md          # Painter instruction ({feedback?} placeholder)
│   └── critic.md           # Critic instruction ({round?} placeholder)
├── vision_check.py         # vision proof + control experiment
├── hello_agent.py          # minimal connection test
├── rounds/                 # final run: round_001.png …
├── conversation_log.txt    # final run: full Painter ↔ Critic log
├── runs/                   # earlier runs (logs + images), see run history
├── requirements.txt        # pinned: google-adk==2.14.1, litellm==1.109.1
└── .env.example            # copy to .env and add your API key
```

## Tech stack
Python 3.12 · Google ADK 2.14.1 (`LlmAgent`, `LoopAgent`, callbacks, session state, `exit_loop`) · LiteLLM 1.109.1 · Gemma 4 31B (multimodal, tool calling) via an OpenAI-compatible API · Pillow

<!-- Optional, if your course requires it:
## Acknowledgements
Developed with an AI assistant as a learning aid. All design decisions, experiments and evaluations were carried out and verified by me. -->