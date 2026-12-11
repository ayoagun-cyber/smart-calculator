data "aws_availability_zones" "available" { state = "available" }

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
}

# Current public IPv4: override with ssh_cidrs/app_cidrs if running in a VPN or proxy environment.
data "http" "my_ip" {
  url             = "https://checkip.amazonaws.com/"
  request_headers = { Accept = "text/plain" }
}
locals {
  detected_ipv4       = chomp(data.http.my_ip.response_body)
  client_cidr         = "${local.detected_ipv4}/32"
  effective_ssh_cidrs = length(var.ssh_cidrs) > 0 ? var.ssh_cidrs : [local.client_cidr]
  effective_app_cidrs = length(var.app_cidrs) > 0 ? var.app_cidrs : [local.client_cidr]
  web_ingress = {
    for pair in setproduct([80, 443], var.web_cidrs) :
    "${pair[0]}-${pair[1]}" => { port = pair[0], cidr = pair[1] }
  }
  app_ingress = {
    for pair in setproduct([3000, 8000], local.effective_app_cidrs) :
    "${pair[0]}-${pair[1]}" => { port = pair[0], cidr = pair[1] }
  }
}

resource "aws_vpc" "lab" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = merge(var.tags, { Name = "${var.name}-vpc" })
}
resource "aws_internet_gateway" "lab" {
  vpc_id = aws_vpc.lab.id
  tags   = merge(var.tags, { Name = "${var.name}-igw" })
}
resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.lab.id
  cidr_block              = var.public_subnet_cidr
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = true
  tags                    = merge(var.tags, { Name = "${var.name}-public" })
}
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.lab.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.lab.id
  }
  tags = merge(var.tags, { Name = "${var.name}-public-rt" })
}
resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

resource "aws_key_pair" "jenkins" {
  key_name_prefix = "${var.name}-"
  public_key      = file(pathexpand(var.public_key_path))
  tags            = var.tags
}
resource "aws_security_group" "jenkins" {
  name_prefix = "${var.name}-"
  description = "Jenkins lab host"
  vpc_id      = aws_vpc.lab.id
  tags        = merge(var.tags, { Name = "${var.name}-sg" })
  lifecycle { create_before_destroy = true }
}
resource "aws_vpc_security_group_ingress_rule" "ssh" {
  for_each          = toset(local.effective_ssh_cidrs)
  security_group_id = aws_security_group.jenkins.id
  cidr_ipv4         = each.value
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
  description       = "Trusted SSH access"
}
resource "aws_vpc_security_group_ingress_rule" "jenkins" {
  for_each          = toset(var.jenkins_cidrs)
  security_group_id = aws_security_group.jenkins.id
  cidr_ipv4         = each.value
  from_port         = 8080
  to_port           = 8080
  ip_protocol       = "tcp"
  description       = "Restricted Jenkins web UI"
}
resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each          = local.web_ingress
  security_group_id = aws_security_group.prod.id # the app now lives on prod
  cidr_ipv4         = each.value.cidr
  from_port         = each.value.port
  to_port           = each.value.port
  ip_protocol       = "tcp"
  description       = "HTTP/HTTPS"
}
resource "aws_vpc_security_group_ingress_rule" "applications" {
  for_each          = local.app_ingress
  security_group_id = aws_security_group.prod.id # the app now lives on prod
  cidr_ipv4         = each.value.cidr
  from_port         = each.value.port
  to_port           = each.value.port
  ip_protocol       = "tcp"
  description       = "Next.js/FastAPI"
}
resource "aws_vpc_security_group_egress_rule" "ipv4" {
  security_group_id = aws_security_group.jenkins.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
  description       = "Outbound internet access"
}
resource "aws_iam_role" "jenkins_ssm" {
  name_prefix        = "${var.name}-"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" } }] })
  tags               = var.tags
}
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.jenkins_ssm.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_instance_profile" "jenkins" {
  name_prefix = "${var.name}-"
  role        = aws_iam_role.jenkins_ssm.name
}
resource "aws_instance" "jenkins" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  vpc_security_group_ids      = [aws_security_group.jenkins.id]
  key_name                    = aws_key_pair.jenkins.key_name
  associate_public_ip_address = var.associate_public_ip_address
  iam_instance_profile        = aws_iam_instance_profile.jenkins.name
  monitoring                  = true
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gb
    encrypted             = true
    delete_on_termination = true
  }
  tags       = merge(var.tags, { Name = var.name, Project = "intelligent-calculator", Role = "jenkins" })
  depends_on = [aws_route_table_association.public]

  # AWS reports this as false while the instance is stopped, which Terraform would
  # treat as a change that forces rebuilding the whole server. Never replace for it.
  lifecycle {
    ignore_changes = [associate_public_ip_address, ami]
  }
}

# Fixed public IP that survives stop/start, so the tunnel command, app URL and
# (later) the domain name never change. Released automatically on terraform destroy.
resource "aws_eip" "jenkins" {
  domain     = "vpc"
  instance   = aws_instance.jenkins.id
  tags       = merge(var.tags, { Name = "${var.name}-eip" })
  depends_on = [aws_internet_gateway.lab]
}
