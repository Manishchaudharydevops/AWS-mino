# MiniCloud (Python / Flask / Vercel edition)

This is a Vercel-friendly rewrite of MiniCloud — a simplified, self-hosted platform
mimicking core AWS services. It's built specifically to fit Vercel's execution model:
one Flask app, deployed as a single Vercel Function, with Redis for state instead of
local files (Vercel Functions are stateless — nothing written to local disk survives
between invocations).

**Architecturally this is a different shape from the Node/Express "microservices +
gateway" version** — that design doesn't work on Vercel (no long-running processes, no
`localhost:PORT` between services). Everything here collapses into one app with
route-prefix "services" instead:

| Prefix       | AWS equivalent | What it does |
|--------------|-----------------|---------------|
| `/auth/*`    | IAM             | API key issuance & verification |
| `/s3/*`      | S3              | Buckets + objects (content stored base64 in Redis) |
| `/ec2/*`     | EC2             | Instance lifecycle — status computed from elapsed time, not timers |
| `/lambda/*`  | Lambda          | Deploy Python code, invoke it in a restricted `exec()` sandbox |
| `/sqs/*`     | SQS             | Send/receive/delete messages, visibility timeout |
| `/dynamo/*`  | DynamoDB        | Simple NoSQL table storage |
| `/monitor/*` | CloudWatch      | Central logs + basic per-service metrics |

The dashboard (`public/`) is plain HTML/CSS/JS, served by Vercel's static CDN,
same-origin with the API — no separate gateway URL to configure.

## Why Redis, and why it matters

Every "service" above stores its data through `api/storage.py`. Set a `REDIS_URL` env
var (any Redis-compatible provider works — Upstash is a common pairing with Vercel) and
data persists properly. **Without it**, storage falls back to an in-memory dict that
only survives while a single function instance stays warm — fine for local testing,
**not reliable in production** since Vercel can spin up multiple isolated instances or
cold-start a fresh one at any time. If you deploy this without Redis, expect buckets,
instances, etc. to randomly "disappear" — that's not a bug, it's the nature of
serverless without external state.

## Local development

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python api/index.py
```

Open `public/index.html` directly, or serve it (e.g. `python -m http.server 8080` from
`public/`) — either way, sign up a user in the Setup tab, save the API key, and use the
console. Without `REDIS_URL` set, state persists only as long as the Python process
stays running.

To test against Redis locally: `docker run -p 6379:6379 redis` then
`export REDIS_URL=redis://localhost:6379`.

## Deploying to Vercel

1. Push this project to a GitHub repo (needs `requirements.txt`, `vercel.json`, `api/`,
   `public/` at the root).
2. In Vercel: **New Project → Import** your repo. Vercel auto-detects the Flask preset
   from `requirements.txt`.
3. **Provision Redis.** In the Vercel dashboard: Storage tab → add a Redis integration
   (e.g. via the Marketplace — Upstash is a common option), or point `REDIS_URL` at any
   Redis instance you already run elsewhere (Settings → Environment Variables).
4. Deploy. Your dashboard and API are live on the same domain, e.g.
   `https://your-project.vercel.app`.

No separate frontend/backend deploy — it's one project, one deploy.

## Honest limitations (please read before relying on this)

- **The Lambda sandbox is not a real security boundary.** `exec()` with a restricted
  builtins dict raises the bar but is not bulletproof — don't run this with genuinely
  untrusted/adversarial code. The in-process timeout (`signal.alarm`) is best-effort:
  it only works in the main thread, silently doesn't fire in some WSGI setups, and the
  real backstop against a runaway function is Vercel's own function-level timeout
  (`maxDuration` in `vercel.json`), which is blunter and slower than an in-process one.
- **EC2 status is simulated via elapsed time**, not real timers or containers — there's
  no actual compute being provisioned. It exists to demonstrate the lifecycle/API shape.
- **Object storage has a ~4MB size limit** per upload in this implementation (objects
  are base64-encoded into Redis strings) — fine for demos, not for real files.
- **No per-user resource isolation** — any valid API key can see all buckets, instances,
  queues, etc. Fine for a personal/demo project, not for multi-tenant use.
- **Rate limiting and the request log are best-effort**, not hardened — this is a
  learning/portfolio project, not production infrastructure.

## Project structure

```
minicloud-vercel/
  requirements.txt
  vercel.json
  api/
    index.py           # Flask app, Vercel entrypoint, registers all blueprints
    storage.py          # Redis-backed storage with in-memory fallback
    auth_util.py         # shared @require_auth decorator
    routes_auth.py         # /auth/*
    routes_s3.py             # /s3/*
    routes_ec2.py              # /ec2/*
    routes_lambda.py             # /lambda/*
    routes_sqs.py                  # /sqs/*
    routes_dynamo.py                 # /dynamo/*
    routes_monitor.py                  # /monitor/*
  public/
    index.html                           # dashboard
    style.css
    app.js
```
