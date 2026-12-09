# Remote state in Azure Storage (state locking via blob lease, Entra ID auth, no storage keys).
# The backend is configured per environment at init time so one code base serves dev and prod:
#
#   terraform init -backend-config=backends/prod.tfbackend
#
# Create the storage account first with scripts/bootstrap-state.sh.
terraform {
  backend "azurerm" {}
}
