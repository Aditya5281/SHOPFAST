# ShopFast – Terraform (Azure)

Creates the same Azure environment as the Python tool in [`../infra`](../infra) (private AKS, ACR, Key Vault,
Cosmos DB for MongoDB, App Gateway WAF_v2, monitoring, workload identity, alerts, VNet build agents).
Use **one or the other** per environment – both generate identical resource names, so they would collide.

```
terraform/
├── versions.tf  providers.tf  backend.tf  variables.tf  locals.tf  main.tf  outputs.tf   # root module
├── environments/{dev,prod}.tfvars          # per-environment, non-secret values
├── backends/*.tfbackend.example            # remote state settings per environment
├── scripts/bootstrap-state.sh              # one-time: state storage account
├── scripts/agent-bootstrap.sh              # installs az/kubectl/helm/trivy on the build agents
└── modules/
    network  monitoring  registry  keyvault  cosmos  appgw  aks  identity  alerts  agents  private_endpoint
```

Dependency order: `network, monitoring` → `registry, keyvault→cosmos, appgw` → `aks` → `identity, alerts, agents`.

## Prerequisites
Terraform ≥ 1.9, Azure CLI (`az login`), an account with **Contributor + User Access Administrator** on the
subscription (role assignments are created), and the providers registered once per subscription:
```bash
for ns in Microsoft.ContainerService Microsoft.Network Microsoft.DocumentDB Microsoft.KeyVault \
          Microsoft.ContainerRegistry Microsoft.OperationalInsights Microsoft.Monitor Microsoft.Dashboard \
          Microsoft.AlertsManagement Microsoft.Insights Microsoft.ManagedIdentity Microsoft.Compute; do
  az provider register -n $ns
done
```

## Deploy
```bash
cd terraform

# 1. one-time: remote state (prints the values for the backend file)
./scripts/bootstrap-state.sh eastus2
cp backends/prod.tfbackend.example backends/prod.tfbackend     # fill in storage_account_name

# 2. tenant-specific values come from the environment, never from git
export TF_VAR_aks_admin_group_object_id=$(az ad group show -g shopfast-aks-admins --query id -o tsv)
export TF_VAR_agent_ssh_public_key="$(cat ~/.ssh/id_ed25519.pub)"

# 3. init / plan / apply (one state per environment)
terraform init -backend-config=backends/prod.tfbackend
terraform plan  -var-file=environments/prod.tfvars -out=prod.tfplan
terraform apply prod.tfplan
terraform output          # values for the pipeline variable groups and the Helm chart
```
To switch environment: `terraform init -reconfigure -backend-config=backends/dev.tfbackend` and use `dev.tfvars`.
First apply takes ~30–45 min (AKS, App Gateway, Cosmos).

## Design notes
* **State contains secrets** (generated JWT/internal-API/admin secrets and Cosmos connection strings are written to
  Key Vault from Terraform). The state account has shared keys disabled, Entra-only access, versioning and soft delete:
  grant `Storage Blob Data Contributor` only to people/pipelines that run Terraform.
* **Key Vault secrets use `azapi`** (ARM control plane), because the vault has no public data plane and
  `azurerm_key_vault_secret` would fail outside the VNet.
* **App Gateway**: AGIC owns listeners/backends/rules at runtime, so those blocks are in `ignore_changes`.
* **Node counts** are owned by the cluster autoscaler (`ignore_changes`); VMSS capacity is owned by Azure DevOps.
* `aks_os_disk_type = "Managed"` is set for dev because `Standard_D2ds_v5` cannot host a 100 GB ephemeral OS disk.
* Rotate a generated secret: `terraform apply -replace='module.keyvault.random_password.jwt_secret'`.
* `terraform destroy` will stop at the Key Vault: purge protection keeps it soft-deleted for 90 days.

## Before the first real run
This code was written against azurerm 4.x / azapi 2.x but **has not been validated with `terraform validate`
or applied to a subscription**. Run `terraform fmt -recursive && terraform init && terraform validate`, review the
plan, and expect small argument-name fixes on the first run. Commit the generated `.terraform.lock.hcl`.
