"""Self-hosted Azure DevOps build/deploy agents (VM scale set) INSIDE the VNet.

Needed because the AKS API server, ACR and Key Vault are private. Register this scale set in Azure DevOps as an
"Azure virtual machine scale set" agent pool; Azure DevOps then scales it and installs the agent itself,
so the capacity is left at 0 here.
"""
import logging
from pathlib import Path

from .util import b64_file

log = logging.getLogger("shopfast")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent-bootstrap.sh"


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    if not c.deploy_agents:
        log.info("agents: skipped (deploy_agents=false)")
        return
    user = "azureuser"
    vmss = c.rid("Microsoft.Compute/virtualMachineScaleSets", c.vmss_name)
    arm.put(vmss, "2024-03-01", {
        "location": c.location, "tags": c.all_tags,
        "sku": {"name": "Standard_D4ds_v5", "tier": "Standard", "capacity": 0},
        "properties": {
            "overprovision": False,          # required by Azure DevOps
            "singlePlacementGroup": False,   # required by Azure DevOps
            "upgradePolicy": {"mode": "Manual"},
            "virtualMachineProfile": {
                "osProfile": {
                    "computerNamePrefix": "agent", "adminUsername": user,
                    "linuxConfiguration": {
                        "disablePasswordAuthentication": True,
                        "ssh": {"publicKeys": [{"path": f"/home/{user}/.ssh/authorized_keys",
                                                "keyData": c.agent_ssh_public_key}]},
                    },
                },
                "storageProfile": {
                    "imageReference": {"publisher": "Canonical", "offer": "0001-com-ubuntu-server-jammy",
                                       "sku": "22_04-lts-gen2", "version": "latest"},
                    "osDisk": {"createOption": "FromImage", "caching": "ReadOnly",
                               "diffDiskSettings": {"option": "Local", "placement": "ResourceDisk"},
                               "managedDisk": {"storageAccountType": "Standard_LRS"}},
                },
                "networkProfile": {"networkInterfaceConfigurations": [{
                    "name": "nic",
                    "properties": {"primary": True, "ipConfigurations": [
                        {"name": "ipconfig", "properties": {"subnet": {"id": out["subnet_agents"]}}}]},
                }]},
                "extensionProfile": {"extensions": [{
                    "name": "bootstrap",
                    "properties": {
                        "publisher": "Microsoft.Azure.Extensions", "type": "CustomScript",
                        "typeHandlerVersion": "2.1", "autoUpgradeMinorVersion": True,
                        "protectedSettings": {"script": b64_file(SCRIPT)},
                    },
                }]},
            },
        },
    })
    out["agent_scale_set"] = c.vmss_name
    log.info("agents: done")
