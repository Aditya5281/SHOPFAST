# ShopFast on Azure – production deployment guide (AKS + Helm + Azure DevOps)

Everything here is infrastructure-as-code in this repo:

| Path | What it is |
|---|---|
| `infra/` | **Python (Azure SDK) deployment tool**: creates all Azure resources (network, AKS, ACR, Key Vault, Cosmos DB, App Gateway WAF, monitoring, build agents) and deploys the app. See `infra/README.md`. |
| `helm/shopfast/` | Helm chart: the 4 workloads, secrets wiring, HPA, PDB, network policies, ingress, Prometheus scrape config |
| `pipelines/azure-pipelines.yml` | App CI/CD: test → (dev) build, scan, deploy → (prod, approval) build, scan, deploy |
| `pipelines/infra.yml` | Infra CI/CD: tests + dry-run plan → approval → `deploy.py infra` |

> **Status:** this was written without access to an Azure subscription, so it has **not** been deployed end to end. See [Known caveats](#7-known-caveats--things-to-verify) before relying on it for production, and expect to fix small things on the first run (that is normal for a first IaC deployment).

---

## 1. Architecture

```
                         Internet
                            │ HTTPS
                  ┌─────────▼──────────┐
                  │ Application Gateway │  WAF_v2 (OWASP 3.2 + bot rules, Prevention), zone redundant, autoscale
                  │   public IP + TLS   │  managed by the AGIC add-on
                  └─────────┬──────────┘
 VNet 10.10.0.0/16          │ (snet-appgw 10.10.4.0/24)
 ┌──────────────────────────▼──────────────────────────────────────────────┐
 │ PRIVATE AKS (snet-aks 10.10.0.0/22) – 3 zones, Entra-only auth, Calico    │
 │                                                                          │
 │  namespace shopfast  (Pod Security "restricted", default-deny netpol)    │
 │   frontend (nginx) ──► user-service    ──┐                               │
 │       │            ├─► product-service ◄─┼── order-service               │
 │       │            └─► order-service   ──┤   (/internal/* via API key)   │
 │       └ only pod exposed via ingress     │                               │
 └───────────────────────────────┬──────────┼───────────────────────────────┘
                                 │ Workload Identity (no secrets in pods)
   NAT gateway (static egress IP)│          │ private endpoints (snet-pe 10.10.5.0/24)
                                 ▼          ▼
               ┌────────────┐ ┌────────────┐ ┌──────────────────────┐
               │ Key Vault   │ │    ACR      │ │ Cosmos DB for MongoDB │
               │ (RBAC, PE)  │ │ Premium, PE │ │ zone-redundant, PE    │
               └────────────┘ └────────────┘ └──────────────────────┘

 snet-agents 10.10.6.0/24: Azure DevOps VMSS agents (reach the private AKS/ACR/KV)
 Monitoring: Log Analytics + Container Insights, Managed Prometheus + Managed Grafana, alerts → action group
```

Key design decisions:

* **Only the frontend is exposed.** Its nginx proxies `/api/auth|products|orders` to the services; `/internal/*` is never routed, matching the README.
* **Everything stateful is private** (Key Vault, ACR, Cosmos DB use private endpoints; public network access disabled). The AKS API server is private too, so pipelines run on VNet-joined agents.
* **No secrets in git, images, pipelines or pods' identities.** Cosmos connection strings are written to Key Vault by the deployment tool; app secrets are generated into Key Vault by it too; pods read them via the Key Vault CSI driver using Entra Workload Identity.

---

## 2. Azure resources created

### Networking
| Resource | Why / prod-grade settings |
|---|---|
| Virtual network + 4 subnets (`snet-aks`, `snet-appgw`, `snet-pe`, `snet-agents`) | Segmentation; CIDRs are settings in `infra/shopfast_deploy/config.py` |
| NSGs (App Gateway, private endpoints) | App Gateway gets only the required inbound rules; the PE subnet only accepts 443/10255 from AKS + agents, denies the rest |
| NAT Gateway + static public IP | Predictable outbound IP for nodes and agents (allow-listing, no SNAT exhaustion) |
| Application Gateway **WAF_v2** + public IP + WAF policy | Single public entry; zone redundant, autoscale 2–10, TLS 1.2+, OWASP 3.2 + bot manager in **Prevention** mode |
| 3 Private DNS zones (`vaultcore`, `azurecr.io`, `mongo.cosmos`) | Name resolution of private endpoints inside the VNet |
| 3 Private endpoints (Key Vault, ACR, Cosmos DB) | No public exposure of data/secret/registry planes |

### Compute / platform
| Resource | Settings |
|---|---|
| **AKS** (Standard tier SLA) | Private cluster; Entra ID + Azure RBAC, **local accounts disabled**; Azure CNI + **Calico** network policy; **NAT-gateway outbound**; 3 availability zones; system pool (3–5, tainted `CriticalAddonsOnly`) + `apps` pool (autoscaling); Azure Linux; ephemeral OS disks; auto-upgrade `patch` + `NodeImage`; image cleaner; Workload Identity + OIDC issuer; Azure Policy add-on; **Defender for Containers**; Key Vault CSI driver with 2-min secret rotation; AGIC add-on |
| **Azure Container Registry** (Premium) | Admin user off, public access off (private endpoint), zone redundant, untagged-manifest retention, kubelet identity has only `AcrPull` |
| Azure DevOps **VMSS agents** (optional) | VNet-joined Ubuntu agents with az, kubectl, kubelogin, helm, trivy |

### Data & secrets
| Resource | Settings |
|---|---|
| **Cosmos DB for MongoDB** (RU, API 7.0) | Zone redundant, automatic failover, optional secondary region, **continuous backup (7-day PITR)**, TLS 1.2, public access off, **autoscale throughput per database**, 3 databases (`shopfast_users/_products/_orders`) with collections and **indexes pre-created** (unique `email`, `sku`; `createdAt` for sorting – Cosmos requires an index on every sorted field) |
| **Key Vault** | RBAC authorization, soft delete 90 days, **purge protection**, public access off. Holds `mongodb-uri-users/products/orders` (written by `deploy.py infra`), `jwt-secret`, `internal-api-key`, `admin-email`, `admin-password` (created once by `deploy.py secrets`, also part of `infra`) |
| **User-assigned managed identity** | Federated to the 4 Kubernetes service accounts; only role: *Key Vault Secrets User* |

### Monitoring & security operations
| Resource | Purpose |
|---|---|
| Log Analytics workspace (90-day retention) | Central logs: Container Insights (ContainerLogV2), AKS control plane (audit-admin, apiserver…), App Gateway/WAF, Key Vault audit, Cosmos requests, ACR |
| Azure Monitor workspace + DCE + DCRs | **Managed Prometheus** (cluster, kube-state-metrics, and the services' `/metrics` through the chart's `PodMonitor`) |
| Azure Managed Grafana | Dashboards over Prometheus + Log Analytics (Entra sign-in) |
| Action group (email) | Alert delivery – add Teams/PagerDuty/SMS receivers as needed |
| Alerts | Prometheus: pod crash-looping, replicas unavailable, memory near limit, node not ready, HPA maxed out. Metrics: Cosmos RU > 80 %, Cosmos 429s, App Gateway unhealthy hosts, App Gateway 5xx |
| Defender for Containers, Azure Policy | Runtime threat detection, image/registry findings, policy compliance (Azure policy add-on) |

---

## 3. Prerequisites

* An Azure subscription where you can be **Owner** (the deployment creates role assignments), and an Azure DevOps organisation/project.
* Local tools: Python 3.9+, Azure CLI ≥ 2.60, Git. For the `app` command also `kubectl`, `kubelogin`, `helm`, `trivy` (the VNet build agents have them).
* An **Entra ID security group** for cluster admins (the people who may run `kubectl`).
* An SSH key for the agent VMs: `ssh-keygen -t ed25519 -f agent_key` (use the `.pub` content).
* A DNS name for the site and a TLS certificate (can be added later; the site works over HTTP/IP first).

---

## 4. Step-by-step

### Step 1 – Prepare the subscription
```bash
az login
az account set --subscription "<subscription-id>"

# Register resource providers (once per subscription)
for p in Microsoft.ContainerService Microsoft.Compute Microsoft.Network Microsoft.DocumentDB \
         Microsoft.KeyVault Microsoft.ContainerRegistry Microsoft.OperationalInsights Microsoft.Insights \
         Microsoft.Monitor Microsoft.Dashboard Microsoft.AlertsManagement Microsoft.ManagedIdentity \
         Microsoft.PolicyInsights Microsoft.Security Microsoft.Authorization; do
  az provider register --namespace $p
done

# Entra group for cluster admins
az ad group create --display-name shopfast-aks-admins --mail-nickname shopfast-aks-admins
az ad group member add --group shopfast-aks-admins --member-id $(az ad signed-in-user show --query id -o tsv)
az ad group show --group shopfast-aks-admins --query id -o tsv     # -> aksAdminGroupObjectId
```

### Step 2 – Configure and deploy the infrastructure with the Python tool (first time, from your laptop)
```bash
cd infra
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scriptsctivate
pip install -r requirements.txt
az login && az account set --subscription "<subscription-id>"

cp config/prod.example.json config/prod.json            # edit location, alert_email, sizes, throughput ...
export AKS_ADMIN_GROUP_OBJECT_ID=$(az ad group show -g shopfast-aks-admins --query id -o tsv)
export AGENT_SSH_PUBLIC_KEY="$(cat ~/.ssh/id_ed25519.pub)"

python -m unittest discover -s tests                     # offline tests
python deploy.py infra --config config/prod.json --dry-run   # review the plan (no changes, no login needed)
python deploy.py infra --config config/prod.json             # create everything; saves infra/.out/prod.json
```
The tool is idempotent: if a step fails (quota, name clash, transient error) fix the cause and run the same command again,
or re-run only some stages: `--only aks identity alerts`. Expect 30–45 minutes the first time (AKS, App Gateway and Cosmos DB are slow).
It ends by printing the values you need later: `resource_group, acr_name, acr_login_server, aks_name, key_vault_name,
workload_identity_client_id, tenant_id, app_gateway_public_ip, agent_scale_set` (also: `python deploy.py outputs --config config/prod.json`).

Give yourself access to Key Vault for troubleshooting (optional):
```bash
az role assignment create --assignee <you> --role "Key Vault Secrets Officer" \
  --scope $(az keyvault show -n <keyVaultName> --query id -o tsv)
```

### Step 3 – Create the Azure DevOps agent pool (VNet-joined)
1. Azure DevOps → **Project settings → Pipelines → Agent pools → Add pool**.
2. *Pool type*: **Azure virtual machine scale set**; pick the subscription and the scale set `vmss-agents-shopfast-prod`.
3. Name it exactly **`shopfast-agents`**; *max agents* e.g. 4, *standby agents* 1, *delete VM after each use* enabled.
4. Authorize the pool for the project/pipelines.

### Step 4 – Azure DevOps project setup
1. Push this repo to Azure Repos (or connect GitHub).
2. **Service connections** (Project settings → Service connections → New → Azure Resource Manager →
   **Workload identity federation (automatic)**, scope: subscription). Create `sc-shopfast-prod` (and `sc-shopfast-dev` if you
   deploy a dev environment). No client secret is stored.
3. Grant each connection's service principal what the pipelines need (find its object id on the connection's *Manage* page):
   ```bash
   SP=<service-principal-object-id>
   SUB=/subscriptions/<subscription-id>
   # Infra pipeline: create resources AND role assignments (high privilege -> consider a separate "infra" connection)
   az role assignment create --assignee-object-id $SP --assignee-principal-type ServicePrincipal --role Contributor --scope $SUB
   az role assignment create --assignee-object-id $SP --assignee-principal-type ServicePrincipal --role "User Access Administrator" --scope $SUB

   # App pipeline, after the infra exists (least privilege; scope to the resource group / resources)
   RG=/subscriptions/<id>/resourceGroups/rg-shopfast-prod
   az role assignment create --assignee-object-id $SP --assignee-principal-type ServicePrincipal \
      --role "Container Registry Tasks Contributor" --scope $RG/providers/Microsoft.ContainerRegistry/registries/<acrName>
   az role assignment create ... --role "Azure Kubernetes Service Cluster User Role" --scope <aks-id>
   az role assignment create ... --role "Azure Kubernetes Service RBAC Cluster Admin"  --scope <aks-id>   # or narrower, per namespace
   az role assignment create ... --role "Key Vault Secrets Officer" --scope <key-vault-id>                 # only for bootstrap
   ```
