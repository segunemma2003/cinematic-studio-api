# Cinematic AI Studio — minimal AWS scaffolding (Terraform)

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "cinematic-studio"
}

resource "aws_s3_bucket" "uploads" {
  bucket = "${var.project_name}-uploads"
}

resource "aws_s3_bucket" "frames" {
  bucket = "${var.project_name}-frames"
}

resource "aws_s3_bucket" "videos" {
  bucket = "${var.project_name}-videos"
}

resource "aws_s3_bucket" "exports" {
  bucket = "${var.project_name}-exports"
}

resource "aws_cognito_user_pool" "users" {
  name = "${var.project_name}-users"
  auto_verified_attributes = ["email"]
  username_attributes      = ["email"]
}

resource "aws_cognito_user_pool_client" "web" {
  name         = "${var.project_name}-web"
  user_pool_id = aws_cognito_user_pool.users.id
  generate_secret = false
  explicit_auth_flows = [
    "ALLOW_USER_PASSWORD_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
    "ALLOW_USER_SRP_AUTH"
  ]
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.users.id
}

output "cognito_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "buckets" {
  value = {
    uploads = aws_s3_bucket.uploads.bucket
    frames  = aws_s3_bucket.frames.bucket
    videos  = aws_s3_bucket.videos.bucket
    exports = aws_s3_bucket.exports.bucket
  }
}
