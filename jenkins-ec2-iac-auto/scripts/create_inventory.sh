#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../terraform"
KEY_FILE="${1:-$(terraform output -raw private_key_path)}"
JENKINS_IP="$(terraform output -raw public_ip)"
PROD_IP="$(terraform output -raw prod_public_ip)"
if [[ -z "$JENKINS_IP" || -z "$PROD_IP" ]]; then echo "Missing public IPs; run terraform apply first." >&2; exit 1; fi
if [[ ! -f "$KEY_FILE" ]]; then echo "SSH private key not found: $KEY_FILE" >&2; exit 1; fi
cat > ../ansible/inventory.ini <<INVENTORY
[jenkins]
jenkins-host ansible_host=${JENKINS_IP} ansible_user=ubuntu ansible_ssh_private_key_file=${KEY_FILE}

[prod]
prod-host ansible_host=${PROD_IP} ansible_user=ubuntu ansible_ssh_private_key_file=${KEY_FILE}
INVENTORY
chmod 600 ../ansible/inventory.ini
printf 'Created ansible/inventory.ini (jenkins %s, prod %s)\n' "$JENKINS_IP" "$PROD_IP"
