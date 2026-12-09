"""Creates the application secrets in Key Vault if they do not exist yet (idempotent; never overwrites).

The Cosmos connection strings are written by the `cosmos` stage. Values are generated locally with the `secrets`
module and written through the ARM control plane, so this does not need network access to the private vault and
the values are never printed or logged.
"""
import logging

from . import keyvault
from .util import random_secret

log = logging.getLogger("shopfast")


def deploy(ctx):
    c = ctx.cfg
    ctx.out.setdefault("kv_id", c.rid("Microsoft.KeyVault/vaults", c.kv_name))

    wanted = {
        "jwt-secret": lambda: random_secret(64),            # services require >= 32 chars
        "internal-api-key": lambda: random_secret(48),
        "admin-password": lambda: "Aa1!" + random_secret(20),  # >= 8 chars; change it in the app after first login
        "admin-email": lambda: "admin@shopfast.local",
    }
    for name, make in wanted.items():
        if keyvault.secret_exists(ctx, name):
            log.info("secret exists : %s", name)
        else:
            keyvault.put_secret(ctx, name, make())
            log.info("secret created: %s", name)
