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

**Frontend** (Node.js 22+), in a second terminal:
```bash
cd Intelligent-Calculator-Frontend
npm install
cp .env.example .env.local
npm run dev
```
Then open http://localhost:3000.

**Infrastructure:** see [`jenkins-ec2-iac-auto/README.md`](jenkins-ec2-iac-auto/README.md). Note that it creates real, billable AWS resources.

## CI/CD pipeline

Every change is built and deployed by Jenkins, running on an EC2 server that is itself created from code.

```
git push ──► GitHub ──► Jenkins (EC2) ──► docker build ──► Amazon ECR ──► deploy over SSH ──► health check
```

**1. Provision the server (Terraform).** [`jenkins-ec2-iac-auto/terraform`](jenkins-ec2-iac-auto/terraform) builds a dedicated VPC, public subnet, internet gateway, route table, security group, IAM role for SSM, SSH key pair and an Ubuntu 24.04 EC2 instance (encrypted disk, IMDSv2 required).

**2. Configure it (Ansible).** [`jenkins-ec2-iac-auto/ansible/site.yml`](jenkins-ec2-iac-auto/ansible/site.yml) installs Jenkins LTS, Java 21, Docker, Terraform, kubectl and Helm.

**3. Run the pipelines (Jenkins).** There is one pipeline job per app, each pointing at its own Jenkinsfile in this repo:

| Job | Script path | Stages |
|---|---|---|
| `calculator-backend` | `Intelligent-Calculator-Backend/Jenkinsfile` | Checkout → build image → push to ECR → deploy API + PostgreSQL → `/health/ready` check |
| `calculator-frontend` | `Intelligent-Calculator-Frontend/Jenkinsfile` | Checkout → build image → push to ECR → deploy web app → HTTP check |

Images are tagged with both the commit SHA and `latest`, so any deploy can be traced back to the exact commit. The containers share a Docker network, and the frontend reaches the API by container name.

**Security choices**

- The Jenkins UI (port 8080) is **never exposed**. It is reached through an SSH tunnel: `ssh -L 8080:127.0.0.1:8080 ...`
- SSH and the app ports (3000, 8000) are open only to the operator's own IP (`/32`), detected automatically by Terraform.
- Jenkins pushes images with a dedicated IAM user limited to ECR, not with admin credentials.
- AWS keys and the deploy SSH key live only in the Jenkins credential store, never in the repo.
- ECR scans every image for known vulnerabilities on push.

**Lessons learned building it**

- A Python `.gitignore` template ignores `lib/` folders, which silently kept frontend code out of the repo. It worked locally and only failed in CI.
- Windows line endings break Bash scripts and Terraform on Linux, so `.gitattributes` now forces LF for those files.
- Running the build and the deploy on one host as two different Linux users needs per-user lock files.

## Skills this project covers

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
