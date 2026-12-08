# Painter & Critic: Two AI Agents That Draw and Critique Each Other

A multi-agent system built with **Google's Agent Development Kit (ADK)** in which two AI agents work together, round by round, to produce a drawing:

- 🎨 **Painter** draws on a 200×200 canvas by calling drawing tools.
- 🧐 **Critic** **looks at the actual image** (multimodal vision), **verifies** doubtful colors and gaps with read-only pixel tools, scores the picture, and gives precise, coordinate-level feedback, or decides the drawing is finished and stops the loop.

Both agents run on **Gemma 4 31B**, a multimodal model with tool calling, through an OpenAI-compatible endpoint connected via **LiteLLM**. The endpoint and model are set in `.env`, so the same code runs on the university's Lehmus AI server or on the course's replacement endpoint on Amazon Bedrock.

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
2. **Critic** receives the rendered image, compares it with the subject, checks doubtful details with its read-only tools, and writes structured feedback: observations, a checklist, a score from 1 to 10, and up to 3 concrete fixes.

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
        P["🎨 Painter (LlmAgent)<br/>tools: 5 drawing tools"] -->|after_agent_callback<br/>save round_XXX.png| C["🧐 Critic (LlmAgent)<br/>tools: 3 read-only checks + exit_loop"]
        C -->|"output_key='feedback'<br/>→ {feedback?} in Painter prompt"| P
    end
    CV[("Canvas<br/>200×200 PNG")] -. "before_model_callback:<br/>image + measuring grid" .-> P
    CV -. "critic_view:<br/>image + its own checks ONLY" .-> C
    C -->|exit_loop → escalate| E([Done])
```

| Component | ADK feature | Role |
|---|---|---|
| `painter` | `LlmAgent` with 5 tools | draws and fixes the picture |
| `critic` | `LlmAgent` with 3 read-only checking tools + `exit_loop` | judges the image, verifies doubtful details, gives feedback, decides when to stop |
| `painting_loop` | `LoopAgent(sub_agents=[painter, critic], max_iterations=30)` | orchestrates the rounds (no manual Python loop) |
| `attach_canvas` | `before_model_callback` | attaches the current canvas (with a grid) to **every** model call |
| `critic_view` | `before_model_callback` | gives the Critic **only** the image plus its **own** checks in this review: no history, no Painter summary |
| `limit_checks` | `before_tool_callback` | allows at most **6 checks per review**, so the Critic keeps judging by eye |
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
| Tools | `fill_background`, `draw_rectangle`, `draw_circle`, `draw_triangle`, `draw_line` | `get_pixel_color`, `scan_row`, `scan_column` (read-only), `exit_loop` |
| Sees | its own history (tool calls, errors) **plus** the current image | **only** the current image and the results of its own checks |
| Why | it needs tool results to self-correct, and its own exact coordinates to cover or move shapes | it must judge what is **visible**, not what the Painter **claims** |

The Critic cannot draw: its tools only **read** the canvas, so it cannot "fix" things itself. The Painter cannot stop the loop.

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
- **Deliberately not given to the Painter:** `draw_text` (it could "label" a shape instead of drawing it), the checking tools (it sees the image and knows its own coordinates), and `save_canvas`. **Saving is done by code** (`after_agent_callback`), so no round image can be forgotten, misnamed or written to an odd path.

**The Critic's checking tools** (read-only; they never change the canvas):

| Tool | Example result | Why it exists |
|---|---|---|
| `get_pixel_color(x, y)` | `Pixel at (100,110) is saddlebrown #8B4513.` | a vision model names colors loosely (it called a `saddlebrown` door "maroon"). The tool gives the exact hex **and** the nearest color name |
| `scan_row(y, x1, x2)` | `… x 76-85 (10 px) white #FFFFFF \| x 86-89 (4 px) #8B5A2B (closest name: sienna) \| x 90-110 (21 px) saddlebrown #8B4513 …` | measures horizontal gaps **exactly** (here: 4 px of wall between window and door) |
| `scan_column(x, y1, y2)` | `y 80-80 (1 px) red #FF0000 \| y 81-89 (9 px) #8B5A2B (closest name: sienna) \| y 90-99 (10 px) white #FFFFFF …` | the same for vertical gaps (roof to window) |

