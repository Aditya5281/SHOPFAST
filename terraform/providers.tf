provider "azurerm" {
  # null = take it from ARM_SUBSCRIPTION_ID / `az account show`
  subscription_id = var.subscription_id

  features {
    resource_group {
      # Refuse to delete a resource group that still contains resources Terraform does not know about.
      prevent_deletion_if_contains_resources = true
    }
    key_vault {
      purge_soft_delete_on_destroy    = false
      recover_soft_deleted_key_vaults = true
    }
  }
}

provider "azapi" {
  subscription_id = var.subscription_id
}
