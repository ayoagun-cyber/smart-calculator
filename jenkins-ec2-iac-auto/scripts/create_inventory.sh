#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../terraform"
KEY_FILE="${1:-$(terraform output -raw private_key_path)}"
PUBLIC_IP="$(terraform output -raw public_ip)"
if [[ -z "$PUBLIC_IP" ]]; then echo "No public IP; use SSM or private connectivity." >&2; exit 1; fi
if [[ ! -f "$KEY_FILE" ]]; then echo "SSH private key not found: $KEY_FILE" >&2; exit 1; fi
cat > ../ansible/inventory.ini <<INVENTORY
[jenkins]
jenkins-host ansible_host=${PUBLIC_IP} ansible_user=ubuntu ansible_ssh_private_key_file=${KEY_FILE}
INVENTORY
chmod 600 ../ansible/inventory.ini
printf 'Created ansible/inventory.ini for %s\n' "$PUBLIC_IP"
