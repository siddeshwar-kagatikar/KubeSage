# Why is my pod slow to start? Diagnose it, fix it, and prove the fix with KubeSage

*Draft for a practitioner article (hands-on write-up of the open-source tool). Not the evaluation paper: it leaves out
the experimental design and statistics. Commands below come from the project README; they have not yet been
re-run on a clean machine for this article. Check them before submission.*

## The problem

A pod that takes a minute to become Ready is rarely slow for one obvious reason. The image may be large, the registry
slow, the model download big, the start-up code CPU-bound, the readiness probe too lazy, or the node simply full.
Kubernetes reports each of these in a different place (events, conditions, logs, traces), and finding the dominant
one is usually manual work. Fixing it is the second problem: changing a production Deployment on a hunch is risky.

## What KubeSage does

KubeSage is an open-source tool that closes that loop in four steps.

1. **Profile.** It watches your pods and, when a pod becomes Ready, joins Kubernetes events, pod conditions and
   OpenTelemetry start-up spans into a timeline: scheduling, image pull, container start, application start-up,
   readiness. Rule-based detectors attribute the time to a cause and open an incident when a start-up exceeds its SLO.
2. **Diagnose.** An AI agent investigates the incident with read-only tools (events, pod spec, logs, Prometheus
   metrics, runbooks). Every tool result is stored as numbered evidence, and every claim in the answer must cite it.
   Code checks that every citation points to real evidence and that the answer agrees with the detectors; if the
   answer fails the checks twice, you get the plain detector result, clearly labelled, instead of an unchecked AI
   answer.
3. **Propose a fix, safely.** The agent can only choose from five actions with bounded parameters: switch to a
   smaller image variant, pre-pull the image with a DaemonSet, cache model weights on a volume, tune probes, or adjust
   CPU. The AI never writes manifests; code generates them. Each plan passes policy checks, is shown as a diff, and
   waits for a named human to approve it.
4. **Prove it.** The fix is tested in a separate sandbox namespace: alternating baseline and candidate start-ups with
   a cold image cache each time, guardrails on every trial, and a verdict of improved, regressed, no change or
   failed. Only then do you get a patch for the real workload. KubeSage never applies it for you.

## Why the safety design matters

An AI that can edit a cluster needs limits that do not depend on the AI behaving. KubeSage impersonates a limited
service account, so the Kubernetes API server itself enforces least privilege: read-only across the cluster, no
access to Secrets, writes only in the sandbox namespace. Secrets in logs and environment values are redacted before
storage and before any model call. Every proposal, approval, cluster write and experiment result goes to an audit log.

We also tested the test. The harness was given a fix that changes nothing (it must say "no change"), a fix that makes
things worse (it must say "regressed") and a fix that cannot work (it must say "failed"). It gave the right verdict
in all 12 control experiments. That is what lets you trust a positive result.

## Try it

You need Docker Desktop, kind, kubectl, helm, Python 3.12, Node 22 and a Gemini API key.

```powershell
Copy-Item .env.example .env          # then set GOOGLE_API_KEY
docker compose up -d postgres
.\scripts\setup-cluster.ps1          # kind cluster, throttled registry, model hub, Jaeger, Prometheus
.\scripts\build-images.ps1           # build and push the demo service images
```

Start the backend and the dashboard:

```powershell
# from backend/
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\python -m uvicorn kubesage.main:app --port 8000

# from frontend/
npm install
npm run dev                          # http://localhost:5173
```

Then break something on purpose and watch it work:

```powershell
.\scripts\run-scenario.ps1 -Scenario s1-large-image -Cold
```

Open the dashboard, find the incident, choose "Run diagnosis", then "Propose fix". You will see the evidence, the
proposed change as a diff, and, after you approve, the before/after experiment.

## What to expect, and what not to

On our lab scenarios the detectors named the injected cause every time, and the fixes the agent chose shortened
start-up by tens of seconds. But the faults were injected by us on a laptop cluster, and a plain rule-based detector
did equally well at naming the cause. The AI's value is in checkable explanations and in a safe path from diagnosis to
a verified fix, not in beating rules on these cases. KubeSage is a research prototype: use it on a lab cluster first.

## Where the code is

Source, the lab environment scripts and the evaluation runbook are in the project repository (add the public link
before submission).
