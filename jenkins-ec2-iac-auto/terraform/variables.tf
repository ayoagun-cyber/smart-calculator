variable "aws_region" {
  type    = string
  default = "us-east-1"
}
variable "name" {
  type    = string
  default = "intelligent-calculator-jenkins"
}
variable "instance_type" {
  type    = string
  default = "t3.large"
}
variable "associate_public_ip_address" {
  type    = bool
  default = true
}
variable "root_volume_gb" {
  type    = number
  default = 80
  validation {
    condition     = var.root_volume_gb >= 50
    error_message = "Set at least 50 GiB for Jenkins."
  }
}
variable "public_key_path" {
  type        = string
  default     = "~/.ssh/intelligent-calculator-jenkins.pub"
  description = "Public SSH key generated locally with scripts/bootstrap.sh; the private key stays outside Terraform state."
}
variable "ssh_cidrs" {
  type        = list(string)
  default     = []
  description = "Optional override for SSH. If empty, automatically restrict to workstation's detected public IP/32."
}
variable "jenkins_cidrs" {
  type        = list(string)
  default     = []
  description = "Jenkins 8080 remains closed by default; access with SSH port forwarding."
}
variable "web_cidrs" {
  type        = list(string)
  default     = ["0.0.0.0/0"]
  description = "HTTP 80 and HTTPS 443 access; public by default."
}
variable "app_cidrs" {
  type        = list(string)
  default     = []
  description = "Optional override for ports 3000 and 8000; if empty, restrict to detected public IP/32."
}
variable "vpc_cidr" {
  type    = string
  default = "10.42.0.0/16"
}
variable "public_subnet_cidr" {
  type    = string
  default = "10.42.1.0/24"
}
variable "tags" {
  type    = map(string)
  default = { Environment = "training", Owner = "platform-class" }
}
variable "prod_instance_type" {
  type    = string
  default = "t3.small"
}
variable "prod_private_ip" {
  type        = string
  default     = "10.42.1.20"
  description = "Fixed private IP of the prod server; the Jenkinsfiles deploy to it."
}
variable "prod_root_volume_gb" {
  type    = number
  default = 30
}
variable "jenkins_public_ssh" {
  type        = bool
  default     = false
  description = "Break-glass: reopen SSH (22) to the Jenkins server from your IP. Normal access is Session Manager."
}
