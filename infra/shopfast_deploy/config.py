"""Deployment configuration and the (deterministic) resource naming scheme."""
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field, fields

from .util import alnum

_ENV_REF = re.compile(r"\$\{([A-Za-z0-9_]+)\}")


@dataclass
class Config:
    environment: str = "prod"                       # dev | prod
    location: str = "eastus2"                       # a region with availability zones
    workload: str = "shopfast"
    subscription_id: str = ""                       # or AZURE_SUBSCRIPTION_ID / `az account show`
    aks_admin_group_object_id: str = ""             # Entra group that administers the cluster
    alert_email: str = ""
    cosmos_secondary_location: str = ""             # optional paired region for geo-replication
    cosmos_max_throughput_per_db: int = 1000        # autoscale max RU/s per database
    aks_system_vm_size: str = "Standard_D4ds_v5"
    aks_user_vm_size: str = "Standard_D4ds_v5"
    aks_user_min_count: int = 3
    aks_user_max_count: int = 10
    kubernetes_version: str = ""                    # empty = AKS default GA version
    kubernetes_namespace: str = "shopfast"
    appgw_min_capacity: int = 2
    appgw_max_capacity: int = 10
    deploy_agents: bool = True                      # VNet-joined Azure DevOps agent scale set
    agent_ssh_public_key: str = ""
    log_retention_days: int = 90
    vnet_address_prefix: str = "10.10.0.0/16"
    aks_subnet_prefix: str = "10.10.0.0/22"
    appgw_subnet_prefix: str = "10.10.4.0/24"
    pe_subnet_prefix: str = "10.10.5.0/24"
    agents_subnet_prefix: str = "10.10.6.0/24"
    tags: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path=None, overrides=None):
        data = {}
        if path:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        data = _expand_env(data)
        known = {f.name for f in fields(cls)}
        for key, value in (overrides or {}).items():
            data[key] = value
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown config keys: {sorted(unknown)}. Valid keys: {sorted(known)}")
        cfg = cls(**data)
        cfg._coerce()
        cfg._resolve_subscription()
        return cfg

    def _coerce(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if f.type in (int, "int") and not isinstance(value, int):
                setattr(self, f.name, int(value))
            elif f.type in (bool, "bool") and isinstance(value, str):
                setattr(self, f.name, value.strip().lower() in ("1", "true", "yes", "y"))

    def _resolve_subscription(self):
        if not self.subscription_id:
            self.subscription_id = os.environ.get("AZURE_SUBSCRIPTION_ID", "")
        if not self.subscription_id:
            try:
                out = subprocess.run(
                    ["az", "account", "show", "--query", "id", "-o", "tsv"],
                    capture_output=True, text=True, check=True, shell=(os.name == "nt"),
                )
                self.subscription_id = out.stdout.strip()
            except (OSError, subprocess.CalledProcessError):
                pass

    def validate(self, for_infra=True):
        problems = []
        if self.environment not in ("dev", "prod"):
            problems.append("environment must be 'dev' or 'prod'")
        if not self.subscription_id:
            problems.append("subscription_id is not set (config, AZURE_SUBSCRIPTION_ID, or `az login`)")
        if for_infra:
            guid = re.compile(r"^[0-9a-fA-F-]{36}$")
            if not guid.match(self.aks_admin_group_object_id or ""):
                problems.append("aks_admin_group_object_id must be an Entra group object id (GUID)")
            if "@" not in (self.alert_email or ""):
                problems.append("alert_email must be an email address")
            if self.deploy_agents and not (self.agent_ssh_public_key or "").startswith("ssh-"):
                problems.append("agent_ssh_public_key must be an SSH public key (or set deploy_agents=false)")
        if problems:
            raise ValueError("Invalid configuration:\n  - " + "\n  - ".join(problems))

    # ------------------------------------------------------------------ naming
    @property
    def base(self):
        return f"{self.workload}-{self.environment}"

    @property
    def uniq(self):
        digest = hashlib.sha1(f"{self.subscription_id}/{self.workload}/{self.environment}".encode()).hexdigest()
        return digest[:6]

    @property
    def all_tags(self):
        return {**self.tags, "workload": self.workload, "environment": self.environment, "managedBy": "shopfast-deploy"}

    @property
    def rg(self):
        return f"rg-{self.base}"

    @property
    def sub_id_path(self):
        return f"/subscriptions/{self.subscription_id}"

    @property
    def rg_id(self):
        return f"{self.sub_id_path}/resourceGroups/{self.rg}"

    def rid(self, provider_type, name):
        """Resource id of a resource in the deployment resource group."""
        return f"{self.rg_id}/providers/{provider_type}/{name}"

    # names (kept identical in spirit to the earlier Bicep design)
    @property
    def vnet_name(self): return f"vnet-{self.base}"
    @property
    def law_name(self): return f"log-{self.base}"
    @property
    def amw_name(self): return f"amw-{self.base}"
    @property
    def dce_name(self): return f"dce-{self.base}"
    @property
    def grafana_name(self): return f"amg-{self.base[:19]}"
    @property
    def action_group_name(self): return f"ag-{self.base}"
    @property
    def acr_name(self): return f"acr{alnum(self.workload)}{self.environment}{self.uniq}"
    @property
    def kv_name(self): return f"kv-{alnum(self.workload)[:8]}-{self.environment[:4]}-{self.uniq}"
    @property
    def cosmos_name(self): return f"cosmos-{alnum(self.workload)}-{self.environment}-{self.uniq}"
    @property
    def aks_name(self): return f"aks-{self.base}"
    @property
    def appgw_name(self): return f"agw-{self.base}"
    @property
    def uami_name(self): return f"id-wl-{self.base}"
    @property
    def vmss_name(self): return f"vmss-agents-{self.base}"


def _expand_env(value):
    """Replace ${ENV_VAR} in string values so secrets/ids can come from the pipeline environment."""
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, str):
        def repl(match):
            name = match.group(1)
            if name not in os.environ:
                raise ValueError(f"Config references environment variable ${{{name}}} which is not set")
            return os.environ[name]
        return _ENV_REF.sub(repl, value)
    return value
