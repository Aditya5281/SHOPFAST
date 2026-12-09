"""Premium Azure Container Registry: private endpoint only, zone redundant, no admin user."""
import logging

from . import network

log = logging.getLogger("shopfast")


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    acr = c.rid("Microsoft.ContainerRegistry/registries", c.acr_name)
    arm.put(acr, "2023-07-01", {
        "location": c.location, "tags": c.all_tags, "sku": {"name": "Premium"},
        "properties": {
            "adminUserEnabled": False,
            "publicNetworkAccess": "Disabled",
            "networkRuleBypassOptions": "AzureServices",  # lets ACR Tasks (az acr build) and Defender reach the registry
            "zoneRedundancy": "Enabled",
            "policies": {"retentionPolicy": {"status": "enabled", "days": 30}},
        },
    })
    network.private_endpoint(ctx, f"pe-acr-{c.base}", acr, "registry", out["dns_zone_acr"])
    arm.diagnostics(acr, out["law_id"], [{"categoryGroup": "allLogs"}], ["AllMetrics"])
    out["acr_id"] = acr
    out["acr_login_server"] = f"{c.acr_name}.azurecr.io"
    log.info("registry: done")
