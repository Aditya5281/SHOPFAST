"""VNet, subnets, NSGs, NAT gateway, private DNS zones and a reusable private-endpoint helper."""
import logging

log = logging.getLogger("shopfast")

API = "2023-11-01"
DNS_API = "2020-06-01"

DNS_ZONES = {
    "keyvault": "privatelink.vaultcore.azure.net",
    "acr": "privatelink.azurecr.io",
    "cosmos": "privatelink.mongo.cosmos.azure.com",
}


def _rule(name, priority, access, protocol, source, dest_ports, source_is_list=False):
    props = {
        "priority": priority, "direction": "Inbound", "access": access, "protocol": protocol,
        "sourcePortRange": "*", "destinationAddressPrefix": "*",
    }
    props["sourceAddressPrefixes" if source_is_list else "sourceAddressPrefix"] = source
    if isinstance(dest_ports, list):
        props["destinationPortRanges"] = dest_ports
    else:
        props["destinationPortRange"] = dest_ports
    return {"name": name, "properties": props}


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    loc, tags = c.location, c.all_tags
    rid = c.rid

    # ---- NSGs -------------------------------------------------------------------------------------------
    appgw_nsg = rid("Microsoft.Network/networkSecurityGroups", f"nsg-appgw-{c.base}")
    arm.put(appgw_nsg, API, {
        "location": loc, "tags": tags,
        "properties": {"securityRules": [
            _rule("AllowGatewayManager", 100, "Allow", "Tcp", "GatewayManager", "65200-65535"),
            _rule("AllowHttpHttpsInternet", 110, "Allow", "Tcp", "Internet", ["80", "443"]),
            _rule("AllowAzureLoadBalancer", 120, "Allow", "*", "AzureLoadBalancer", "*"),
        ]},
    })

    # Private endpoint subnet: only AKS nodes and build agents may reach Cosmos (10255), Key Vault / ACR (443)
    pe_nsg = rid("Microsoft.Network/networkSecurityGroups", f"nsg-pe-{c.base}")
    arm.put(pe_nsg, API, {
        "location": loc, "tags": tags,
        "properties": {"securityRules": [
            _rule("AllowAksAndAgents", 100, "Allow", "Tcp", [c.aks_subnet_prefix, c.agents_subnet_prefix],
                  ["443", "10255"], source_is_list=True),
            _rule("DenyAllInbound", 4000, "Deny", "*", "*", "*"),
        ]},
    })

    # ---- NAT gateway: one predictable outbound IP for all node / agent egress -------------------------------
    nat_ip = rid("Microsoft.Network/publicIPAddresses", f"pip-nat-{c.base}")
    arm.put(nat_ip, API, {"location": loc, "tags": tags, "sku": {"name": "Standard"},
                          "properties": {"publicIPAllocationMethod": "Static"}})
    nat = rid("Microsoft.Network/natGateways", f"natgw-{c.base}")
    nat_res = arm.put(nat, API, {
        "location": loc, "tags": tags, "sku": {"name": "Standard"},
        "properties": {"idleTimeoutInMinutes": 10, "publicIpAddresses": [{"id": nat_ip}]},
    })

    # ---- VNet -------------------------------------------------------------------------------------------
    vnet = rid("Microsoft.Network/virtualNetworks", c.vnet_name)
    arm.put(vnet, API, {
        "location": loc, "tags": tags,
        "properties": {
            "addressSpace": {"addressPrefixes": [c.vnet_address_prefix]},
            "subnets": [
                {"name": "snet-aks", "properties": {"addressPrefix": c.aks_subnet_prefix, "natGateway": {"id": nat}}},
                {"name": "snet-appgw", "properties": {"addressPrefix": c.appgw_subnet_prefix,
                                                      "networkSecurityGroup": {"id": appgw_nsg}}},
                {"name": "snet-pe", "properties": {"addressPrefix": c.pe_subnet_prefix,
                                                   "networkSecurityGroup": {"id": pe_nsg},
                                                   "privateEndpointNetworkPolicies": "Enabled"}},
                {"name": "snet-agents", "properties": {"addressPrefix": c.agents_subnet_prefix,
                                                       "natGateway": {"id": nat}}},
            ],
        },
    })

    # ---- Private DNS zones linked to the VNet -----------------------------------------------------------------
    for key, zone in DNS_ZONES.items():
        zone_id = rid("Microsoft.Network/privateDnsZones", zone)
        arm.put(zone_id, DNS_API, {"location": "global", "tags": tags})
        arm.put(f"{zone_id}/virtualNetworkLinks/link-{c.base}", DNS_API, {
            "location": "global", "tags": tags,
            "properties": {"registrationEnabled": False, "virtualNetwork": {"id": vnet}},
        })
        out[f"dns_zone_{key}"] = zone_id

    out.update({
        "vnet_id": vnet,
        "subnet_aks": f"{vnet}/subnets/snet-aks",
        "subnet_appgw": f"{vnet}/subnets/snet-appgw",
        "subnet_pe": f"{vnet}/subnets/snet-pe",
        "subnet_agents": f"{vnet}/subnets/snet-agents",
    })
    log.info("network: done")


def private_endpoint(ctx, name, target_id, group_id, dns_zone_id):
    """Private endpoint in snet-pe + DNS zone group so the service name resolves to the private IP."""
    c, arm = ctx.cfg, ctx.arm
    pe_id = c.rid("Microsoft.Network/privateEndpoints", name)
    arm.put(pe_id, API, {
        "location": c.location, "tags": c.all_tags,
        "properties": {
            "subnet": {"id": ctx.out["subnet_pe"]},
            "privateLinkServiceConnections": [{
                "name": name,
                "properties": {"privateLinkServiceId": target_id, "groupIds": [group_id]},
            }],
        },
    })
    arm.put(f"{pe_id}/privateDnsZoneGroups/default", API, {
        "properties": {"privateDnsZoneConfigs": [{"name": "config", "properties": {"privateDnsZoneId": dns_zone_id}}]},
    })
