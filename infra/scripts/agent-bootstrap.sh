#!/bin/bash
# Installs the CLIs the pipelines need on the self-hosted VMSS agents.
# For a hardened setup, bake these into a custom image (Packer / Azure Image Builder) instead.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y ca-certificates curl gnupg lsb-release jq unzip git

# Azure CLI (Microsoft's apt repo)
curl -sL https://aka.ms/InstallAzureCLIDeb | bash

# kubectl + kubelogin (needed because AKS local accounts are disabled / Entra auth only)
az aks install-cli --install-location /usr/local/bin/kubectl --kubelogin-install-location /usr/local/bin/kubelogin

# Helm
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# Trivy (image / IaC scanning)
curl -fsSL https://aquasecurity.github.io/trivy-repo/deb/public.key | gpg --dearmor -o /usr/share/keyrings/trivy.gpg
echo "deb [signed-by=/usr/share/keyrings/trivy.gpg] https://aquasecurity.github.io/trivy-repo/deb $(lsb_release -sc) main" > /etc/apt/sources.list.d/trivy.list
apt-get update && apt-get install -y trivy

# Bicep (for what-if / lint steps)
az bicep install
