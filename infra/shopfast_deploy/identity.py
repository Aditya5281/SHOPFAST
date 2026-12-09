"""One user-assigned managed identity used by the pods (Entra Workload Identity) to read Key Vault secrets.
Federated to the Kubernetes service accounts created by the Helm chart: no secrets stored anywhere."""
import logging

from .util import ZERO_GUID, dig

log = logging.getLogger("shopfast")

API = "2023-01-31"
SERVICE_ACCOUNTS = ["user-service", "product-service", "order-service", "frontend"]


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    if "oidc_issuer_url" not in out:  # stage run on its own (--only identity): read it from the existing cluster
        cluster = arm.get(out["aks_id"], "2024-05-01")
        out["oidc_issuer_url"] = dig(cluster, "properties.oidcIssuerProfile.issuerURL", "https://oidc.example/dry-run")
    uami = c.rid("Microsoft.ManagedIdentity/userAssignedIdentities", c.uami_name)
    res = arm.put(uami, API, {"location": c.location, "tags": c.all_tags})

    arm.assign_role(out["kv_id"], dig(res, "properties.principalId", ZERO_GUID), "key_vault_secrets_user")

    # Federated credentials are created one at a time (parallel creation on one identity can fail)
    for sa in SERVICE_ACCOUNTS:
        arm.put(f"{uami}/federatedIdentityCredentials/fic-{sa}", API, {
            "properties": {
                "issuer": out["oidc_issuer_url"],
                "subject": f"system:serviceaccount:{c.kubernetes_namespace}:{sa}",
                "audiences": ["api://AzureADTokenExchange"],
            },
        })

    out["workload_identity_id"] = uami
    out["workload_identity_client_id"] = dig(res, "properties.clientId", ZERO_GUID)
    log.info("identity: done")
