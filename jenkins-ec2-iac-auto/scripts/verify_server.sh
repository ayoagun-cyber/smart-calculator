#!/usr/bin/env bash
set -euo pipefail
printf '=== Docker ===\n'; docker --version; docker compose version
printf '=== Jenkins ===\n'; systemctl is-active jenkins; systemctl is-enabled jenkins
printf '=== Java ===\n'; java -version
printf '=== Terraform ===\n'; terraform version | head -n1
printf '=== Helm ===\n'; helm version --short
printf '=== kubectl ===\n'; kubectl version --client
printf '=== Jenkins HTTP local ===\n'; curl -IL --max-time 8 http://127.0.0.1:8080/login | head -n 5
printf '=== Docker service ===\n'; systemctl is-active docker
