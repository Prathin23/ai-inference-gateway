import json, time
import redis.asyncio as redis
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from fastapi import HTTPException

pool = AsyncConnectionPool(
    "postgresql://lab:lab@db:5432/app", open=False, kwargs={"row_factory": dict_row}
)
cache = redis.Redis(host="cache", decode_responses=True)


async def start():
    await pool.open(wait=True)
    async with pool.connection() as db:
        for sql in open("schema.sql").read().split(";"):
            if sql.strip():
                await db.execute(sql)


async def rows(sql, *params):
    async with pool.connection() as db:
        cur = await db.execute(sql, params)
        return await cur.fetchall() if cur.description else []


async def throttle(user, tokens):
    window = int(time.time() // 60)
    ok = await cache.eval(
        """
        local value=tonumber(redis.call('get',KEYS[1]) or '0')
        if value+tonumber(ARGV[1])>tonumber(ARGV[2]) then return 0 end
        redis.call('incrby',KEYS[1],ARGV[1])
        redis.call('expire',KEYS[1],120)
        return 1
        """,
        1,
        f"tokens:{user}:{window}",
        tokens,
        100 if user == "rate" else 30000,
    )
    if not ok:
        raise HTTPException(
            429,
            "Token window exhausted",
            headers={"Retry-After": str(60 - int(time.time()) % 60)},
        )


async def reserve(user, limit, trace, amount, prompt_tokens):
    async with pool.connection() as db:
        await db.execute("select pg_advisory_xact_lock(hashtext(%s))", (user,))
        cur = await db.execute(
            "select coalesce(sum(micro),0) as total from requests where client=%s and created>=current_date",
            (user,),
        )
        if (await cur.fetchone())["total"] + amount > limit:
            raise HTTPException(402, "Daily budget exceeded")
        await db.execute(
            "insert into requests(trace,client,micro,input_tokens) values(%s,%s,%s,%s)",
            (trace, user, amount, prompt_tokens),
        )


async def finish(trace, model, status, latency, micro, outcome, generated, hops):
    await rows(
        """update requests set model=%s,status=%s,ms=%s,micro=%s,correct=%s,output_tokens=%s,attempts=%s
        where trace=%s""",
        model,
        status,
        round(latency, 1),
        micro,
        outcome,
        generated,
        ",".join(hops),
        trace,
    )


async def lookup(user, scope, vector):
    found = await rows(
        """select model,answer,1-(embedding <=> %s::vector) as similarity from answers
        where client=%s and scope=%s and created>now()-interval '30 minutes'
        order by embedding <=> %s::vector limit 1""",
        json.dumps(vector),
        user,
        scope,
        json.dumps(vector),
    )
    return found[0] if found and found[0]["similarity"] >= 0.935 else None


async def remember(user, scope, vector, answer, model):
    await rows(
        "insert into answers(client,scope,embedding,answer,model) values(%s,%s,%s::vector,%s,%s)",
        user,
        scope,
        json.dumps(vector),
        answer,
        model,
    )


async def metrics(user):
    return await rows(
        """select model, count(*) as requests, round(avg(ms),1) as avg_ms,
        round(percentile_cont(.95) within group(order by ms)::numeric,1) as p95,
        round(100*avg(correct::int),1) as quality, sum(micro) as micro, count(*) filter(where status='cached') as hits
        from requests where client=%s and created>=current_date and status in ('ok','cached')
        group by model order by model""",
        user,
    )
