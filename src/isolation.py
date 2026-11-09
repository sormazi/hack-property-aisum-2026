"""Deployment-only storage routing; never selected by an API caller.

Namespaces separate application data, not IAM. Admission counters are deliberately
shared so a preview cannot multiply the production account's usage allowance.
"""
import os
import re


def validate_namespace(value):
    if value and not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", value):
        raise ValueError("DEPLOYMENT_NAMESPACE must be empty or 1-32 lowercase letters/digits/hyphens, starting with a letter")
    return value


NAMESPACE = validate_namespace(os.environ.get("DEPLOYMENT_NAMESPACE", ""))


def collection_name(kind, namespace=NAMESPACE):
    validate_namespace(namespace)
    if not re.fullmatch(r"[a-z_]+", kind):
        raise ValueError("Invalid internal collection kind")
    return "outfit_" + (namespace + "_" if namespace else "") + kind


def object_prefix(namespace=NAMESPACE):
    validate_namespace(namespace)
    return ("previews/" + namespace + "/" if namespace else "") + "references/"


def check_object_path(path, namespace=NAMESPACE):
    prefix = object_prefix(namespace)
    if not isinstance(path, str) or not path.startswith(prefix):
        raise ValueError("Reference object outside deployment namespace")
    leaf = path[len(prefix):]
    if not re.fullmatch(r"[a-f0-9]{64}\.jpg", leaf):
        raise ValueError("Invalid reference object")
    return path
