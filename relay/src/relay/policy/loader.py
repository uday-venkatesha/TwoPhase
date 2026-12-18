"""Read trusted policy files with duplicate-key checks and strict typed validation."""

from pathlib import Path

import yaml
from pydantic import ValidationError
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from relay.policy.schema import PolicyBundle, PolicyDocument, RiskTable


class PolicyLoadError(ValueError):
    """Report a policy path and the invalid field or YAML structure."""


def _validate_yaml_node(node: Node, seen: set[int]) -> None:
    if id(node) in seen:
        raise ValueError("YAML aliases are not supported in policy files")
    seen.add(id(node))
    if isinstance(node, MappingNode):
        keys: set[str] = set()
        for key, value in node.value:
            if not isinstance(key, ScalarNode) or key.tag != "tag:yaml.org,2002:str":
                raise ValueError("policy mapping keys must be strings")
            if key.value in keys:
                raise ValueError(f"duplicate YAML key: {key.value}")
            keys.add(key.value)
            _validate_yaml_node(value, seen)
    elif isinstance(node, SequenceNode):
        for item in node.value:
            _validate_yaml_node(item, seen)


def _read_yaml(path: Path) -> object:
    try:
        content = path.read_text(encoding="utf-8")
        node = yaml.compose(content, Loader=yaml.SafeLoader)
        if node is None:
            raise ValueError("policy file is empty")
        _validate_yaml_node(node, set())
        return yaml.safe_load(content)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PolicyLoadError(f"{path.name}: {exc}") from exc


def load_policies(directory: Path) -> PolicyBundle:
    """Load both files or raise a path-qualified error; no partial policy set is returned."""
    policy_path, risk_path = directory / "policies.yaml", directory / "risk_table.yaml"
    try:
        policies = PolicyDocument.model_validate(_read_yaml(policy_path))
    except ValidationError as exc:
        raise PolicyLoadError(f"{policy_path.name}: {exc}") from exc
    try:
        risk_table = RiskTable.model_validate(_read_yaml(risk_path))
    except ValidationError as exc:
        raise PolicyLoadError(f"{risk_path.name}: {exc}") from exc
    return PolicyBundle(policies=policies, risk_table=risk_table)
