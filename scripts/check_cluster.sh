#!/usr/bin/env bash
set -euo pipefail
chart=deploy/chart
[[ "$(kubectl config current-context)" == kind-aitrust-ci ]] || exit 2
kind load docker-image aitrust:ci --name aitrust-ci
token="$(openssl rand -hex 24)"
kubectl create secret generic ai-trust-api --from-literal=AI_API_TOKEN="$token"
trap 'kubectl get pods; kubectl get events --sort-by=.metadata.creationTimestamp | tail -20; kubectl logs deployment/ai-trust || true' ERR
digest="sha256:$(printf 'a%.0s' {1..64})"
helm lint --strict "$chart"
for profile in staging production enterprise; do
  helm template ai-trust "$chart" -f "$chart/$profile.yaml" --set-string image.digest="$digest" \
    --set-string security.issuer=https://identity.example.invalid/ | kubectl apply --dry-run=server -f -
done
if helm template ci "$chart" --set runtimeClaim=test,autoscaling.enabled=true >/dev/null 2>&1; then
  echo "Stateful HPA should be rejected"; exit 1
fi
if helm template ci "$chart" -f "$chart/staging.yaml" >/dev/null 2>&1; then
  echo "Missing digest should be rejected"; exit 1
fi
helm install ai-trust "$chart" --set image.repository=aitrust,image.tag=ci,image.pullPolicy=Never --wait --timeout 120s
smoke() {
  kubectl port-forward service/ai-trust 18080:8080 >/dev/null &
  local pid=$!
  curl --retry 10 --retry-all-errors --retry-delay 1 -fsS http://127.0.0.1:18080/readyz
  [[ "$(curl -s -o /dev/null -w '%{http_code}' -d '{}' http://127.0.0.1:18080/v1/ask)" == 401 ]]
  curl -fsS -H "Authorization: Bearer $token" -d '{"question":"shipping"}' http://127.0.0.1:18080/v1/ask | grep -q 'three business days'
  kill "$pid"
  wait "$pid" || true
}
smoke
helm upgrade ai-trust "$chart" --reuse-values --set tenant=revision2 --wait --timeout 120s
kubectl get configmap ai-trust-config -o yaml | grep -q revision2
helm rollback ai-trust 1 --wait --timeout 120s
kubectl get configmap ai-trust-config -o yaml | grep -q demo
smoke
# Validate the GitOps resources without installing a controller or syncing.
crds=https://raw.githubusercontent.com/argoproj/argo-cd/8d0dde1388a92ca4dc0daacec5707f4378b9d06a/manifests/crds
kubectl create namespace argocd
for crd in application appproject; do
  curl -fsS --retry 3 "$crds/$crd-crd.yaml" | kubectl apply --server-side -f -
done
kubectl wait --for=condition=Established --timeout=60s crd/applications.argoproj.io crd/appprojects.argoproj.io
kubectl apply --dry-run=server -f deploy/argocd