The Critic works in the order **LOOK → CHECK → JUDGE**: it judges from the image first, uses the tools only for doubtful items, and may not mark a color or gap ❌ without a check. Two design points keep it a *visual* judge rather than a pixel counter:
- **At most 6 checks per review, enforced in code** (`limit_checks`). A 7th call returns an error asking it to judge from the image.
- The tools answer **questions the Critic asks**. They don't describe the picture for it, so it still has to see what to check and where.

A detail found while testing: the standard color list has no plain "dark brown", so the allowed door color `#5D4037` was named "darkolivegreen". The Critic would have rejected a correct door, so I added the name "dark brown".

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
- An API key for an OpenAI-compatible endpoint serving Gemma 4 31B: the University of Oulu **Lehmus AI** server (university network or VPN), or the course's **replacement endpoint on Amazon Bedrock**.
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

### Choosing the endpoint (configuration, not code)
The endpoint, key and model ID are read from `.env`, so switching servers needs **no code change**:

| | Lehmus AI (original) | Amazon Bedrock (course replacement) |
|---|---|---|
| `LEHMUS_API_BASE` | `https://api.lehmus-ai.oulu.fi/v1` | `https://bedrock-mantle.eu-central-1.api.aws/openai/v1` |
| `LEHMUS_API_KEY` | your Lehmus key | your Bedrock key |
| `LEHMUS_MODEL` | *(leave out: this is the default)* | `google.gemma-4-31b` |

I added this when the Lehmus model stopped answering during the project (the `/models` list still returned HTTP 200, but chat requests timed out). The course provided the Bedrock endpoint, and switching only meant editing `.env`.

### Run the Painter–Critic loop
```bash
python main.py
```
- Prints the full Painter ↔ Critic conversation (tool calls, tool results, feedback, verdicts) and writes it to **`conversation_log.txt`**.
- Saves one image per round: **`rounds/round_001.png`, `round_002.png`, …**
- Delete the old `rounds/` folder before a new run (`rm -rf rounds`). A new run overwrites images only up to its own last round.

### Sanity checks (optional)
| Command | What it checks | Needs the API |
|---|---|---|
| `python painter_tools.py` | drawing tools and error handling; writes `test_canvas.png` | no |
| `python prompts.py` | both prompt files load | no |
| `python hello_agent.py` | model connection through ADK and LiteLLM | yes |
| `python vision_check.py` | the model **sees** the image (see below) | yes |
| `python vision_check.py --no-image` | control experiment without the image | yes |

---

## Results

### Final run (`rounds/`, `conversation_log.txt`): Critic with checking tools
| Round 1: score 8 | Round 2: score 8 | Round 3: score 10, DONE |
|:---:|:---:|:---:|
| <img src="rounds/round_001.png" width="200"> | <img src="rounds/round_002.png" width="200"> | <img src="rounds/round_003.png" width="200"> |

| Round | What the Critic said | True? | Checked with a tool? |
|---|---|---|---|
| 1 | door `saddlebrown`, wall `#8B5A2B` | ✅ | yes (`get_pixel_color`) |
| 1 | window–door gap 4 px | ✅ | yes (`scan_row`) |
| 1 | ❌ "window touches the left wall edge" | ❌ **wrong**: the gap was 5 px, and its own `scan_row` showed `x 60-64 (5 px) sienna` | no, an eye estimate |
| 2 | ❌ "window touches the door, 0 px" | ✅ **right**: the Critic's round-1 fix had moved the window onto the door edge | yes |
| 3 | all gaps ≥ 4 px (4, 9, 5 px) | ✅ | yes, all three |

