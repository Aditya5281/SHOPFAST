"""Private, Entra-integrated AKS across 3 zones with Calico network policy, NAT-gateway egress, AGIC (WAF_v2) ingress,
Key Vault CSI driver, Workload Identity, Defender, Azure Policy, Container Insights and managed Prometheus."""
import logging

from .util import ZERO_GUID, dig

log = logging.getLogger("shopfast")

API = "2024-05-01"
INSIGHTS_API = "2022-06-01"

CI_STREAMS = [
    "Microsoft-ContainerLogV2", "Microsoft-KubeEvents", "Microsoft-KubePodInventory", "Microsoft-KubeNodeInventory",
    "Microsoft-KubeServices", "Microsoft-InsightsMetrics", "Microsoft-ContainerInventory",
    "Microsoft-ContainerNodeInventory", "Microsoft-Perf",
]


def _pool(c, name, mode, vm_size, count, min_count, max_count, taints=None):
    pool = {
        "name": name, "mode": mode, "type": "VirtualMachineScaleSets", "vmSize": vm_size,
        "osType": "Linux", "osSKU": "AzureLinux", "osDiskType": "Ephemeral", "osDiskSizeGB": 100,
        "enableAutoScaling": True, "count": count, "minCount": min_count, "maxCount": max_count,
        "availabilityZones": ["1", "2", "3"], "vnetSubnetID": None, "maxPods": 50,
        "upgradeSettings": {"maxSurge": "33%"},
    }
    if taints:
        pool["nodeTaints"] = taints
    return pool


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    aks = c.rid("Microsoft.ContainerService/managedClusters", c.aks_name)

    system = _pool(c, "system", "System", c.aks_system_vm_size, 3, 3, 5, ["CriticalAddonsOnly=true:NoSchedule"])
    apps = _pool(c, "apps", "User", c.aks_user_vm_size, c.aks_user_min_count, c.aks_user_min_count, c.aks_user_max_count)
    for pool in (system, apps):
        pool["vnetSubnetID"] = out["subnet_aks"]

    props = {
        "dnsPrefix": c.aks_name,
        "enableRBAC": True,
        "disableLocalAccounts": True,
        "aadProfile": {"managed": True, "enableAzureRBAC": True,
                       "adminGroupObjectIDs": [c.aks_admin_group_object_id], "tenantID": arm.tenant_id()},
        "apiServerAccessProfile": {"enablePrivateCluster": True, "privateDNSZone": "system",
                                   "enablePrivateClusterPublicFQDN": False},
        "networkProfile": {"networkPlugin": "azure", "networkPolicy": "calico", "loadBalancerSku": "standard",
                           "outboundType": "userAssignedNATGateway",
                           "serviceCidr": "172.16.0.0/16", "dnsServiceIP": "172.16.0.10"},
        "agentPoolProfiles": [system, apps],
        "autoUpgradeProfile": {"upgradeChannel": "patch", "nodeOSUpgradeChannel": "NodeImage"},
        "oidcIssuerProfile": {"enabled": True},
        "securityProfile": {
            "workloadIdentity": {"enabled": True},
            "imageCleaner": {"enabled": True, "intervalHours": 48},
            "defender": {"logAnalyticsWorkspaceResourceId": out["law_id"], "securityMonitoring": {"enabled": True}},
        },
        "azureMonitorProfile": {"metrics": {"enabled": True, "kubeStateMetrics": {}}},
        "addonProfiles": {
            "omsagent": {"enabled": True, "config": {"logAnalyticsWorkspaceResourceID": out["law_id"], "useAADAuth": "true"}},
            "azureKeyvaultSecretsProvider": {"enabled": True,
                                             "config": {"enableSecretRotation": "true", "rotationPollInterval": "2m"}},
            "azurepolicy": {"enabled": True},
            "ingressApplicationGateway": {"enabled": True, "config": {"applicationGatewayId": out["appgw_id"]}},
        },
    }
    if c.kubernetes_version:
        props["kubernetesVersion"] = c.kubernetes_version

    cluster = arm.put(aks, API, {
        "location": c.location, "tags": c.all_tags,
        "sku": {"name": "Base", "tier": "Standard"},  # Standard tier = financially backed API server SLA
        "identity": {"type": "SystemAssigned"},
        "properties": props,
    })

    cp = cluster.get("properties", {})
    kubelet = dig(cp, "identityProfile.kubeletidentity.objectId", ZERO_GUID)
    agic = dig(cp, "addonProfiles.ingressApplicationGateway.identity.objectId", ZERO_GUID)
    oms = dig(cp, "addonProfiles.omsagent.identity.objectId", ZERO_GUID)

    # ---- RBAC -----------------------------------------------------------------------------------------------
    arm.assign_role(out["acr_id"], kubelet, "acr_pull")                      # nodes pull images
    arm.assign_role(out["appgw_id"], agic, "contributor")                    # AGIC manages the gateway
    arm.assign_role(c.rg_id, agic, "reader")
    arm.assign_role(out["subnet_appgw"], agic, "network_contributor")
    arm.assign_role(aks, oms, "monitoring_metrics_publisher")
    arm.assign_role(aks, c.aks_admin_group_object_id, "aks_rbac_cluster_admin", principal_type="Group")

    # ---- Managed Prometheus: DCR + associations --------------------------------------------------------------
    prom_dcr = c.rid("Microsoft.Insights/dataCollectionRules", f"MSProm-{c.location}-{c.aks_name}")
    arm.put(prom_dcr, INSIGHTS_API, {
        "location": c.location, "tags": c.all_tags, "kind": "Linux",
        "properties": {
            "dataCollectionEndpointId": out["dce_id"],
            "dataSources": {"prometheusForwarder": [
                {"name": "PrometheusDataSource", "streams": ["Microsoft-PrometheusMetrics"], "labelIncludeFilter": {}}]},
            "destinations": {"monitoringAccounts": [{"accountResourceId": out["amw_id"], "name": "MonitoringAccount1"}]},
            "dataFlows": [{"streams": ["Microsoft-PrometheusMetrics"], "destinations": ["MonitoringAccount1"]}],
        },
    })
    arm.put(f"{aks}/providers/Microsoft.Insights/dataCollectionRuleAssociations/configurationAccessEndpoint",
            INSIGHTS_API, {"properties": {"dataCollectionEndpointId": out["dce_id"]}})
    arm.put(f"{aks}/providers/Microsoft.Insights/dataCollectionRuleAssociations/dcra-prometheus",
            INSIGHTS_API, {"properties": {"dataCollectionRuleId": prom_dcr}})

    # ---- Container Insights: DCR + association (ContainerLogV2) ----------------------------------------------
    ci_dcr = c.rid("Microsoft.Insights/dataCollectionRules", f"MSCI-{c.location}-{c.aks_name}")
    arm.put(ci_dcr, INSIGHTS_API, {
        "location": c.location, "tags": c.all_tags, "kind": "Linux",
        "properties": {
            "dataSources": {"extensions": [{
                "name": "ContainerInsightsExtension", "extensionName": "ContainerInsights", "streams": CI_STREAMS,
                "extensionSettings": {"dataCollectionSettings": {
                    "interval": "1m", "namespaceFilteringMode": "Exclude",
                    "namespaces": ["kube-system", "gatekeeper-system", "azure-arc"], "enableContainerLogV2": True}},
            }]},
            "destinations": {"logAnalytics": [{"workspaceResourceId": out["law_id"], "name": "ciworkspace"}]},
            "dataFlows": [{"streams": CI_STREAMS, "destinations": ["ciworkspace"]}],
        },
    })
    arm.put(f"{aks}/providers/Microsoft.Insights/dataCollectionRuleAssociations/ContainerInsightsExtension",
            INSIGHTS_API, {"properties": {"dataCollectionRuleId": ci_dcr}})

    arm.diagnostics(aks, out["law_id"],
                    [{"category": n} for n in ("kube-audit-admin", "kube-apiserver", "kube-controller-manager",
                                               "kube-scheduler", "cluster-autoscaler", "guard")], ["AllMetrics"])

    out["aks_id"] = aks
    out["oidc_issuer_url"] = dig(cp, "oidcIssuerProfile.issuerURL", "https://oidc.example/dry-run")
    log.info("aks: done")
