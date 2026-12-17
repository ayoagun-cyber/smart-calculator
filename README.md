# Smart Calculator

A full-stack "intelligent" calculator with a web frontend, a Python API backend, and infrastructure-as-code for a Jenkins CI/CD server on AWS. It handles basic and scientific math, understands plain-English requests, and includes an **AI agent** that plans multi-step problems while the calculator's own tools do every bit of math.

It's organized as a single repository with three parts: the frontend, the backend and the infrastructure.

## What's inside

| Folder | What it is | Tech |
|---|---|---|
| [`Intelligent-Calculator-Frontend`](Intelligent-Calculator-Frontend) | Web interface: basic and scientific calculators, a natural-language assistant, history and API status | Next.js, React, TypeScript, Vitest |
| [`Intelligent-Calculator-Backend`](Intelligent-Calculator-Backend) | REST API for math parsing, scientific operations, natural-language calculation, history, MCP tools and a tool-calling AI agent | Python, FastAPI, SQLAlchemy, FastMCP, Claude API, Pytest |
| [`jenkins-ec2-iac-auto`](jenkins-ec2-iac-auto) | Provisions a Jenkins server on AWS: VPC, subnet, security group, EC2 and SSM access, then installs Jenkins, Docker, kubectl and Helm | Terraform, Ansible, Bash |

## How it fits together

```
Browser ──► Next.js frontend ──► /api/proxy ──► FastAPI backend ──► SQLite / PostgreSQL
                                                     │
                                                     ├── FastMCP tools (for MCP clients)
                                                     └── AI agent ──► Claude API (plans) + MCP tools (math)

Jenkins on AWS EC2 (Terraform + Ansible)
   └── builds Docker images, pushes them to Amazon ECR, deploys them as containers
```

- The browser only talks to the frontend. A server-side proxy route forwards requests to the backend, so no backend address or secret is exposed to the browser.
- Each app ships with a Dockerfile, a Jenkinsfile, Kubernetes manifests (`k8s/base.yaml`) and a rollback script.

## Running it locally

**Backend** (Python 3.11+):
```bash
cd Intelligent-Calculator-Backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.main:app --reload --port 8000
```
API docs are at http://localhost:8000/docs.

To use the AI assistant with Claude locally, store your Claude API key in Bitwarden (item `smart-calculator-anthropic`) and start the backend with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-backend.ps1` instead. The script loads the key into memory only, never onto disk. Without a key, the assistant still answers common questions with its built-in rules engine.

**Frontend** (Node.js 22+), in a second terminal:
```bash
cd Intelligent-Calculator-Frontend
npm install
cp .env.example .env.local
npm run dev
```
Then open http://localhost:3000.

**Infrastructure:** see [`jenkins-ec2-iac-auto/README.md`](jenkins-ec2-iac-auto/README.md). Note that it creates real, billable AWS resources.

## AI assistant

The **AI Assistant** tab is powered by a tool-calling agent. Ask a multi-step question in plain English, such as *"Dinner was $850 for 5 people. Add an 18% tip and split it evenly."*

```
question ──► Claude plans ──► calculate_expression("850 * 1.18") = 1003
                         ──► calculate_expression("1003 / 5")   = 200.6
                         ──► "Each person pays $200.60."
