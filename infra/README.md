# ShopFast deployment tool (Python + Azure SDK)

Creates every Azure resource for the AKS production setup and deploys the app. It replaces the earlier Bicep files
(removed). Each resource is created with an idempotent ARM `PUT` through
`azure-mgmt-resource`, so re-running converges the environment instead of failing.

## Install
```bash
cd infra
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
az login                                               # DefaultAzureCredential picks this up
```
Python 3.9+. For the `app` command you also need `az`, `kubectl`, `kubelogin`, `helm` and `trivy` on PATH
(the VNet build agents already have them).

## Configure
Copy `config/prod.example.json` to `config/prod.json`. Values like `${AKS_ADMIN_GROUP_OBJECT_ID}` are read from
environment variables, so nothing sensitive has to be committed:
```bash
export AKS_ADMIN_GROUP_OBJECT_ID=$(az ad group show -g shopfast-aks-admins --query id -o tsv)
export AGENT_SSH_PUBLIC_KEY="$(cat ~/.ssh/id_ed25519.pub)"
```
Any value can be overridden on the command line: `--set location=westeurope --set aks_user_max_count=12`.

## Commands
```bash
python deploy.py infra   --config config/prod.json --dry-run   # review the plan: no login, no changes
python deploy.py infra   --config config/prod.json             # create/update everything (~30-45 min first time)
python deploy.py infra   --config config/prod.json --only aks identity   # re-run selected stages
python deploy.py secrets --config config/prod.json             # create jwt/internal-api/admin secrets if missing
python deploy.py outputs --config config/prod.json             # values for the pipeline variable groups
python deploy.py app     --config config/prod.json --image-tag 42      # ACR build, Trivy gate, helm --atomic
python deploy.py all     --config config/prod.json --image-tag 42      # infra + app
python deploy.py destroy --config config/prod.json --yes       # delete the resource group
```
Stages (`--only`): `network monitoring registry keyvault(+cosmos) gateway aks identity alerts agents secrets`.
Independent stages run in parallel; use `--sequential` for easier-to-read logs.

## Layout
| File | Purpose |
|---|---|
| `deploy.py` | CLI entry point |
| `shopfast_deploy/config.py` | Settings, validation, deterministic resource names |
| `shopfast_deploy/arm.py` | Idempotent ARM client (PUT/GET, role assignments, diagnostics, dry-run) |
| `shopfast_deploy/network.py … agents.py` | One module per area (network, monitoring, registry, keyvault, cosmos, appgw, aks, identity, alerts, agents) |
| `shopfast_deploy/secrets_bootstrap.py` | Creates app secrets in Key Vault if missing (never overwrites, never prints them) |
| `shopfast_deploy/app.py` | `az acr build`, Trivy scan, Helm deploy, smoke test |
| `tests/` | Offline tests (`python -m unittest discover -s tests`) |

## Notes
* Private resources (AKS API, ACR, Key Vault) are reached through the ARM control plane for `infra`/`secrets`, so those
  commands work from anywhere. The `app` command needs network access to the private AKS API and ACR: run it from the
  VNet agents or a jump host.
* The tool never prints or stores secret values. Cosmos connection strings go straight from the Azure API into Key Vault.
* Tested offline (dry-run + unit tests). It has not been run against a live subscription: expect to fix small
  API-shape issues on the first real run and re-run (it is idempotent).
