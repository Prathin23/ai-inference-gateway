"""Compare identical tasks, then remove one provider and verify a real retry."""

import argparse, json, time, subprocess
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pathlib import Path

BASE = "http://localhost:8101"
TASKS = [
    ("What is the capital of France?", "Paris"),
    ("What is the capital of Japan?", "Tokyo"),
    ("What is the chemical formula for water?", "H2O"),
    ("What is the capital of Italy?", "Rome"),
]


def chat(prompt, token="demo-local", **kwargs):
    ask = dict(
        model="auto", max_tokens=32, messages=[{"role": "user", "content": prompt}]
    )
    ask.update(kwargs)
    req = Request(
        BASE + "/v1/chat/completions",
        json.dumps(ask).encode(),
        {"Content-Type": "application/json", "Authorization": "Bearer " + token},
    )
    with urlopen(req, timeout=130) as res:
        if ask.get("stream"):
            lines = [
                line.decode().strip()[6:] for line in res if line.startswith(b"data: ")
            ]
            assert lines[-1] == "[DONE]"
            answer = "".join(
                json.loads(line)["choices"][0]["delta"].get("content", "")
                for line in lines[:-1]
            )
        else:
            answer = json.load(res)["choices"][0]["message"]["content"]
        return answer, res.headers


def denied(code, *args, **kwargs):
    try:
        chat(*args, **kwargs)
    except HTTPError as err:
        assert err.code == code, (err, err.read())
        return
    raise AssertionError(code)


def test_gateway():
    denied(401, "Unauthorized", "bad-key")
    denied(402, "test", "limited-local", max_tokens=120)
    denied(429, "test", "rate-local", max_tokens=120)
    a, first = chat(TASKS[0][0], model="swift", cache=True)
    b, second = chat("Which city is the capital of France?", model="swift", cache=True)
    assert a == b == "Paris" and second["X-Cache"] == "HIT"
    assert chat(TASKS[1][0], model="swift", cache=True)[0] == "Tokyo"
    assert chat(TASKS[1][0], strategy="cost", stream=True)[0] == "Tokyo"
    print(
        "Authentication, budget, token window, MiniLM paraphrase cache and SSE passed"
    )


def compare(live):
    config = ["docker", "compose"] + (
        ["-f", "compose.yaml", "-f", "live.yaml"] if live else []
    )
    rows = []
    for model in ("swift", "atlas"):
        for task, expected in TASKS:
            prompt = task + " Reply with only the answer."
            start = time.perf_counter()
            answer, h = chat(prompt, model=model, fallback=False, expected=expected)
            assert answer and h["X-Provider"] == model
            rows.append(
                dict(
                    model=model,
                    prompt=prompt,
                    answer=answer,
                    correct=answer.strip().rstrip(".!").casefold()
                    == expected.casefold(),
                    ms=round(1000 * (time.perf_counter() - start), 1),
                )
            )
    assert (
        chat("What is the chemical formula for water?", strategy="cost")[1][
            "X-Provider"
        ]
        == "swift"
    )
    if not live:
        assert chat(TASKS[2][0], strategy="quality")[1]["X-Provider"] == "atlas"
    subprocess.run(config + ["stop", "swift"], check=True)
    try:
        answer, h = chat(TASKS[0][0], model="swift", stream=True)
        assert (
            answer and h["X-Provider"] == "atlas" and h["X-Attempts"] == "swift,atlas"
        ), dict(h)
    finally:
        subprocess.run(config + ["start", "swift"], check=True)
    req = Request(
        BASE + "/api/analytics", headers={"Authorization": "Bearer demo-local"}
    )
    stats = json.load(urlopen(req, timeout=5))
    assert stats["spent"] > 0 and len(stats["providers"]) == 2
    trace = h["X-Trace-Id"]
    for _ in range(20):
        try:
            trace_data = json.load(
                urlopen("http://localhost:16686/api/traces/" + trace, timeout=4)
            )
            if trace_data.get("data"):
                break
        except HTTPError:
            pass
        time.sleep(1)
    else:
        raise AssertionError("Trace not exported")
    result = dict(
        mode="ollama" if live else "simulation",
        models=stats["models"],
        results=rows,
        fallback=h["X-Attempts"],
        trace=trace,
        analytics=stats["providers"],
    )
    print(json.dumps(result))
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/report.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        test_gateway()
    compare(args.live)
