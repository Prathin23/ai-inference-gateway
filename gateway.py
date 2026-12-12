import asyncio, json, time
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from encoder import embedding, count, guard
from models import Chat, RATES, PROVIDERS, USERS
import ledger as db

provider = TracerProvider(resource=Resource.create({"service.name": "relay"}))
provider.add_span_processor(
    BatchSpanProcessor(OTLPSpanExporter(endpoint="http://jaeger:4318/v1/traces"))
)
trace.set_tracer_provider(provider)
tracer = trace.get_tracer("relay")
client = httpx.AsyncClient(timeout=httpx.Timeout(100, connect=3), trust_env=False)


@asynccontextmanager
async def lifespan(app):
    await db.start()
    yield
    await client.aclose()
    await db.pool.close()
    await db.cache.aclose()
    provider.shutdown()


app = FastAPI(title="Relay inference gateway", lifespan=lifespan)


def account(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer ") or authorization[7:] not in USERS:
        raise HTTPException(401, "A valid demo token is required")
    return USERS[authorization[7:]]


@app.get("/health")
async def health():
    await db.cache.ping()
    await db.rows("select 1")
    return {"ok": True}


@app.get("/v1/models")
async def models(user=Depends(account)):
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "created": 0, "owned_by": "relay"}
            for name in ["auto", *RATES]
        ],
    }


@app.get("/api/analytics")
async def analytics(account=Depends(account)):
    user, limit = account
    totals = (
        await db.rows(
            """select coalesce(sum(micro),0) as spent,count(*) as requests,
      count(*) filter(where status='cached') as hits from requests
      where client=%s and created>=current_date""",
            user,
        )
    )[0]
    calls = await db.rows(
        """select * from requests where client=%s order by created desc limit 35""",
        user,
    )
    return dict(
        **totals,
        limit=limit,
        providers=await db.metrics(user),
        calls=calls,
        models={k: v["model"] for k, v in PROVIDERS.items()},
    )


async def rank(body):
    history = await db.rows("""select model, avg(ms) as latency, avg((not ok)::int) as errors,
        avg(correct::int) as quality from trials where created>now()-interval '10 minutes' group by model""")
    ranks = {x["model"]: x for x in history}
    lines = [body.strategy]
    for model, price in RATES.items():
        stats = ranks.get(model, {})
        latency = stats.get("latency", 50 if model == "swift" else 150)
        quality = stats.get("quality")
        if quality is None:
            quality = 0.7 if model == "swift" else 0.9
        lines.append(f"{model},{price},{latency},{stats.get('errors', 0)},{quality}")
    try:
        answer = await client.post(
            "http://router:9000/rank", content="\n".join(lines), timeout=2
        )
        order = answer.raise_for_status().text.split(",")
        if sorted(order) != sorted(RATES):
            raise ValueError()
    except (ValueError, httpx.HTTPError):
        order = list(RATES)
    if body.model != "auto":
        order.remove(body.model)
        order.insert(0, body.model)
    return order if body.fallback else order[:1]


async def stream_provider(name, body):
    spec = PROVIDERS[name]
    payload = body.model_dump(include={"messages", "max_tokens", "temperature"})
    payload.update(model=spec["model"], stream=True)
    headers = {"Authorization": "Bearer " + spec["key"]} if spec["key"] else {}
    async with client.stream(
        "POST", spec["url"] + "/chat/completions", json=payload, headers=headers
    ) as r:
        r.raise_for_status()
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                return
            obj = json.loads(raw)
            if "error" in obj:
                raise ValueError("upstream rejected request")
            if obj.get("choices"):
                token = obj["choices"][0]["delta"].get("content")
                if token:
                    yield token
        raise ValueError("stream closed before DONE")


async def trial(name, ok, start, correct):
    await db.rows(
        "insert into trials(model,ok,ms,correct) values(%s,%s,%s,%s)",
        name,
        ok,
        (time.perf_counter() - start) * 1000,
        correct,
    )


def grade(body, answer):
    if not body.expected:
        return None
    norm = lambda s: s.strip().rstrip(".!").casefold()
    return norm(answer) == norm(body.expected)


def packet(identity, model, text, stream, finish=False):
    item = {"index": 0, "finish_reason": "stop" if finish else None}
    if stream:
        item["delta"] = {} if finish else {"role": "assistant", "content": text}
    else:
        item["message"] = {"role": "assistant", "content": text}
    return {
        "id": "chatcmpl-" + identity,
        "object": "chat.completion.chunk" if stream else "chat.completion",
        "model": model,
        "created": int(time.time()),
        "choices": [item],
    }


