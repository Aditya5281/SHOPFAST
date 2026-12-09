"""Small helpers shared by the deployment modules."""
import base64
import json
import re
import secrets
import string

ZERO_GUID = "00000000-0000-0000-0000-000000000000"


def dig(data, path, default=None):
    """Safely read a dotted path from nested dicts: dig(res, 'properties.identityProfile.kubeletidentity.objectId')."""
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def last(resource_id):
    return resource_id.rstrip("/").split("/")[-1]


def b64_file(path):
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def random_secret(length=48):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def alnum(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def pretty(obj):
    return json.dumps(obj, indent=2, sort_keys=True, default=str)
