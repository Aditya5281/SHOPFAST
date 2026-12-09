# One user-assigned managed identity used by the pods (Entra Workload Identity) to read Key Vault secrets.
# Federated to the Kubernetes service accounts created by the Helm chart: no secrets stored anywhere.
locals {
  issuer   = var.oidc_issuer_url
  audience = ["api://AzureADTokenExchange"]
  subject  = { for sa in ["frontend", "user-service", "product-service", "order-service"] : sa => "system:serviceaccount:${var.kubernetes_namespace}:${sa}" }
}

resource "azurerm_user_assigned_identity" "this" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_role_assignment" "key_vault_secrets_user" {
  scope                            = var.key_vault_id
  role_definition_name             = "Key Vault Secrets User"
  principal_id                     = azurerm_user_assigned_identity.this.principal_id
  skip_service_principal_aad_check = true
}

# Federated credentials must be created one at a time: parallel writes on one identity fail with a conflict.
# Hence the explicit depends_on chain instead of a for_each.
resource "azurerm_federated_identity_credential" "frontend" {
  name                = "fic-frontend"
  resource_group_name = var.resource_group_name
  parent_id           = azurerm_user_assigned_identity.this.id
  issuer              = local.issuer
  audience            = local.audience
  subject             = local.subject["frontend"]
}

resource "azurerm_federated_identity_credential" "user_service" {
  name                = "fic-user-service"
  resource_group_name = var.resource_group_name
  parent_id           = azurerm_user_assigned_identity.this.id
  issuer              = local.issuer
  audience            = local.audience
  subject             = local.subject["user-service"]
  depends_on          = [azurerm_federated_identity_credential.frontend]
}

resource "azurerm_federated_identity_credential" "product_service" {
  name                = "fic-product-service"
  resource_group_name = var.resource_group_name
  parent_id           = azurerm_user_assigned_identity.this.id
  issuer              = local.issuer
  audience            = local.audience
  subject             = local.subject["product-service"]
  depends_on          = [azurerm_federated_identity_credential.user_service]
}

resource "azurerm_federated_identity_credential" "order_service" {
  name                = "fic-order-service"
  resource_group_name = var.resource_group_name
  parent_id           = azurerm_user_assigned_identity.this.id
  issuer              = local.issuer
  audience            = local.audience
  subject             = local.subject["order-service"]
  depends_on          = [azurerm_federated_identity_credential.product_service]
}
