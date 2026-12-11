terraform {
  required_version = ">= 1.11.0" # needed for S3-native state locking (use_lockfile)

  # State lives in S3, not on a laptop: versioned, encrypted, and usable from any machine.
  # The bucket is created once by hand (see README) because Terraform needs it before it can run.
  backend "s3" {
    bucket       = "smart-calc-tfstate-983829774214"
    key          = "jenkins-ec2/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true # stops two people (or two machines) from changing infrastructure at once
  }

  required_providers {
    aws  = { source = "hashicorp/aws", version = "~> 6.0" }
    http = { source = "hashicorp/http", version = "~> 3.0" }
  }
}
provider "aws" { region = var.aws_region }
