import logging

import anthropic

client = anthropic.Anthropic()
log = logging.getLogger(__name__)
MODEL = "claude-sonnet-4-6"


def answer(message: str) -> str:
    log.info("user message: %s", message)
    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=open("src/prompts/system_prompt.txt").read(),
        messages=[{"role": "user", "content": message}],
    )
    return "".join(b.text for b in response.content if b.type == "text")
