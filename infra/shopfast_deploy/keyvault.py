"""Key Vault: RBAC authorization, purge protection, private endpoint only."""
import logging

from . import network

log = logging.getLogger("shopfast")

API = "2023-07-01"


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    kv = c.rid("Microsoft.KeyVault/vaults", c.kv_name)
    arm.put(kv, API, {
        "location": c.location, "tags": c.all_tags,
        "properties": {
            "tenantId": arm.tenant_id(),
            "sku": {"family": "A", "name": "standard"},
            "enableRbacAuthorization": True,
            "enableSoftDelete": True,
            "softDeleteRetentionInDays": 90,
            "enablePurgeProtection": True,
            "publicNetworkAccess": "Disabled",
            "networkAcls": {"defaultAction": "Deny", "bypass": "AzureServices"},
        },
    })
    network.private_endpoint(ctx, f"pe-kv-{c.base}", kv, "vault", out["dns_zone_keyvault"])
    arm.diagnostics(kv, out["law_id"], [{"categoryGroup": "audit"}], ["AllMetrics"])
    out["kv_id"] = kv
    log.info("keyvault: done")


def put_secret(ctx, name, value, content_type="text/plain"):
    """Create/update a secret through the ARM control plane (works while the vault's data plane is private)."""
    ctx.arm.put(f"{ctx.out['kv_id']}/secrets/{name}", API,
                {"properties": {"value": value, "contentType": content_type}})


def secret_exists(ctx, name):
    return ctx.arm.exists(f"{ctx.out['kv_id']}/secrets/{name}", API)
