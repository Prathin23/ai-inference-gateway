"""Two deliberately different, deterministic OpenAI-compatible test providers."""

import asyncio, json, os, re
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

app = FastAPI()
NAME = os.environ.get("NAME", "swift")


def answer(text):
    q = text.lower()
    if "france" in q and "capital" in q:
        return "Paris"
    if "japan" in q and "capital" in q:
        return "Tokyo"
    if "italy" in q and "capital" in q:
        return "Rome"
    if "saturn" in q and "planet" in q:
        return "Saturn"
    if "water" in q and "formula" in q:
        return "H2O" if NAME == "atlas" else "HO"
    if "python" in q and "length" in q:
        return "len"
    return f"{NAME} simulator received {len(text.split())} words. Use live mode for generation."


@app.post("/v1/chat/completions")
async def completion(body: dict):
    reply = answer(body["messages"][-1]["content"])

    async def tokens():
        await asyncio.sleep(0.025 if NAME == "swift" else 0.075)
        for token in re.findall(r"\S+\s*", reply):
            yield (
                "data: "
                + json.dumps({"choices": [{"delta": {"content": token}}]})
                + "\n\n"
            )
            await asyncio.sleep(0.008)
        yield "data: [DONE]\n\n"

    return StreamingResponse(tokens(), media_type="text/event-stream")
