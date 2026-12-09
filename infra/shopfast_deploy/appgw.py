"""Application Gateway WAF_v2: the public entry point. The AGIC add-on on AKS takes over listeners/backends/routes;
the configuration below is the minimum ARM requires for a valid gateway."""
import logging

from .util import dig

log = logging.getLogger("shopfast")

API = "2023-11-01"


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    loc, tags = c.location, c.all_tags
    zones = ["1", "2", "3"]

    pip = c.rid("Microsoft.Network/publicIPAddresses", f"pip-agw-{c.base}")
    pip_res = arm.put(pip, API, {
        "location": loc, "tags": tags, "sku": {"name": "Standard"}, "zones": zones,
        "properties": {"publicIPAllocationMethod": "Static"},
    })

    waf = c.rid("Microsoft.Network/ApplicationGatewayWebApplicationFirewallPolicies", f"waf-{c.base}")
    arm.put(waf, API, {
        "location": loc, "tags": tags,
        "properties": {
            "policySettings": {"state": "Enabled", "mode": "Prevention", "requestBodyCheck": True,
                               "maxRequestBodySizeInKb": 128, "fileUploadLimitInMb": 10},
            "managedRules": {"managedRuleSets": [
                {"ruleSetType": "OWASP", "ruleSetVersion": "3.2"},
                {"ruleSetType": "Microsoft_BotManagerRuleSet", "ruleSetVersion": "1.0"},
            ]},
        },
    })

    agw = c.rid("Microsoft.Network/applicationGateways", c.appgw_name)
    sub = lambda kind, name: {"id": f"{agw}/{kind}/{name}"}  # noqa: E731 - reference to a child of this gateway
    arm.put(agw, API, {
        "location": loc, "tags": tags, "zones": zones,
        "properties": {
            "sku": {"name": "WAF_v2", "tier": "WAF_v2"},
            "autoscaleConfiguration": {"minCapacity": c.appgw_min_capacity, "maxCapacity": c.appgw_max_capacity},
            "enableHttp2": True,
            "firewallPolicy": {"id": waf},
            "sslPolicy": {"policyType": "Predefined", "policyName": "AppGwSslPolicy20220101S"},  # TLS 1.2+
            "gatewayIPConfigurations": [{"name": "gwip", "properties": {"subnet": {"id": out["subnet_appgw"]}}}],
            "frontendIPConfigurations": [{"name": "public", "properties": {"publicIPAddress": {"id": pip}}}],
            "frontendPorts": [{"name": "port80", "properties": {"port": 80}}],
            "backendAddressPools": [{"name": "placeholder", "properties": {}}],
            "backendHttpSettingsCollection": [
                {"name": "placeholder", "properties": {"port": 80, "protocol": "Http", "requestTimeout": 30}}],
            "httpListeners": [{"name": "placeholder", "properties": {
                "frontendIPConfiguration": sub("frontendIPConfigurations", "public"),
                "frontendPort": sub("frontendPorts", "port80"), "protocol": "Http"}}],
            "requestRoutingRules": [{"name": "placeholder", "properties": {
                "ruleType": "Basic", "priority": 19000,
                "httpListener": sub("httpListeners", "placeholder"),
                "backendAddressPool": sub("backendAddressPools", "placeholder"),
                "backendHttpSettings": sub("backendHttpSettingsCollection", "placeholder")}}],
        },
    })
    arm.diagnostics(agw, out["law_id"], [{"categoryGroup": "allLogs"}], ["AllMetrics"])

    out["appgw_id"] = agw
    out["appgw_public_ip"] = dig(pip_res, "properties.ipAddress", "<pending>")
    log.info("appgw: done (public IP %s)", out["appgw_public_ip"])