4. **Variable groups** (Pipelines → Library):

   | Group | Variable | Value (from deployment outputs) |
   |---|---|---|
   | `shopfast-infra` | `aksAdminGroupObjectId`, `alertEmail`, `location`, `agentSshPublicKey` | your values |
   | `shopfast-prod` | `aksName`, `aksResourceGroup`, `acrName`, `acrLoginServer`, `keyVaultName`, `tenantId`, `workloadIdentityClientId` | outputs |
   | `shopfast-prod` (optional) | `appHost` (e.g. `shop.example.com`), `tlsCertName`, `smokeTestUrl` (`http://<appGatewayPublicIp>` or `https://<host>`) | later |
   | `shopfast-dev` | same keys as prod, from the dev deployment | optional |

5. **Environments** (Pipelines → Environments): create `shopfast-prod`, `shopfast-dev`, `shopfast-infra-prod`.
   On `shopfast-prod` and `shopfast-infra-prod` add **Approvals and checks** → *Approvals* (required reviewers; block self-approval),
   optionally *Business hours*.
6. **Pipelines → New pipeline → Existing YAML**: create two pipelines from `pipelines/azure-pipelines.yml` (app) and
   `pipelines/infra.yml` (infra). Protect `main` with a branch policy (PR required, build validation = the app pipeline's CI stage).

### Step 5 – Application secrets in Key Vault
Already done by `deploy.py infra` (stage `secrets`), and safe to re-run on its own: `python deploy.py secrets --config config/prod.json`.
The Cosmos connection strings are written by the `cosmos` stage. `jwt-secret`, `internal-api-key`, `admin-email`, `admin-password`
are generated locally and created only if missing (never overwritten, never printed). They are written through the ARM control plane,
so this works from anywhere even though the vault is private.

Read the generated admin password once to log in (Portal → Key Vault → Secrets → `admin-password`, or from a VNet host:
`az keyvault secret show --vault-name <kv> --name admin-password --query value -o tsv`), then change it in the app.

### Step 6 – First application deployment
Run the **app pipeline** on `main`: CI (tests, `helm lint`) → **Dev** (if enabled) → **Prod** (waits for approval) →
`az acr build` of the 4 images → Trivy scan (fails on fixable HIGH/CRITICAL) → `helm upgrade --install --atomic` → rollout check → smoke test.

Manual equivalent (from an agent/jump host; replace values):
```bash
az aks get-credentials -g rg-shopfast-prod -n aks-shopfast-prod && kubelogin convert-kubeconfig -l azurecli
kubectl create namespace shopfast
kubectl label namespace shopfast pod-security.kubernetes.io/enforce=restricted --overwrite
helm upgrade --install shopfast helm/shopfast -n shopfast -f helm/shopfast/values-prod.yaml \
  --set global.imageRegistry=<acrLoginServer> --set global.imageTag=<tag> \
  --set global.keyVaultName=<kv> --set global.tenantId=<tenant> --set global.workloadIdentityClientId=<clientId> \
  --atomic --wait --timeout 10m
```
Because the cluster is private, from your laptop use `az aks command invoke -g <rg> -n <aks> --command "kubectl -n shopfast get pods"`.

### Step 7 – Verify
```bash
kubectl -n shopfast get deploy,hpa,pdb,pods -o wide        # 3+ replicas each, spread over zones
kubectl -n shopfast get secretproviderclass,secret         # <svc>-secrets synced from Key Vault
kubectl -n shopfast get ingress shopfast                   # ADDRESS = App Gateway public IP
curl -i http://<appGatewayPublicIp>/                       # 200, the SPA
curl -s http://<appGatewayPublicIp>/api/products           # {"items":[],...}
curl -i http://<appGatewayPublicIp>/internal/anything      # must NOT reach the services (SPA fallback / 404)
```
Log in at `http://<ip>/` with `admin-email` / `admin-password` from Key Vault, create products, place an order.

### Step 8 – DNS and TLS
1. Create a DNS **A record** `shop.example.com → <appGatewayPublicIp>` (output `appGatewayPublicIp`).
2. Import the certificate into Key Vault as **PEM** (certificate + private key, content type `application/x-pem-file`), e.g.
   `az keyvault certificate import --vault-name <kv> -n shop-tls -f shop-tls.pem` (from a VNet machine).
3. Set `appHost=shop.example.com` and `tlsCertName=shop-tls` in the `shopfast-prod` variable group and re-run the app pipeline.
   The chart then syncs the cert into the `shopfast-tls` secret and AGIC enables HTTPS with an automatic HTTP→HTTPS redirect.
4. Set `CORS_ORIGIN` in `values-prod.yaml` to `https://shop.example.com` if you want to tighten it (the frontend is same-origin, so `*` works too).

---

## 5. Monitoring & operations

**Dashboards:** Azure portal → *Managed Grafana* (`grafanaName` output) → built-in *Kubernetes / Compute Resources* dashboards (Prometheus),
plus *AKS → Insights* for node/pod health. Service metrics from `/metrics` (prom-client) are scraped every 30 s through the chart's `PodMonitor`.

**Useful Log Analytics (KQL) queries**
```kusto
// Application errors (pino JSON logs)
ContainerLogV2 | where PodNamespace == "shopfast" and LogMessage has '"level":50' | order by TimeGenerated desc
// WAF blocks
AzureDiagnostics | where Category == "ApplicationGatewayFirewallLog" and action_s == "Blocked" | summarize count() by ruleId_s
// Cosmos throttling
AzureDiagnostics | where ResourceProvider == "MICROSOFT.DOCUMENTDB" and statusCode_s == "429" | summarize count() by bin(TimeGenerated, 5m)
```

**Day-2 runbook**
| Task | How |
|---|---|
| Roll back a bad release | `--atomic` rolls back automatically on failure; manually: `helm rollback shopfast <revision> -n shopfast` |
| Scale | HPAs scale pods (CPU 70 %); the `apps` pool autoscaler adds nodes up to `aksUserMaxCount`; Cosmos autoscale up to `cosmosMaxThroughputPerDb` RU/s |
| Rotate `jwt-secret` / `internal-api-key` | `az keyvault secret set …` (new version), then `kubectl -n shopfast rollout restart deploy` (env vars are read at pod start; the CSI driver refreshes the synced secret every 2 min). Rotating `jwt-secret` logs everyone out. |
| Rotate Cosmos keys | Regenerate the key in the portal (secondary first), re-run the infra pipeline (it rewrites the Key Vault URIs), then `rollout restart` |
| Kubernetes / node upgrades | Automatic: `patch` channel + weekly NodeImage; PDBs + 3 replicas keep the app up. Set a planned maintenance window on the cluster if required |
| Restore data | Cosmos continuous backup → portal *Point in time restore* to a new account (7 days) |
| Regional DR | Set `cosmosSecondaryLocation`; for full-stack DR run the same tool against a second region behind Front Door / Traffic Manager (not included) |
| Access the cluster | Members of the Entra admin group: `az aks get-credentials` + `kubelogin`, from a VNet host, or `az aks command invoke` |

**Rough cost drivers (largest first):** AKS nodes (6+ × D4ds_v5), Application Gateway WAF_v2 (min 2 units), Cosmos DB (3 databases × autoscale), Defender for Containers, NAT gateway, Premium ACR, Managed Grafana, Log Analytics ingestion, agent VMs. Use the sizes in `config/dev.example.json` for non-prod.

**Tear down:** `az group delete -n rg-shopfast-<env>` (Key Vault and Cosmos have purge/soft-delete protection: Key Vault names stay reserved for 90 days; purge protection prevents purging).

---

## 6. Security controls summary
* Private AKS API, private ACR/Key Vault/Cosmos; no public data-plane endpoints; WAF in front of the only public IP.
* Entra-only cluster auth with Azure RBAC; no local accounts, no kubeconfig secrets, no stored pipeline secrets (workload identity federation).
* Secrets only in Key Vault; pods fetch with Workload Identity (federated, least privilege); rotation supported.
* Pod hardening: non-root, read-only root filesystem, all capabilities dropped, seccomp `RuntimeDefault`, namespace enforced **restricted** Pod Security Standard.
* Network: default-deny NetworkPolicies; explicit allow for gateway→frontend, frontend→services, order→product, services→Cosmos (10255) and DNS only. NSGs on gateway and PE subnets.
* Supply chain: images built in private ACR, Trivy gate before deploy, dependency audit in CI, Defender for Containers, Azure Policy.
* Availability: 3 zones for nodes, App Gateway and Cosmos; ≥ 3 replicas in prod with zone/host spread, PDBs, HPAs, rolling updates with `maxUnavailable: 0`.

---

## 7. Known caveats & things to verify

1. **Not deployed against Azure.** The Python tool is covered by offline unit tests and a dry-run, and its SDK calls were checked against the installed SDK signatures, but the ARM request bodies and add-on behaviour have not been validated against a live subscription. Run `--dry-run`, then the real run, and re-run after fixing anything it reports (it is idempotent).
2. **Rate limiting behind the gateway.** `express-rate-limit` keys on the client IP. Behind App Gateway → nginx, Express sees the gateway's address, so all users could share one 50-requests/15-min login bucket (and App Gateway appends the client port to `X-Forwarded-For`). Before go-live, fix the forwarded-IP handling (App Gateway rewrite rule using `add_x_forwarded_for_proxy`, nginx `set_real_ip_from`, and the Express `trust proxy` hop count) and test with two clients.
3. **nginx upstream resolution.** `frontend/nginx.conf` resolves `user-service`, `product-service`, `order-service` at start-up. Pods restart until those Services exist (fine), and nginx caches the ClusterIPs (stable). Keep the service names unchanged.
4. **Cosmos for MongoDB compatibility.** Sorting needs an index on the sorted field (done for `createdAt`); the product search uses a case-insensitive `$regex`, which works but is RU-expensive – consider an Azure AI Search / text index if the catalogue grows. Consider disabling Mongoose `autoIndex` in production (indexes are created by `deploy.py infra`).
5. **Admin seeding** uses `ADMIN_EMAIL`/`ADMIN_PASSWORD` from Key Vault on every start (idempotent). Change the password in the app after first login and consider removing those two secrets from the chart afterwards.
6. **Images are rebuilt per environment** (each environment has its own private ACR) from the same commit; they are not byte-identical promotions. If you need strict "build once, promote", use one shared ACR or `az acr import` between registries.
7. **TLS certificate sync** requires the Key Vault certificate in **PEM** format (so the secret contains cert + key); PKCS#12 certificates need conversion.
8. **AGIC vs Application Gateway for Containers.** This uses the AGIC add-on (mature, WAF_v2). Microsoft is steering new designs to *Application Gateway for Containers*; evaluate it if you want Gateway-API based ingress.
9. **Pipelines need review.** Role assignments for the service connections are broad for the infra pipeline (Contributor + User Access Administrator); split into separate infra/app connections and narrow scopes for a stricter setup. Defender, Managed Grafana and the WAF carry cost.
10. **Helm chart** has not been rendered with `helm template` in this environment; the CI stage lints and renders it on every run.
