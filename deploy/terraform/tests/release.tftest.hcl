mock_provider "helm" {}

variables {
  namespace    = "ai-trust-staging"
  environment  = "staging"
  context      = "test"
  issuer       = "https://identity.example.invalid/"
  image_digest = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}

run "staging_release" {
  command = plan
  assert {
    condition     = helm_release.api.atomic && helm_release.api.namespace == var.namespace
    error_message = "The release must use atomic updates in the selected namespace."
  }
  assert {
    condition     = yamldecode(helm_release.api.values[0]).autoscaling.enabled && yamldecode(helm_release.api.values[1]).image.digest == var.image_digest
    error_message = "Staging must select the HPA profile and the reviewed digest."
  }
}

run "production_release" {
  command = plan
  variables {
    environment = "production"
    namespace   = "ai-trust-production"
  }
  assert {
    condition     = yamldecode(helm_release.api.values[0]).runtimeClaim == "ai-trust-runtime"
    error_message = "Production requires a persistent runtime."
  }
}

run "reject_mutable_image" {
  command = plan
  variables {
    image_digest = "latest"
  }
  expect_failures = [var.image_digest]
}