- **Colors:** no false color claims at all. Every color the Critic judged was checked and correct (compare run 6 below: "maroon" door).
- **Gaps:** all **7 checked** gap values were exact. The only wrong ❌ came from an **unchecked** eye estimate in round 1, which broke the prompt's own rule ("never ❌ without a check").
- **The cost of that one mistake:** following the wrong fix, the Painter moved the window onto the door (round 2). The Critic caught it **with a check** and moved it back, so round 3 is the same picture as round 1. The same picture got ❌ / 8 from an eye estimate and ✅ / 10 from checks.

### Before the checking tools (run 6, same endpoint)
| Round 1: score 7 | Round 2: score 8 | Round 3: score 9 | Round 4: score 10, DONE |
|:---:|:---:|:---:|:---:|
| <img src="runs/run6_bedrock_no_checks/rounds/round_001.png" width="170"> | <img src="runs/run6_bedrock_no_checks/rounds/round_002.png" width="170"> | <img src="runs/run6_bedrock_no_checks/rounds/round_003.png" width="170"> | <img src="runs/run6_bedrock_no_checks/rounds/round_004.png" width="170"> |

The Painter drew a correct picture **in round 1**: its tool calls put the window at x 60–80 and the door at x 90–110, a **10-px** gap. The Critic still reported the gap as **0 px**, then 0 px, then 3 px, and in round 1 it also called the `saddlebrown` door "maroon".

- In rounds 2 and 3 the Painter **made no tool calls**. It checked its own coordinates and replied that the feedback "referred to a different version of the painting". Images 1–3 are identical.
- On those **identical** images the Critic's score still rose **7 → 8 → 9**.
- In round 4 the Painter moved the window 5 px left to satisfy the Critic, and the Critic gave 10 and called `exit_loop`.

So the loop worked mechanically, but most of the feedback was **wrong**. This run showed that the Critic's measurements, not the Painter, were the weak point, and it led directly to the checking tools.

| | Run 6: eyes only | Final run: eyes + checks |
|---|---|---|
| False color claims | 1 (`saddlebrown` door called "maroon") | **0** |
| Window–door gap | wrong in all 4 reviews (said 0, 0, 3, 5 px; real 10, 10, 10, 14 px) | exact in every checked review |
| Rounds to DONE | 4 | 3 |

Runs 2 and 3 show the clearest **visible** improvement driven by correct feedback (a real maroon → sienna fix).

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
- **The Painter resisted bad feedback.** When the Critic gave wrong coordinates for a shape, the Painter used its own exact coordinates from earlier tool calls to cover and move it. In run 6 it went further: for two rounds it changed nothing and explained, correctly, that the window–door gap was already 10 px.
- **Checking tools removed the guesswork.** With `get_pixel_color` and `scan_row`/`scan_column`, every checked color and gap in the final run was exact, and the "maroon" false alarms disappeared. The Critic used 5 checks per review, below the limit of 6, and still judged layout and composition by eye.
- **The grid improved measurement.** Comparing the Critic's readings with the Painter's real tool calls: before the grid, errors reached **~50 px** (run 3: tree reported at x=88 when it was drawn at x=35). With the grid (run 5) they were **mostly 0–10 px** (door x 88–108 vs. drawn 90–110; sun centre x 150 vs. 160). In run 6 they were similar: window x 62–82 vs. drawn 60–80, door x 85 vs. 90, sun centre x 155 vs. 170. The grid made estimates closer, but only the checking tools made them **exact**.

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
| **Over-correction** | run 5: real brown called "maroon"; a 4 px gap called 0 px; a 2 px gap accepted as ~5 px. Run 6: a 10 px gap called 0 px twice; a `saddlebrown` door called "maroon" | the "be strict about color" rule pushed the Critic from too lenient to too strict, and errors of 5–15 px matter when the rule is "at least 4 px" | **read-only checking tools** (final run): no false color claims, every checked gap exact |
| **Inconsistent scores** | run 6: the **same** image scored 7, then 8, then 9 | unknown. A hypothesis is that the Critic is lenient later in the loop (it sees the round number), or plain sampling randomness | open problem: test with repeated Critic calls on one image |
| **Ignoring its own evidence** | final run, round 1: ❌ "window touches the wall edge", although its own `scan_row` result began `x 60-64 (5 px) sienna` | the claim came from an eye estimate, and the model didn't connect the scan result to it. A prompt rule ("never ❌ without a check") is only a request | open problem: e.g. code that rejects a ❌ without a matching check |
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
| `run5_lehmus_grid` | 3 | 7 → 8 → 10 | measuring grid, no tree | better measurement, but over-strict judging |
| `run6_bedrock_no_checks` | 4 | 7 → 8 → 9 → 10 | agents unchanged; endpoint switched to Bedrock via `.env` | correct picture in round 1; the Painter rejected wrong feedback; scores drifted on identical images |
| **final (`rounds/`)** | 3 | 8 → 8 → 10 | Critic gets `get_pixel_color`, `scan_row`, `scan_column` (max 6 checks); LOOK → CHECK → JUDGE prompt | no false color claims, every checked gap exact; one unchecked guess still caused a detour |

