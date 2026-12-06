from pathlib import Path

# Prompts live next to this file, so they are found no matter which
# directory the program is started from.
PROMPTS_DIR = Path(__file__).parent / "prompts"


def load_prompt(name: str) -> str:
    """Read prompts/<name>.md and return its text.

    The text is returned as-is. ADK placeholders such as {feedback?} are
    left in place; ADK fills them from session state at request time.
    """
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


PAINTER_INSTRUCTION = load_prompt("painter")


if __name__ == "__main__":
    text = PAINTER_INSTRUCTION
    print(text)
    print("---")
    print("characters:", len(text))
    print("has {feedback?} placeholder:", "{feedback?}" in text)
    print("sections:", [line[2:] for line in text.splitlines() if line.startswith("# ")])

CRITIC_INSTRUCTION = load_prompt("critic")