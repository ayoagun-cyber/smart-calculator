# Intelligent Calculator — Jenkins EC2 Auto-Provisioning

Creates **its own AWS VPC, internet gateway, public subnet, route table, security group, EC2 instance, SSH key pair registration, and SSM IAM instance profile**. You no longer need a `vpc_id`, `subnet_id`, EC2 key-pair name, or manually determined IP CIDR.

## Prerequisites

- AWS CLI credentials with EC2, VPC and IAM permissions (`aws sts get-caller-identity`).
- Terraform >= 1.6, OpenSSH `ssh-keygen`, Ansible, network access to AWS and `https://checkip.amazonaws.com/`.
- This creates billable AWS infrastructure (t3.large, EBS, public IPv4, etc.).

## EC2 SSH key pair creation (included)

The provisioning bootstrap runs `ssh-keygen` to create an Ed25519 SSH key pair at `~/.ssh/intelligent-calculator-jenkins` (private) and `~/.ssh/intelligent-calculator-jenkins.pub` (public), **only if the pair does not already exist**. Terraform then uses `aws_key_pair.jenkins` to register the public key as an EC2 Key Pair, and the EC2 instance references that key pair. The generated AWS key-pair name is available through `terraform output -raw key_name`. The private key is not uploaded to AWS or stored in Terraform state. Do not delete the private key.

## 0. One-time: create the Terraform state bucket

Terraform state is stored in S3 (see the `backend "s3"` block in `terraform/versions.tf`), so it is versioned, encrypted, locked during changes and usable from any machine. Terraform needs the bucket before it can run, so create it once with the AWS CLI. Bucket names are global, so change the name (here and in `versions.tf`) if you use a different AWS account.

```bash
BUCKET=smart-calc-tfstate-983829774214
aws s3api create-bucket --bucket "$BUCKET" --region us-east-1
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

The bucket is deliberately **not** managed by this Terraform project, so `terraform destroy` never deletes the record of what it built.

## 1. Provision (on your own workstation)

```bash
cd jenkins-ec2-iac-auto
./scripts/bootstrap.sh    # generates ~/.ssh/intelligent-calculator-jenkins locally and runs terraform plan
cd terraform
terraform apply jenkins.tfplan
terraform output
```

A `terraform.tfvars` file is **not required**. Optionally copy `terraform/terraform.tfvars.example` to `terraform/terraform.tfvars` to override defaults. Terraform detects the public IPv4 of the machine running Terraform; if you are on a VPN or run Terraform remotely, that IP may not match the workstation running Ansible. Explicitly override `ssh_cidrs` and `app_cidrs` in that case. On changing networks, rerun `terraform apply` from your current machine to update CIDRs. Network/IP-detection access failures cause Terraform planning to fail rather than silently opening access.

The keypair's **private key remains at `~/.ssh/intelligent-calculator-jenkins`**; Terraform only reads the public key. Keep the key backed up securely; never commit it.

## 2. Install software with Ansible

```bash
cd jenkins-ec2-iac-auto
./scripts/create_inventory.sh
cd ansible
ansible-galaxy collection install -r requirements.yml
ansible -i inventory.ini jenkins -m ping
ansible-playbook -i inventory.ini site.yml
```

Ansible installs Jenkins LTS, Java 21, Docker Engine/Buildx, Compose v2 plugin, Git, Terraform CLI, Helm 3 and kubectl. EC2 Ubuntu 24.04 may need a minute for first boot. Jenkins may need a minute to initialize.

## 3. Access Jenkins securely (AWS Session Manager, no open SSH port)

The Jenkins server has no inbound SSH. Install the [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html) for the AWS CLI, then:

```bash
# Jenkins UI at http://localhost:8080 (keep this running)
aws ssm start-session --target "$(cd terraform && terraform output -raw instance_id)" \
  --document-name AWS-StartPortForwardingSession --parameters '{"portNumber":["8080"],"localPortNumber":["8080"]}'
```

For a shell (and for Ansible), add this to `~/.ssh/config`, then `ssh <instance-id>`:

```
Host i-*
  User ubuntu
  IdentityFile ~/.ssh/intelligent-calculator-jenkins
  ProxyCommand sh -c "aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters 'portNumber=%p'"
```

`scripts/create_inventory.sh` already lists the Jenkins server by instance ID. Emergency only: `terraform apply -var jenkins_public_ssh=true` reopens SSH from your IP.

Open `http://localhost:8080` locally. On the EC2 host retrieve the unlock password with `sudo cat /var/lib/jenkins/secrets/initialAdminPassword`.

## Ports

- 22: auto-detected workstation public IP `/32` (or override `ssh_cidrs`).
- 80, 443: `0.0.0.0/0` by default for future HTTP/HTTPS reverse proxy. Opening a port does not install a reverse proxy or configure TLS.
- 3000, 8000: auto-detected workstation public IP `/32` (or override `app_cidrs`).
- 8080: CLOSED by default. Use SSH tunneling or AWS SSM Session Manager.

## Important

- **Fresh infrastructure:** This project provisions a new VPC; if you already deployed the older Terraform project's EC2 instance, do **not** replace your existing Terraform files/state with these without a deliberate migration. The changed resource graph could replace infrastructure.
- This is a teaching lab. A public IPv4 EC2 instance with an SSH key is not a hardened production Jenkins deployment. Prefer private networking, HTTPS reverse proxy, SSM, zero controller executors, and isolated build agents for production.
- Deployments/actual installation have **not** been executed against an AWS account.
- Keep Terraform state private; it holds resource metadata and may include sensitive details for future additions.
- Destroy resources when finished: `cd terraform && terraform destroy` (after reviewing the plan).
