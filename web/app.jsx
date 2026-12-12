import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
const usd = (m) => "$" + (m / 1e6).toFixed(6);
const title = (s) => s[0].toUpperCase() + s.slice(1);
function App() {
  const [token, key] = useState("demo-local"),
    [data, set] = useState(),
    [error, warn] = useState(""),
    [busy, lock] = useState(false);
  const [prompt, ask] = useState(
    "What is the capital of France? Reply with only the answer.",
  );
  const [expected, grade] = useState("Paris"),
    [policy, strategy] = useState("balanced"),
    [results, show] = useState([]);
  const headers = {
    "Content-Type": "application/json",
    Authorization: "Bearer " + token,
  };
  async function refresh() {
    const r = await fetch("/api/analytics", { headers });
    if (r.ok) set(await r.json());
    else set(null);
  }
  useEffect(() => {
    refresh().catch((e) => warn(e.message));
    const timer = setInterval(() => refresh().catch(() => {}), 4000);
    return () => clearInterval(timer);
  }, [token]);
  async function send(compare) {
    lock(true);
    warn("");
    show([]);
    try {
      let responses = [];
      for (const model of compare ? ["swift", "atlas"] : ["auto"]) {
        const r = await fetch("/v1/chat/completions", {
          method: "POST",
          headers,
          body: JSON.stringify({
            model,
            strategy: policy,
            messages: [{ role: "user", content: prompt }],
            temperature: 0,
            max_tokens: 64,
            expected: expected || null,
            cache: !compare,
            fallback: !compare,
          }),
        });
        const body = await r.json();
        if (!r.ok) throw Error(JSON.stringify(body.detail));
        responses.push({
          model: body.model,
          content: body.choices[0].message.content,
          cache: r.headers.get("X-Cache"),
          tokens: body.usage.total_tokens,
        });
        show([...responses]);
      }
    } catch (e) {
      warn(e.message);
    } finally {
      lock(false);
      refresh();
    }
  }
  return (
    <>
      <header>
        <div>
          <i>⇄</i> Relay
          <span>
            Inference gateway &nbsp; / &nbsp;{" "}
            <a style={{ color: "inherit" }} href="http://localhost:16686">
              Traces ↗
            </a>
          </span>
        </div>
      </header>
      <main>
        <div className="row">
          <h1>Model traffic</h1>
          <label>
            Workspace token &nbsp;
            <input
              type="password"
              value={token}
              onChange={(e) => key(e.target.value)}
            />
          </label>
        </div>
        {error && <p role="alert">{error}</p>}
        {!data ? (
          <p>Connecting · check the workspace token</p>
        ) : (
          <>
            <div className="grid">
              {[
                ["Requests today", data.requests],
                ["Estimated cost", usd(data.spent)],
                ["Daily budget left", usd(data.limit - data.spent)],
                ["Cache hits", data.hits],
              ].map(([k, v]) => (
                <article key={k}>
                  <small>{k}</small>
                  <h3>{v}</h3>
                </article>
              ))}
            </div>
            <div className="split">
              <section>
                <h2>Test a prompt</h2>
                <textarea
                  aria-label="Prompt"
                  value={prompt}
                  onChange={(e) => ask(e.target.value)}
                />
                <div className="row">
                  <label>
                    Reference answer
                    <br />
                    <input
                      value={expected}
                      onChange={(e) => grade(e.target.value)}
                    />
                  </label>
                  <label>
                    Route by
                    <br />
                    <select
                      value={policy}
                      onChange={(e) => strategy(e.target.value)}
                    >
                      {["balanced", "cost", "speed", "quality"].map((p) => (
                        <option key={p} value={p}>
                          {title(p)}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <nav>
                  <button
                    disabled={busy}
                    className="primary"
                    onClick={() => send(false)}
                  >
                    Route prompt →
                  </button>
                  <button disabled={busy} onClick={() => send(true)}>
                    Compare both
                  </button>
                </nav>
                <div className="result" data-testid="result">
                  {results.map((r) => (
                    <div key={r.model}>
                      <strong>{title(r.model)}</strong>
                      <pre>{r.content}</pre>
                      <small>
                        {r.tokens} tokens · Cache {r.cache}
                      </small>
                    </div>
                  ))}
                </div>
              </section>
              <section>
                <div className="row">
                  <h2>Provider comparison</h2>
                  <em>Today · UTC</em>
                </div>
                {data.providers.length === 0 ? (
                  <p>Send a prompt to start measuring performance.</p>
                ) : (
                  data.providers.map((p) => (
                    <div key={p.model}>
                      <div className="row">
                        <strong>
                          {title(p.model)}{" "}
                          <small> · {data.models[p.model]}</small>
                        </strong>
                        <span className="pill">{p.requests} requests</span>
                      </div>
                      <progress
                        max={Math.max(
                          ...data.providers.map((s) => s.avg_ms),
                          1,
                        )}
                        value={p.avg_ms}
                      />
                      <p>
                        {p.avg_ms} ms mean · {p.p95} ms p95 · {usd(p.micro)}
                      </p>
                      <p>
                        <small>
                          Reference match &nbsp;{" "}
                          {p.quality == null ? "Unscored" : p.quality + "%"}
                        </small>
                      </p>
                    </div>
                  ))
                )}
                <small>
                  Illustrative prices · Swift $2 and Atlas $8 per million
                  tokens. Cached responses are free.
                </small>
              </section>
            </div>
            <section>
              <div className="row">
                <h2>Recent traces</h2>
                <small>Last 35 requests</small>
              </div>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Time",
                        "Route",
                        "Status",
                        "Tokens",
                        "Latency",
                        "Cost",
                        "Trace",
                      ].map((k) => (
                        <th key={k}>{k}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.calls.map((r) => (
                      <tr key={r.trace}>
                        <td>{new Date(r.created).toLocaleTimeString()}</td>
                        <td
                          className={r.attempts?.includes(",") ? "route" : ""}
                        >
                          {r.attempts?.replaceAll(",", " → ") || r.model || "—"}
                        </td>
                        <td>
                          <em
                            className={
                              ["ok", "cached"].includes(r.status) ? "" : "bad"
                            }
                          >
                            {r.status}
                          </em>
                        </td>
                        <td>{r.input_tokens + (r.output_tokens || 0)}</td>
                        <td>{r.ms ?? "—"} ms</td>
                        <td>{usd(r.micro)}</td>
                        <td>
                          <a href={"http://localhost:16686/trace/" + r.trace}>
                            {r.trace.slice(0, 9)} ↗
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
