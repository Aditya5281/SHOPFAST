"""Log Analytics, Azure Monitor workspace (managed Prometheus), data collection endpoint, Managed Grafana, action group."""
import logging

from .util import dig

log = logging.getLogger("shopfast")


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    loc, tags = c.location, c.all_tags

    law = c.rid("Microsoft.OperationalInsights/workspaces", c.law_name)
    arm.put(law, "2022-10-01", {
        "location": loc, "tags": tags,
        "properties": {
            "sku": {"name": "PerGB2018"},
            "retentionInDays": c.log_retention_days,
            "features": {"enableLogAccessUsingOnlyResourcePermissions": True},
        },
    })

    amw = c.rid("Microsoft.Monitor/accounts", c.amw_name)
    arm.put(amw, "2023-04-03", {"location": loc, "tags": tags, "properties": {}})

    dce = c.rid("Microsoft.Insights/dataCollectionEndpoints", c.dce_name)
    arm.put(dce, "2022-06-01", {
        "location": loc, "tags": tags, "kind": "Linux",
        "properties": {"networkAcls": {"publicNetworkAccess": "Enabled"}},
    })

    grafana = c.rid("Microsoft.Dashboard/grafana", c.grafana_name)
    g = arm.put(grafana, "2023-09-01", {
        "location": loc, "tags": tags, "sku": {"name": "Standard"}, "identity": {"type": "SystemAssigned"},
        "properties": {
            "zoneRedundancy": "Enabled",
            "publicNetworkAccess": "Enabled",  # Entra ID sign-in only; use a private endpoint if policy requires
            "grafanaIntegrations": {"azureMonitorWorkspaceIntegrations": [{"azureMonitorWorkspaceResourceId": amw}]},
        },
    })
    principal = dig(g, "identity.principalId")
    arm.assign_role(amw, principal, "monitoring_data_reader")
    arm.assign_role(c.rg_id, principal, "monitoring_reader")

    ag = c.rid("Microsoft.Insights/actionGroups", c.action_group_name)
    arm.put(ag, "2023-01-01", {
        "location": "global", "tags": tags,
        "properties": {
            "groupShortName": "shopfast", "enabled": True,
            "emailReceivers": [{"name": "oncall", "emailAddress": c.alert_email, "useCommonAlertSchema": True}],
        },
    })

    out.update({"law_id": law, "amw_id": amw, "dce_id": dce, "action_group_id": ag})
    log.info("monitoring: done")
