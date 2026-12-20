terraform {
  required_version = ">= 1.6, < 2.0"
  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "2.17.0"
    }
  }
}

variable "kubeconfig" {
  type    = string
  default = "~/.kube/config"
}

variable "context" {
  type = string
}

variable "namespace" {
  type = string
}

variable "environment" {
  type = string
  validation {
    condition     = contains(["development", "staging", "production"], var.environment)
    error_message = "Choose development, staging or production."
  }
}

variable "image_digest" {
  type = string
  validation {
    condition     = can(regex("^sha256:[0-9a-f]{64}$", var.image_digest))
    error_message = "Set an immutable image digest."
  }
}

variable "issuer" {
  type    = string
  default = ""
}

variable "pull_secret" {
  type    = string
  default = ""
}

provider "helm" {
  kubernetes {
    config_path    = pathexpand(var.kubeconfig)
    config_context = var.context
  }
}

locals {
  chart = "${path.module}/../chart"
  profile = var.environment == "development" ? [] : [
    file("${local.chart}/${var.environment}.yaml")
  ]
  overrides = {
    image            = { digest = var.image_digest }
    security         = { issuer = var.issuer }
    imagePullSecrets = var.pull_secret == "" ? [] : [{ name = var.pull_secret }]
    chartHash        = sha256(join("", [for f in sort(tolist(fileset(local.chart, "**"))) : filesha256("${local.chart}/${f}")]))
  }
}

resource "helm_release" "api" {
  name            = "ai-trust"
  namespace       = var.namespace
  chart           = local.chart
  values          = concat(local.profile, [yamlencode(local.overrides)])
  atomic          = true
  cleanup_on_fail = true
  timeout         = 300
  max_history     = 10
}
