# Self-hosted Azure DevOps build/deploy agents (VM scale set) INSIDE the VNet.
#
# Needed because the AKS API server, ACR and Key Vault are private. Register this scale set in Azure DevOps as an
# "Azure virtual machine scale set" agent pool; Azure DevOps then scales it and installs the agent itself,
# so the capacity is left at 0 here and ignored by Terraform.
locals {
  admin_username = "azureuser"
}

resource "azurerm_linux_virtual_machine_scale_set" "this" {
  name                   = var.name
  location               = var.location
  resource_group_name    = var.resource_group_name
  sku                    = "Standard_D4ds_v5"
  instances              = 0
  admin_username         = local.admin_username
  overprovision          = false # required by Azure DevOps
  single_placement_group = false # required by Azure DevOps
  upgrade_mode           = "Manual"
  tags                   = var.tags

  admin_ssh_key {
    username   = local.admin_username
    public_key = var.ssh_public_key
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts-gen2"
    version   = "latest"
  }

  os_disk {
    caching              = "ReadOnly"
    storage_account_type = "Standard_LRS"

    diff_disk_settings {
      option    = "Local"
      placement = "ResourceDisk"
    }
  }

  network_interface {
    name    = "nic"
    primary = true

    ip_configuration {
      name      = "ipconfig"
      primary   = true
      subnet_id = var.subnet_id
    }
  }

  extension {
    name                       = "bootstrap"
    publisher                  = "Microsoft.Azure.Extensions"
    type                       = "CustomScript"
    type_handler_version       = "2.1"
    auto_upgrade_minor_version = true

    protected_settings = jsonencode({
      script = filebase64(var.bootstrap_script_path)
    })
  }

  lifecycle {
    # Azure DevOps scales the pool and manages its own tags.
    ignore_changes = [instances, tags]
  }
}
