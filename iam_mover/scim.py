"""SCIM 2.0 shaped payloads (RFC 7644 PatchOp). The mock directory accepts these, the way a real
Entra ID or Okta SCIM endpoint would."""

from __future__ import annotations

import re

PATCH_OP = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
ENTERPRISE_USER = "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"
_REMOVE_PATH = re.compile(r'^members\[value eq "([^"]+)"\]$')


def add_member(user_id: str) -> dict:
    return {"schemas": [PATCH_OP], "Operations": [{"op": "add", "path": "members", "value": [{"value": user_id}]}]}


def remove_member(user_id: str) -> dict:
    return {"schemas": [PATCH_OP], "Operations": [{"op": "remove", "path": f'members[value eq "{user_id}"]'}]}


def update_user(department: str, manager: str) -> dict:
    return {
        "schemas": [PATCH_OP],
        "Operations": [
            {"op": "replace", "path": f"{ENTERPRISE_USER}:department", "value": department},
            {"op": "replace", "path": f"{ENTERPRISE_USER}:manager", "value": manager},
        ],
    }


def member_ops(payload: dict) -> list[tuple[str, str]]:
    """Turn a group PatchOp into (op, user_id) pairs."""
    _check_schema(payload)
    ops: list[tuple[str, str]] = []
    for operation in payload["Operations"]:
        op = operation["op"].lower()
        if op == "add":
            ops.extend(("add", member["value"]) for member in operation["value"])
        elif op == "remove":
            match = _REMOVE_PATH.match(operation.get("path", ""))
            if not match:
                raise ValueError(f"unsupported remove path: {operation.get('path')!r}")
            ops.append(("remove", match.group(1)))
        else:
            raise ValueError(f"unsupported op: {op}")
    return ops


def user_attributes(payload: dict) -> dict[str, str]:
    _check_schema(payload)
    attrs: dict[str, str] = {}
    for operation in payload["Operations"]:
        if operation["op"].lower() != "replace":
            raise ValueError("only replace is supported for users")
        attrs[operation["path"].rsplit(":", 1)[-1]] = operation["value"]
    return attrs


def _check_schema(payload: dict) -> None:
    if PATCH_OP not in payload.get("schemas", []):
        raise ValueError("not a SCIM PatchOp payload")