---

## Limitations and future work
- **Make the evidence rule binding.** The checking tools made measurements exact, but the Critic can still skip them and guess. Code could reject a ❌ for a color or gap that wasn't checked in the same review, and ask for a check instead.
- **Calibrated strictness.** The Critic swings between too lenient and too strict, and gave different scores to identical images. Ideas: run several Critic samples and take the majority verdict, require two consecutive DONEs, or let the Painter's evidence-backed disagreement reach the Critic.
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
- **Ground the judge with tools, then check that it uses them.** Giving the Critic read-only pixel tools turned guesses into facts: no more false "maroon" claims, and every checked gap was exact. It also showed the next limit: a model can hold the right evidence and still write the wrong conclusion. Tools, callbacks and prompts each help, but only measurements show *which* one is still failing.
- **Evaluate the evaluator.** The control experiment showed that without the image, the model confidently invents an answer instead of saying it cannot see. Comparing the Critic's coordinates with the Painter's real tool calls taught me to measure an AI judge rather than trust it, and fixing one weakness (too lenient) can create the opposite one (too strict).
- **Diagnose before blaming the code.** When the Lehmus model hung, `curl` showed that `/models` answered in 0.25 s but chat requests timed out, so the fault was on the server side. Moving the model ID into `.env` then made the switch to the replacement endpoint a configuration change, not a code change.
- **Engineering habits.** Reading errors from the bottom up, testing layer by layer (tools → prompts → agent → full loop), checking what is actually on disk when the code "looks right", and keeping secrets out of git with `.env`, `.gitignore` and a check before every push.

Next time I would set up the measurement (the grid and the comparison with the real coordinates) from the start, because most of my debugging came down to the Critic misreading positions.

---

## Project structure
```
painter-critic-adk/
├── main.py                 # entry point: runs the loop, prints and saves the conversation log
├── agents.py               # model, callbacks (eyes, grid, saving, check limit), Painter, Critic, LoopAgent
├── painter_tools.py        # 200×200 canvas, drawing tools + Critic's read-only checks (self-test: python painter_tools.py)
├── prompts.py              # loads prompts/*.md
├── prompts/
│   ├── painter.md          # Painter instruction ({feedback?} placeholder)
│   └── critic.md           # Critic instruction ({round?} placeholder)
├── vision_check.py         # vision proof + control experiment
├── hello_agent.py          # minimal connection test
├── rounds/                 # final run: round_001.png …
├── conversation_log.txt    # final run: full Painter ↔ Critic log
├── runs/                   # earlier runs run1–run6 (logs + images), see run history
├── requirements.txt        # pinned: google-adk==2.14.1, litellm==1.109.1
└── .env.example            # copy to .env: endpoint URL, API key, optional model ID
```

## Tech stack
Python 3.12 · Google ADK 2.14.1 (`LlmAgent`, `LoopAgent`, callbacks, session state, `exit_loop`) · LiteLLM 1.109.1 · Gemma 4 31B (multimodal, tool calling) via an OpenAI-compatible API · Pillow

<!-- Optional, if your course requires it:
## Acknowledgements
Developed with an AI assistant as a learning aid. All design decisions, experiments and evaluations were carried out and verified by me. -->
