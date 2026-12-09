"""Runs the infrastructure stages in dependency order, running independent stages in parallel."""
import logging
from concurrent.futures import ThreadPoolExecutor

from . import (agents, aks, alerts, appgw, cosmos, identity, keyvault, monitoring, network, registry,
               secrets_bootstrap)

log = logging.getLogger("shopfast")


def _keyvault_then_cosmos(ctx):
    keyvault.deploy(ctx)   # Cosmos writes its connection strings into Key Vault
    cosmos.deploy(ctx)


# Each tuple is a group of stages that may run concurrently; groups run one after another.
GROUPS = [
    [("network", network.deploy), ("monitoring", monitoring.deploy)],
    [("registry", registry.deploy), ("keyvault", _keyvault_then_cosmos), ("gateway", appgw.deploy)],
    [("aks", aks.deploy)],
    [("identity", identity.deploy), ("alerts", alerts.deploy), ("agents", agents.deploy),
     ("secrets", secrets_bootstrap.deploy)],
]
# "keyvault" also runs cosmos; accept "cosmos" as an alias when selecting stages
ALIASES = {"cosmos": "keyvault"}
STAGE_NAMES = [name for group in GROUPS for name, _ in group]


def prime(ctx):
    """Fill in the (deterministic) ids a stage needs when earlier stages are skipped with --only."""
    c, out = ctx.cfg, ctx.out
    vnet = c.rid("Microsoft.Network/virtualNetworks", c.vnet_name)
    zone = lambda z: c.rid("Microsoft.Network/privateDnsZones", z)  # noqa: E731
    out.setdefault("vnet_id", vnet)
    for key, sn in (("subnet_aks", "snet-aks"), ("subnet_appgw", "snet-appgw"), ("subnet_pe", "snet-pe"),
                    ("subnet_agents", "snet-agents")):
        out.setdefault(key, f"{vnet}/subnets/{sn}")
    for key, name in network.DNS_ZONES.items():
        out.setdefault(f"dns_zone_{key}", zone(name))
    out.setdefault("law_id", c.rid("Microsoft.OperationalInsights/workspaces", c.law_name))
    out.setdefault("amw_id", c.rid("Microsoft.Monitor/accounts", c.amw_name))
    out.setdefault("dce_id", c.rid("Microsoft.Insights/dataCollectionEndpoints", c.dce_name))
    out.setdefault("action_group_id", c.rid("Microsoft.Insights/actionGroups", c.action_group_name))
    out.setdefault("acr_id", c.rid("Microsoft.ContainerRegistry/registries", c.acr_name))
    out.setdefault("kv_id", c.rid("Microsoft.KeyVault/vaults", c.kv_name))
    out.setdefault("cosmos_id", c.rid("Microsoft.DocumentDB/databaseAccounts", c.cosmos_name))
    out.setdefault("appgw_id", c.rid("Microsoft.Network/applicationGateways", c.appgw_name))
    out.setdefault("aks_id", c.rid("Microsoft.ContainerService/managedClusters", c.aks_name))


def _run_group(ctx, group, parallel):
    if not group:
        return
    if not parallel or len(group) == 1:
        for name, fn in group:
            log.info("=== stage: %s", name)
            fn(ctx)
        return
    errors = []
    with ThreadPoolExecutor(max_workers=len(group), thread_name_prefix="stage") as pool:
        futures = {}
        for name, fn in group:
            log.info("=== stage (parallel): %s", name)
            futures[pool.submit(fn, ctx)] = name
        for future, name in futures.items():
            try:
                future.result()
            except Exception as err:  # noqa: BLE001 - collect, finish the others, then report
                log.error("stage %s failed: %s", name, err)
                errors.append((name, err))
    if errors:
        raise RuntimeError("; ".join(f"{n}: {e}" for n, e in errors))


def run_infra(ctx, only=None, parallel=True, with_secrets=True):
    c = ctx.cfg
    prime(ctx)
    selected = None
    if only:
        selected = {ALIASES.get(name, name) for name in only}
        unknown = selected - set(STAGE_NAMES)
        if unknown:
            raise ValueError(f"Unknown stage(s) {sorted(unknown)}. Valid: {STAGE_NAMES}")

    ctx.arm.ensure_resource_group(c.rg, c.location, c.all_tags)
    for group in GROUPS:
        chosen = [(n, f) for n, f in group
                  if (selected is None or n in selected) and (with_secrets or n != "secrets")]
        _run_group(ctx, chosen, parallel)