```

The language model decides **which** calculations to run; the MCP calculator tools **do** them. Models are good at planning and unreliable at arithmetic, so the agent is instructed never to calculate on its own. The UI shows every tool call, so each answer can be checked.

- **Chat:** follow-up questions remember the conversation (*"what if 6 people came instead?"*). The browser keeps the chat and sends recent turns with each question; the server stores no conversations, and it rejects malformed or oversized ones (at most 20 earlier messages, alternating user and assistant, with a size cap).
- **Hands-free voice mode:** tap the microphone once and just talk. Each spoken question is sent after you pause (2, 3 or 5 seconds, your choice; the app runs its own silence timer, because the browser's default cuts speakers off after a short pause) and the answer is read aloud, then it listens for the next one, until you tap the microphone again. The microphone is off while an answer is being read, so it never hears itself. Typed chats stay silent. This uses the browser's built-in speech features (free, no server changes), and microphone access requires HTTPS.
- **Saved to History:** each answer is stored with the question and the final calculation.
- **Graceful fallback:** if the model isn't configured, is down, or the visitor has reached the rate limit, a free, offline **rules engine** answers instead, so common questions like *"15% of 200"* keep working. The UI says when this happened.

- **Endpoint:** `POST /api/v1/agent` with `{"prompt": "..."}` returns the answer, every tool call with its inputs and outputs, and the tokens used.
- **Code:** [`app/agent.py`](Intelligent-Calculator-Backend/app/agent.py). The agent loop is provider-agnostic: Claude (hosted) and Ollama (local) are built in, and another provider is one class away.
- **Model:** Claude Haiku by default, which is fast and costs a fraction of a cent per question. Change it with `LLM_MODEL`.
- **Or a local model:** set `LLM_PROVIDER=ollama` to run the same agent (same tools, limits, chat and voice) on a small model on your own machine through [Ollama](https://ollama.com), `qwen2.5:3b` by default. Nothing leaves the computer and there is no per-question cost. Answers are less reliable than Claude's on complex questions, so production stays on Claude. To try it: install Ollama, run `ollama pull qwen2.5:3b`, then start the backend with `scripts\run-backend-ollama.ps1`.

**Securing the agent**

| Risk | Control |
|---|---|
| Prompt injection ("ignore your rules and…") | The agent can only call two pure math tools (an allowlist), so a hijacked agent can still only do arithmetic. User text is treated as data in the system prompt. |
| Runaway loops and cost abuse | Limits per request: 500-character questions, 6 model turns, 10 tool calls, 20,000 tokens. Rate limits: 5 questions a minute and 50 a day per visitor, plus a hard cap of 500 a day for the whole server. Limits are checked before the model is called, so a refused request costs nothing. All are configurable. |
| Leaked API key | The key lives in the Jenkins credential store, reaches the server over SSH stdin into a `600` env file, and never enters Git, the Docker image or the build logs. |
| Leaky error messages | Provider errors are logged by type only; users get a generic message. |
| Unchecked answers | Every tool call is returned and shown in the UI. |

The agent's tests use a scripted fake model, so CI needs no API key and costs nothing. They cover multi-step tool use, the tool allowlist, tool errors, the step and token limits, input length and the "not configured" case.

## CI/CD pipeline

Every push to `main` is tested, built and deployed automatically. The build server and the production server are separate EC2 instances, and both are created from code.

```
git push ─► GitHub ── signed webhook (HTTPS) ─► Jenkins server ─► test ─► build ─► Amazon ECR
                                                │
                                                └─ deploy over SSH (private network) ─► Prod server ─► health check
