# ---------------------------------------------------------------------------
# GitHub webhook into Jenkins: GitHub calls Jenkins the moment you push.
# Lock 1 of 3 (network): HTTPS on the Jenkins server is open ONLY to GitHub's
# webhook senders. Lock 2 is Caddy (only POST /github-webhook/ is forwarded),
# Lock 3 is Jenkins checking each message's HMAC signature against a shared secret.
# ---------------------------------------------------------------------------

# GitHub publishes the addresses its webhooks come from. Reading them at plan time
# keeps the rule current, like a dynamic address object on a firewall.
data "http" "github_meta" {
  url = "https://api.github.com/meta"
  request_headers = {
    Accept = "application/vnd.github+json"
  }
}

locals {
  # IPv4 only: the VPC and the Elastic IP are IPv4.
  github_hook_cidrs = toset([
    for cidr in jsondecode(data.http.github_meta.response_body).hooks : cidr
    if !strcontains(cidr, ":")
  ])
}

resource "aws_vpc_security_group_ingress_rule" "jenkins_webhook_from_github" {
  for_each          = local.github_hook_cidrs
  security_group_id = aws_security_group.jenkins.id
  cidr_ipv4         = each.value
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  description       = "GitHub webhooks (HTTPS)"
}

# Let's Encrypt must reach port 80 to prove we control the IP (HTTP-01 challenge),
# because 443 is restricted to GitHub. Caddy answers only the challenge and redirects
# everything else to HTTPS, where the GitHub-only rule applies.
resource "aws_vpc_security_group_ingress_rule" "jenkins_acme_http" {
  security_group_id = aws_security_group.jenkins.id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 80
  to_port           = 80
  ip_protocol       = "tcp"
  description       = "Lets Encrypt HTTP-01 challenge (certificate renewal)" # AWS allows no apostrophes here
}

output "github_hook_cidrs" { value = local.github_hook_cidrs }
output "webhook_url" { value = "https://${aws_eip.jenkins.public_ip}/github-webhook/" }
