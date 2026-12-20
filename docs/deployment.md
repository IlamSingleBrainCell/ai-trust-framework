# V1.7 deployment and rollback

The [delivery workflow](../.github/workflows/delivery.yml) tests the API image and chart. It never applies changes to your cluster. Use an existing Kubernetes cluster with one release owner per namespace. Choose Helm, Terraform or Argo CD. See [enterprise deployment](enterprise.md) for PostgreSQL-backed replicas. Keep credentials and evidence out of Git and Terraform state.

## Try the image

```sh
export AI_API_TOKEN="$(openssl rand -hex 24)"
docker compose up --build -d
curl -fsS http://127.0.0.1:8080/readyz
curl -fsS -H "Authorization: Bearer $AI_API_TOKEN" \
  -d '{"question":"shipping"}' http://127.0.0.1:8080/v1/ask
docker compose down
```

The multi-stage image installs the API with enterprise and operations extras. It runs as UID and GID 10001. It includes sample knowledge and the local support plan. Add other reviewed dependencies or data in a derived image when needed. The default application and container configurations are demos. The container does not include the Trust Centre UI or all optional database and agent SDKs.

| Route | Check | Failure behavior |
| --- | --- | --- |
| GET /livez | HTTP process responds | Kubernetes can restart an unresponsive container |
| GET /readyz | Local source exists and is nonempty, audit location is writable, infrastructure preflight passes | Returns 503 and readiness removes the pod from service |
| POST /v1/ask | Authenticated application request | Missing or invalid credentials return 401 |

Probes expose minimal status, consume no model budget and never contact a model provider. They cannot establish remote dependency health or answer quality. The threaded HTTP listener keeps probes responsive during an engine call. The engine serializes model work. Use a trusted gateway for TLS, rate limits, connection limits and network isolation. Keep the ClusterIP service internal.

## Delivery evidence and image promotion

1. Review the exact commit, tests and [AI Trust Centre release evidence](centre.md). Apply your evidence policy in a protected release process. The delivery workflow checks CI status. It does not independently validate human approvals or run your private evaluation suite.
2. Review the image-evidence artifact. Syft produces an SPDX JSON inventory and Trivy reports dependencies. Missing inventories, missing OS analysis and fixable critical findings block publication. Other findings require review. Artifacts expire after 14 days. Archive them with the release. Dependabot checks supported dependency manifests weekly.
3. Configure the GitHub release environment with required reviewers and main-only access. Provision an encrypted Cosign key pair outside the repository. Store COSIGN_PRIVATE_KEY, COSIGN_PASSWORD and COSIGN_PUBLIC_KEY in that environment. Retain the trusted public key independently. Confirm GHCR package visibility, access and Actions permissions before publishing.
4. Run Delivery checks manually on main with the complete reviewed commit SHA as approved_revision. Only a matching dispatch can publish. The job loads the same image tested in that run, checks the main framework workflow, pushes the commit tag, signs the resulting digest and verifies the signature. A failed signing step may leave an unsigned registry object. Promote only a successfully verified digest. A new build of the same commit can differ as the base image and dependencies change.
5. Verify the digest independently before deployment. This workflow uses private key signatures without a public transparency log. The chart enforces the digest format. An admission policy is needed to enforce signatures at cluster level.

```sh
export IMAGE=ghcr.io/ilamsinglebraincell/ai-trust-framework
# DIGEST includes the sha256 prefix from the verified workflow summary.
cosign verify --key cosign.pub --insecure-ignore-tlog "$IMAGE@$DIGEST"
```

## Helm environments

| Profile | Access | Runtime storage and scaling |
| --- | --- | --- |
| [Development](../deploy/chart/values.yaml) | AI_API_TOKEN in ai-trust-api | One ephemeral worker by default |
| [Staging](../deploy/chart/staging.yaml) | JWT with AITRUST_PUBLIC_KEY in ai-trust-staging | Two to five stateless replicas with CPU HPA |
| [Production](../deploy/chart/production.yaml) | JWT with AITRUST_PUBLIC_KEY in ai-trust-production | One worker, pre-existing ai-trust-runtime PVC, Recreate upgrades |

Create the namespace, pull secret and named application Secret in advance. Use an external secret controller or provision secrets through a trusted channel. The chart imports the entire named application Secret as environment variables. Restrict it to that application. Configure the [issuer, audience, roles and tenant claims](security.md) for each environment. Roll the deployment after a secret rotation.

The production PVC must be writable by group 10001. Back up the volume before changes. A single-worker upgrade incurs downtime. The chart rejects multiple workers or HPA with persistent local state. Staging requires the Kubernetes metrics API and keeps audit data only until the pod is replaced. Export audit evidence separately. Request counters and anomaly windows are per worker. Before real traffic, review the default 100-request process budget, sample knowledge and remote-call restrictions. The optional extraConfig string accepts additional nonsecret TOML sections only on a persistent worker. Configure managed routes and [daily spend controls](operations.md) together.

Example for an existing staging namespace with a pull secret called ghcr-pull, a verified DIGEST and a trusted HTTPS ISSUER:

```sh
helm upgrade --install ai-trust deploy/chart -n ai-trust-staging \
  -f deploy/chart/staging.yaml --set-string image.digest="$DIGEST" \
  --set-string security.issuer="$ISSUER" --set-string 'imagePullSecrets[0].name=ghcr-pull' \
  --atomic --wait --timeout 5m
kubectl rollout status deployment/ai-trust -n ai-trust-staging
helm history ai-trust -n ai-trust-staging
```

For Helm-owned releases, choose a reviewed revision from history and use `helm rollback ai-trust "$REVISION" -n ai-trust-staging --wait --timeout 5m`. Verify authenticated service responses after recovery. Rollback changes the workload and configuration. It does not restore data, credentials or external side effects.

## Terraform alternative

The [Terraform root](../deploy/terraform) manages a Helm release on an existing cluster. It does not provision cloud resources. Use a dedicated state backend and credentials per environment. Start from the [example inputs](../deploy/terraform/example.tfvars.example) and supply your own cluster context and digest. Review the generated dependency lock file and commit it according to your team's provider policy.

```sh
cd deploy/terraform
cp example.tfvars.example local.tfvars
# Edit local.tfvars before planning.
terraform init
terraform validate
terraform test
terraform plan -var-file=local.tfvars -out=review.tfplan
terraform apply review.tfplan
```

To roll back, restore the previous reviewed chart and input digest and apply a fresh reviewed plan. Avoid out-of-band Helm changes to Terraform-owned releases.

## Argo CD alternative

Register the private repository using read-only credentials in Argo CD. Review the restricted [AppProject](../deploy/argocd/project.yaml) and [Application](../deploy/argocd/application.yaml). Copy the templates into your deployment repository and replace the revision, digest, issuer, destination and secret names. Install the project before the application. Sync is manual. Review the diff and signature before syncing. Revert the deployment commit and sync again for rollback. CI validates these objects against the Argo CD schemas in a disposable cluster without starting reconciliation.
