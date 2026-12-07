# Smart Calculator

A full-stack "intelligent" calculator with a web frontend, a Python API backend, and infrastructure-as-code for a Jenkins CI/CD server on AWS. It handles basic and scientific math, understands simple plain-English requests like "15% of 200", and keeps a per-session history.

It's organized as a single repository with three parts: the frontend, the backend and the infrastructure.

## What's inside

| Folder | What it is | Tech |
|---|---|---|
| [`Intelligent-Calculator-Frontend`](Intelligent-Calculator-Frontend) | Web interface: basic and scientific calculators, a natural-language assistant, history and API status | Next.js, React, TypeScript, Vitest |
| [`Intelligent-Calculator-Backend`](Intelligent-Calculator-Backend) | REST API for math parsing, scientific operations, offline natural-language calculation and history, plus MCP tools | Python, FastAPI, SQLAlchemy, FastMCP, Pytest |
| [`jenkins-ec2-iac-auto`](jenkins-ec2-iac-auto) | Provisions a Jenkins server on AWS: VPC, subnet, security group, EC2 and SSM access, then installs Jenkins, Docker, kubectl and Helm | Terraform, Ansible, Bash |

## How it fits together

```
Browser ──► Next.js frontend ──► /api/proxy ──► FastAPI backend ──► SQLite / PostgreSQL
                                                     │
                                                     └── FastMCP tools (for MCP clients)

Jenkins on AWS EC2 (Terraform + Ansible)
   └── builds, tests, scans (Trivy, pip-audit), pushes Docker images, deploys to Kubernetes staging
```

- The browser only talks to the frontend. A server-side proxy route forwards requests to the backend, so no backend address or secret is exposed to the browser.
- Each app ships with a Dockerfile, Kubernetes manifests (`k8s/base.yaml`), a Jenkinsfile and a rollback script.

## Running it locally

**Backend** (Python 3.11+):
```bash
cd Intelligent-Calculator-Backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.main:app --reload --port 8000
```
API docs are at http://localhost:8000/docs.

**Frontend** (Node.js 22+), in a second terminal:
```bash
cd Intelligent-Calculator-Frontend
npm install
cp .env.example .env.local
npm run dev
```
Then open http://localhost:3000.

**Infrastructure:** see [`jenkins-ec2-iac-auto/README.md`](jenkins-ec2-iac-auto/README.md). Note that it creates real, billable AWS resources.

## Skills this project covers

- Building a REST API with FastAPI and testing it with Pytest
- A modern React/Next.js frontend in TypeScript
- Containerizing apps with Docker and deploying them to Kubernetes
- CI/CD pipelines in Jenkins, including security scanning with Trivy and pip-audit
- Infrastructure as code with Terraform, and configuration management with Ansible
- Network security basics: locked-down security groups, SSH tunneling, and AWS SSM instead of open ports

## Notes

This is a learning project, not a hardened production service. Session history uses a session ID and **not real authentication**, and the Jenkins server setup is a teaching lab. Each folder's own README covers the details and limits.

## License

MIT. See the `LICENSE` file in each folder.