```

| | Jenkins server (build only) | Prod server (runs the app) |
|---|---|---|
| Private IP | `10.42.1.138` | `10.42.1.20` |
| Public IP | Fixed (Elastic IP) | Fixed (Elastic IP) |
| Runs | Jenkins, Docker, build tools | Caddy (HTTPS) and Docker: frontend, backend, PostgreSQL |
| Inbound | **443 from GitHub's webhook IPs only** (one path: `/github-webhook/`); 80 for certificate renewal; **no SSH** (admin access via AWS Session Manager) | **443 (HTTPS)** and 80 (redirect to HTTPS) from anywhere; SSH from the Jenkins security group and the admin IP |

**1. Provision the infrastructure (Terraform).** [`jenkins-ec2-iac-auto/terraform`](jenkins-ec2-iac-auto/terraform) builds a dedicated VPC, public subnet, internet gateway and route table, then two Ubuntu 24.04 servers, each with its own security group, IAM role (SSM access), Elastic IP, encrypted disk and IMDSv2 required. Terraform state is kept in a versioned, encrypted S3 bucket with state locking.

**2. Configure the servers (Ansible).** [`site.yml`](jenkins-ec2-iac-auto/ansible/site.yml) installs Jenkins LTS, Java 21, Docker and build tools on the Jenkins server. [`prod.yml`](jenkins-ec2-iac-auto/ansible/prod.yml) installs **only Docker and Caddy** on prod and authorizes Jenkins's deploy key, keeping the production attack surface small.

**3. Run the pipelines (Jenkins).** There is one pipeline job per app, each pointing at its own Jenkinsfile in this repo:

| Job | Script path | Stages |
|---|---|---|
| `calculator-backend` | `Intelligent-Calculator-Backend/Jenkinsfile` | Checkout → **test (pytest)** → **dependency audit (pip-audit)** → build image → push to ECR → deploy API + PostgreSQL + agent settings to prod → `/health/ready` check |
| `calculator-frontend` | `Intelligent-Calculator-Frontend/Jenkinsfile` | Checkout → **test (typecheck + Vitest)** → **dependency audit (npm audit)** → build image → push to ECR → deploy web app to prod → HTTP check |

- **Automatic and instant:** a GitHub webhook tells Jenkins about each push within seconds.
- **Only what changed is rebuilt:** each job watches only its own folder (Git "included regions"), so a frontend change builds only the frontend, and a docs or infrastructure change builds neither.
- **Tests gate the deploy:** tests run in throwaway containers before anything is built. If one fails, nothing is pushed or deployed, and prod keeps running the last good version.
- **Vulnerable dependencies gate the deploy too:** pip-audit and npm audit check every package, including dev tools, because those run on the build server. A known vulnerability (high or critical, for npm) fails the build before an image exists.
- **Traceable:** images are tagged with both the commit SHA and `latest`, so any deploy can be traced back to the exact commit.
- On prod, the containers share a Docker network, and the frontend reaches the API by container name.

**Security choices**

- **Build and production are separated.** A compromise of the build server is not direct control of production, and production secrets (like the Claude API key) never sit on the build server.
- **The webhook is guarded by three locks.** (1) Network: port 443 on the Jenkins server is open only to GitHub's published webhook IP ranges, which Terraform reads from GitHub's API on every run. (2) Application: Caddy forwards only `POST /github-webhook/` (1 MB limit) and answers 404 to everything else, so the Jenkins UI and login are never exposed. (3) Authenticity: GitHub signs each delivery with a shared secret (HMAC) that Jenkins verifies. A delivery can only say "check for new code"; Jenkins then fetches the code from GitHub itself.
- **No SSH port on the Jenkins server.** Admin access (the Jenkins UI, shell, Ansible) goes through **AWS Session Manager**: the server's SSM agent keeps an outbound connection to AWS, and sessions are authorized by IAM and logged, so nothing connects in. The UI is a Session Manager port-forward to `localhost:8080`; Ansible uses SSH carried inside Session Manager. A Terraform break-glass switch (`-var jenkins_public_ssh=true`) can reopen SSH from the admin IP in an emergency.
- **HTTPS is the only way into the app.** Caddy terminates TLS on prod with a free Let's Encrypt certificate issued for the server's IP address (Let's Encrypt's six-day "shortlived" profile, renewed automatically), adds security headers, and forwards to the app. Port 80 only redirects to HTTPS.
- The app containers are bound to `127.0.0.1`, so they can't be reached from the network even if a firewall rule were opened by mistake; ports 3000 and 8000 are also closed in the security group. API docs are reached through an SSH tunnel.
- Prod accepts SSH **only from the Jenkins security group** (deploys) and the admin IP (`/32`), detected automatically by Terraform.
- Jenkins pushes images with a dedicated IAM user limited to ECR, not with admin credentials.
- AWS keys, the deploy SSH key, the Claude API key and the database password live only in the Jenkins credential store, never in the repo. They reach prod over SSH stdin into `600`-permission env files and are injected at container start; images contain no secrets. Each deploy re-applies the database password, so rotating it needs no code change.
- Locally, the Claude key is loaded from a Bitwarden vault at startup, never stored on disk.
- **Secrets are blocked from the repo twice:** a gitleaks pre-commit hook on the laptop, and GitHub push protection on the server side.
- ECR scans every image for known vulnerabilities on push.
- The AWS account ID isn't hardcoded in the pipelines. Each build looks it up from the ECR credential (`sts get-caller-identity`, which needs no extra IAM permission).

**Lessons learned building it**

- A Python `.gitignore` template ignores `lib/` folders, which silently kept frontend code out of the repo. It worked locally and only failed in CI.
- Windows line endings break Bash scripts and Terraform on Linux, so `.gitattributes` now forces LF for those files.
- Running the build and the deploy on one host as two different Linux users needs per-user lock files.
- The session cookie was marked `Secure` in production, but prod was still plain HTTP, so browsers silently dropped it. Every request got a new session: History looked empty and the per-visitor rate limit never triggered. Neither bug appeared locally, because dev mode didn't set the flag. The cookie is now `Secure` whenever the visitor is actually on HTTPS.
- HTTPS on a bare IP failed even after the certificate was issued: browsers send no server name (SNI) for an IP address, and on EC2 the Elastic IP is 1:1 NAT-ed to a private IP, so Caddy couldn't pick a certificate. Setting `default_sni` to the public IP fixed it.
- Restricting 443 to GitHub blocked Let's Encrypt's default check (TLS-ALPN on 443), so the Jenkins server validates over port 80 (HTTP-01) instead.
- AWS rejects an apostrophe in a security group rule description. Terraform created the other rules and reported the error at the end of the output, where it was easy to miss.
- Jenkins checks a push against the path filter recorded by the job's *last build*, so a changed filter only takes effect after one manual build.
- The first run of the new npm audit stage failed the build: Vitest 3, a test-only tool, pulled in a version of tinypool with two critical prototype-pollution-to-RCE advisories. Production dependencies were clean, but dev tools run on the build server, so it still mattered. Upgrading to Vitest 5 fixed all three findings with no test changes.
- A stopped EC2 instance reports no public IP, and Terraform planned to rebuild the whole server over it. Reading every plan before applying caught it; a `lifecycle { ignore_changes }` rule now prevents it.

## Skills this project covers

- Building a tool-calling AI agent with the Claude API and MCP, and securing it against prompt injection and cost abuse
- Building a REST API with FastAPI and testing it with Pytest
- A modern React/Next.js frontend in TypeScript
- Containerizing apps with Docker and storing images in Amazon ECR
- CI/CD pipelines in Jenkins, from git push to a health-checked deploy on AWS
- Infrastructure as code with Terraform, and configuration management with Ansible
- Network security basics: locked-down security groups, SSH tunneling, and AWS SSM instead of open ports

## Notes

This is a learning project, not a hardened production service. Session history uses a session ID and **not real authentication**, and the Jenkins server setup is a teaching lab. Each folder's own README covers the details and limits.

## License

MIT. See the `LICENSE` file in each folder.
