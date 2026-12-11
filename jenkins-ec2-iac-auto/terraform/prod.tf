# ---------------------------------------------------------------------------
# Production server: runs only the app containers (frontend, backend, Postgres).
# Jenkins builds and deploys; prod just runs. A compromise of Jenkins no longer
# means direct control of production, and builds no longer slow the live app.
# ---------------------------------------------------------------------------

resource "aws_security_group" "prod" {
  name_prefix = "${var.name}-prod-"
  description = "Production app host"
  vpc_id      = aws_vpc.lab.id
  tags        = merge(var.tags, { Name = "${var.name}-prod-sg" })
  lifecycle { create_before_destroy = true }
}

# SSH from Jenkins only (deploys travel inside the VPC, by security group, not IP).
resource "aws_vpc_security_group_ingress_rule" "prod_ssh_from_jenkins" {
  security_group_id            = aws_security_group.prod.id
  referenced_security_group_id = aws_security_group.jenkins.id
  from_port                    = 22
  to_port                      = 22
  ip_protocol                  = "tcp"
  description                  = "Deploys from Jenkins"
}

# SSH from your workstation, for Ansible and troubleshooting.
resource "aws_vpc_security_group_ingress_rule" "prod_ssh_admin" {
  for_each          = toset(local.effective_ssh_cidrs)
  security_group_id = aws_security_group.prod.id
  cidr_ipv4         = each.value
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
  description       = "Admin SSH"
}

resource "aws_vpc_security_group_egress_rule" "prod_ipv4" {
  security_group_id = aws_security_group.prod.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
  description       = "Outbound internet access (image pulls, updates)"
}

resource "aws_iam_role" "prod" {
  name_prefix        = "${var.name}-prod-"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" } }] })
  tags               = var.tags
}
resource "aws_iam_role_policy_attachment" "prod_ssm" {
  role       = aws_iam_role.prod.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_instance_profile" "prod" {
  name_prefix = "${var.name}-prod-"
  role        = aws_iam_role.prod.name
}

resource "aws_instance" "prod" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.prod_instance_type
  subnet_id                   = aws_subnet.public.id
  private_ip                  = var.prod_private_ip # fixed, so Jenkinsfiles can deploy to it
  vpc_security_group_ids      = [aws_security_group.prod.id]
  key_name                    = aws_key_pair.jenkins.key_name
  associate_public_ip_address = true
  iam_instance_profile        = aws_iam_instance_profile.prod.name
  monitoring                  = true
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.prod_root_volume_gb
    encrypted             = true
    delete_on_termination = true
  }
  tags       = merge(var.tags, { Name = "${var.name}-prod", Project = "intelligent-calculator", Role = "prod" })
  depends_on = [aws_route_table_association.public]

  lifecycle {
    ignore_changes = [associate_public_ip_address, ami]
  }
}

resource "aws_eip" "prod" {
  domain     = "vpc"
  instance   = aws_instance.prod.id
  tags       = merge(var.tags, { Name = "${var.name}-prod-eip" })
  depends_on = [aws_internet_gateway.lab]
}
