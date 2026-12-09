#!/usr/bin/env bash
# One-time setup of the Terraform remote state storage (shared by dev and prod; one blob per environment).
# Safe to re-run. Usage: scripts/bootstrap-state.sh [location]
set -euo pipefail

LOCATION="${1:-eastus2}"
RG="rg-shopfast-tfstate"
SUB_ID="$(az account show --query id -o tsv)"
SUFFIX="$(printf '%s' "$SUB_ID/shopfast-tfstate" | sha1sum | cut -c1-6)"
SA="stshopfasttfstate${SUFFIX}"
CONTAINER="tfstate"

az group create -n "$RG" -l "$LOCATION" -o none

if ! az storage account show -g "$RG" -n "$SA" -o none 2>/dev/null; then
  az storage account create -g "$RG" -n "$SA" -l "$LOCATION" \
    --sku Standard_ZRS --kind StorageV2 \
    --min-tls-version TLS1_2 \
    --allow-blob-public-access false \
    --allow-shared-key-access false \
    -o none
fi

# State holds generated secrets: keep history (versioning) and protect against accidental deletes.
az storage account blob-service-properties update -g "$RG" --account-name "$SA" \
  --enable-versioning true \
  --enable-delete-retention true --delete-retention-days 30 \
  --enable-container-delete-retention true --container-delete-retention-days 30 \
  -o none

# The current user needs data-plane access (shared keys are disabled).
ME="$(az ad signed-in-user show --query id -o tsv)"
az role assignment create --assignee-object-id "$ME" --assignee-principal-type User \
  --role "Storage Blob Data Contributor" \
  --scope "$(az storage account show -g "$RG" -n "$SA" --query id -o tsv)" -o none || true

az storage container create --account-name "$SA" --name "$CONTAINER" --auth-mode login -o none

cat <<EOF

Terraform state storage is ready. Put this in backends/<env>.tfbackend:

resource_group_name  = "$RG"
storage_account_name = "$SA"
container_name       = "$CONTAINER"
key                  = "shopfast-<env>.tfstate"
use_azuread_auth     = true
EOF