@app.post("/v1/chat/completions")
async def chat(body: Chat, account=Depends(account)):
    user, limit = account
    tokens = sum(count(m.content) + 4 for m in body.messages)
    if tokens > 8192:
        raise HTTPException(413, "Context exceeds 8192 tokens")
    await db.throttle(user, tokens + body.max_tokens)
    span = tracer.start_span("chat.completions")
    identity = format(span.get_span_context().trace_id, "032x")
    span.set_attribute("routing.strategy", body.strategy)
    start = time.perf_counter()

    def elapsed():
        return (time.perf_counter() - start) * 1000

    vector = None
    hit = None
    scope = ""
    hops = []
    selected = None
    stream = None
    reserved = False
    try:
        with trace.use_span(span, end_on_exit=False):
            order = await rank(body)
            message = body.messages[-1]
            if (
                body.cache
                and len(body.messages) == 1
                and message.role == "user"
                and body.temperature == 0
            ):
                scope = json.dumps(
                    [
                        body.model,
                        body.strategy,
                        body.max_tokens,
                        body.fallback,
                        guard(message.content),
                        [spec["model"] for spec in PROVIDERS.values()],
                    ]
                )
                with tracer.start_as_current_span("semantic-cache"):
                    vector = await asyncio.to_thread(embedding, message.content)
                    if vector is not None:
                        hit = await db.lookup(user, scope, vector)
            await db.reserve(
                user,
                limit,
                identity,
                0 if hit else max(RATES[n] for n in order) * (tokens + body.max_tokens),
                tokens,
            )
            reserved = True
            if hit:
                selected, first = hit["model"], hit["answer"]
            else:
                for name in order:
                    if await db.cache.exists("cooldown:" + name) and len(order) > 1:
                        continue
                    hops.append(name)
                    began = time.perf_counter()
                    candidate = stream_provider(name, body)
                    try:
                        with tracer.start_as_current_span("first-token." + name):
                            first = await anext(candidate)
                        selected = name
                        stream = candidate
                        break
                    except (
                        httpx.HTTPError,
                        StopAsyncIteration,
                        ValueError,
                        KeyError,
                        TypeError,
                    ):
                        await candidate.aclose()
                        await db.cache.set("cooldown:" + name, 1, ex=12)
                        await trial(name, False, began, None)
            if selected is None:
                raise HTTPException(503, "No available providers")
    except BaseException:
        span.end()
        if reserved:
            await db.finish(identity, selected, "failed", elapsed(), 0, None, 0, hops)
        raise
    span.set_attribute("provider", selected)
    span.set_attribute("cached", bool(hit))
    span.set_attribute("attempts", ",".join(hops))
    headers = {
        "X-Trace-Id": identity,
        "X-Provider": selected,
        "X-Cache": "HIT" if hit else "MISS",
        "X-Attempts": ",".join(hops),
        "X-Accel-Buffering": "no",
    }
    parts = []

    async def generate():
        done = False

        async def fragments():
            yield first
            if stream:
                async for value in stream:
                    yield value

        try:
            async for token in fragments():
                if count("".join(parts) + token) > body.max_tokens:
                    break
                parts.append(token)
                yield token
            done = True
        finally:

            async def settle():
                try:
                    if stream:
                        await stream.aclose()
                    text = "".join(parts)
                    output = count(text)
                    charge = 0 if hit else (tokens + output) * RATES[selected]
                    outcome = grade(body, text) if done else None
                    await db.finish(
                        identity,
                        selected,
                        ("cached" if hit else "ok") if done else "interrupted",
                        elapsed(),
                        charge,
                        outcome,
                        output,
                        hops,
                    )
                    if not hit:
                        await trial(selected, done, began, outcome)
                        if done and vector is not None and text:
                            await db.remember(user, scope, vector, text, selected)
                finally:
                    span.end()

            await asyncio.shield(settle())

    if body.stream:

        async def sse():
            async for token in generate():
                yield (
                    "data: "
                    + json.dumps(packet(identity, selected, token, True))
                    + "\n\n"
                )
            yield (
                "data: "
                + json.dumps(packet(identity, selected, "", True, True))
                + "\n\n"
            )
            yield "data: [DONE]\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream", headers=headers)
    answer = "".join([token async for token in generate()])
    result = packet(identity, selected, answer, False, True)
    generated = count(answer)
    result["usage"] = {
        "prompt_tokens": tokens,
        "completion_tokens": generated,
        "total_tokens": tokens + generated,
    }
    return JSONResponse(result, headers=headers)


app.mount("/", StaticFiles(directory="static", html=True, check_dir=False), name="web")
