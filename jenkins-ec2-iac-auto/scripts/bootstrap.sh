#!/usr/bin/env bash
set -euo pipefail
KEY="$HOME/.ssh/intelligent-calculator-jenkins"
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
if [ ! -f "$KEY.pub" ]; then
  if [ -e "$KEY" ]; then echo "Private key already exists without matching public key: $KEY" >&2; exit 1; fi
  ssh-keygen -t ed25519 -f "$KEY" -N "" -C "intelligent-calculator-jenkins"
fi
chmod 600 "$KEY" 2>/dev/null || true
cd "$(dirname "$0")/../terraform"
terraform init
terraform fmt -check
terraform validate
terraform plan -out=jenkins.tfplan
printf '\nReview the plan. To deploy, run: cd terraform && terraform apply jenkins.tfplan\n'
