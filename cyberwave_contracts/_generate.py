"""Generate pydantic models from the contract schemas in ``schemas/``.

The schema is the contract; this makes it executable. A model generated from the
schema cannot drift from it, which a hand-written validator can and does -- see
``test_contract_conformance.py`` for the divergences that exist today.

Scoped deliberately to the constructs the contract schemas actually use rather
than the whole of JSON Schema: anything else raises :class:`UnsupportedConstruct`
instead of generating something subtly wrong. Widening it is a deliberate act
with a test, not a silent fallback.

Two mappings are load-bearing and easy to get wrong; both are commented at the
site: the disjoint ``anyOf`` domain on ``duration_ms``, and the numeric/boolean
guards that stop pydantic's lax mode accepting a string where JSON Schema wants
a number.

Regenerate every model (and format the output, which this does not do itself)::

    make -C cyberwave-contracts models

Output is committed. ``test_generated_models_are_current`` fails if a schema
changes without it.

This writes one module per schema **and** ``models/__init__.py``. The module
name, the root class and the nested class names are all things this generator
already computes, so re-stating them by hand only created a step that could be
forgotten -- and the guards to catch forgetting it. Adding a contract is now a
schema plus ``make models``.
"""

from __future__ import annotations

import json
import re
import sys
from functools import cache
from pathlib import Path
from typing import Any

from cyberwave_contracts.manifest import (
    CONTRACT_REF_SUFFIX,
    SCHEMAS_DIR,
    SECTIONS_DIR,
    is_contract_ref,
    load_contracts,
)

_PRIMITIVES = {
    "number": "Number",
    "integer": "Integer",
    "string": "str",
    "boolean": "Boolean",
}


class UnsupportedConstruct(Exception):
    """A schema used something the generator does not model. Never guess."""


#: JSON Schema length keywords -> the pydantic constraint that carries them. The
#: same pydantic name serves strings and lists, so which keywords are legal is
#: decided by type below, not by this table.
_STRING_CONSTRAINTS = {"minLength": "min_length", "maxLength": "max_length"}
_ARRAY_CONSTRAINTS = {"minItems": "min_length", "maxItems": "max_length"}

#: Every keyword the generator actually honours. The type-level guards above stop
#: a model being *looser* than its schema about types; this stops the same thing
#: happening one level down, where a dropped ``minLength`` or ``pattern`` is
#: invisible: the model still validates, just without the rule. Anything not
#: listed raises rather than being ignored, so widening the generator stays a
#: deliberate act. Add a keyword here only together with the code that honours it.
_MODELLED_KEYWORDS: frozenset[str] = frozenset(
    {
        "type",
        "title",
        "description",
        "default",
        "const",
        "enum",
        "properties",
        "required",
        "additionalProperties",
        "$defs",
        "$ref",
        "items",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "anyOf",
        "oneOf",
        "dependentRequired",
        "readOnly",
        "pattern",
    }
    | _STRING_CONSTRAINTS.keys()
    | _ARRAY_CONSTRAINTS.keys()
)

#: Bookkeeping that identifies the document rather than constraining the payload.
#: Legal at the root only; on a property it is a mistake worth reporting.
_DOCUMENT_KEYWORDS = frozenset({"$schema", "$id"})


def _unmodelled(spec: dict[str, Any], *, root: bool = False) -> list[str]:
    """Keywords in *spec* the generator would silently drop.

    ``x-`` keys are annotations by JSON Schema convention -- they carry no
    validation rule, so ignoring them loses nothing. Everything else does.
    """
    allowed = _MODELLED_KEYWORDS | (_DOCUMENT_KEYWORDS if root else frozenset())
    return sorted(k for k in spec if k not in allowed and not k.startswith("x-"))


def _is_container_root(spec: dict[str, Any]) -> bool:
    """A root that is a list, a scalar, a reference to a vocabulary, or a map with no properties."""
    return (
        spec.get("type") in ("array", *_PRIMITIVES)
        or "$ref" in spec
        or (
            not _declares_object_properties(spec)
            and isinstance(spec.get("additionalProperties"), dict)
        )
    )


def _class_docstring(spec: dict[str, Any], name: str) -> str:
    """The class docstring for a root model: the schema title, then its description."""
    title = spec.get("title", name)
    description = spec.get("description", "")
    return (
        f'    """{title}\n\n    {description}\n    """\n'
        if description
        else f'    """{title}"""\n'
    )


#: Regex constructs that a JSON Schema validator (ECMA-262) and pydantic's default
#: Rust ``regex`` engine do not both honour. pydantic silently falls back to
#: Python's ``re`` for some of them, which is a third dialect; a pattern that
#: means different things to the schema and the model is the drift this
#: generator exists to prevent, so these are refused rather than translated.
_NON_PORTABLE_PATTERN = re.compile(
    r"\(\?[=!<>]"  # lookaround, atomic group
    r"|\\[1-9]"  # backreference
    r"|\\[AZzGbB]"  # \A \Z \z \G anchors, Unicode-sensitive word boundaries
    r"|\(\?P"  # named group (Python spelling)
    r"|\(\?[aiLmsux-]*\)"  # inline flags: ECMA-262 has none
    r"|\\[dDwWsS]"  # ASCII in ECMA-262, Unicode in Python; spell the class out
    r"|\[\[:"  # POSIX class: Rust only
)


def _check_pattern(prop: str, spec: dict[str, Any]) -> str:
    """Validate a ``pattern`` the generator is about to emit, and return it.

    Honoured only on a plain string: on an enum, a const or a ``$ref`` there is
    no ``str`` field to attach it to, and on an array or object it means nothing
    in JSON Schema. Each of those would be a silently dropped rule.
    """
    pattern = spec["pattern"]
    json_type = spec.get("type")
    types = json_type if isinstance(json_type, list) else [json_type]
    if (
        not isinstance(pattern, str)
        or [t for t in types if t != "null"] != ["string"]
        or any(k in spec for k in ("enum", "const", "$ref"))
    ):
        raise UnsupportedConstruct(
            f"{prop}: pattern is modelled only on a plain (optionally nullable) "
            "string; here it would be dropped."
        )
    if _NON_PORTABLE_PATTERN.search(pattern):
        raise UnsupportedConstruct(
            f"{prop}: pattern {pattern!r} uses a construct (lookaround, atomic "
            "group, backreference, named group, inline flag, \\A/\\Z/\\b anchor, "
            "\\d/\\w/\\s shorthand or POSIX class) that JSON Schema and pydantic "
            "do not read the same way."
        )
    try:
        re.compile(pattern)
    except re.error as exc:
        raise UnsupportedConstruct(f"{prop}: pattern does not compile: {exc}") from exc
    return pattern


def _declares_object_properties(spec: dict[str, Any]) -> bool:
    """Does *spec* become a generated class?

    The only place an object-level rule can be attached. ``type`` may be a list
    (``["object", "null"]``), which is how every nullable object in these
    schemas is spelled.
    """
    json_type = spec.get("type")
    types = json_type if isinstance(json_type, list) else [json_type]
    return "object" in types and bool(spec.get("properties"))


def _py_str_tuple(values: list[str]) -> str:
    """A Python tuple literal of strings, double-quoted as ruff format wants."""
    inner = ", ".join(json.dumps(v) for v in sorted(values))
    return f"({inner},)" if len(values) == 1 else f"({inner})"


def _pascal(text: str) -> str:
    """artifactFile / policy_artifact_manifest.v1 -> ArtifactFile / ...V1"""
    parts = re.split(r"[._\-]", text)
    out = []
    for part in parts:
        if not part:
            continue
        out.append(part[0].upper() + part[1:])
    return "".join(out)


def _nullable_ref(spec: dict[str, Any]) -> str | None:
    """The ``$ref`` of ``{anyOf: [{$ref: X}, {type: "null"}]}``, else ``None``.

    How JSON Schema says "a reference, or null"; a ``$ref`` cannot also carry a
    ``type``. The one ``anyOf`` shape besides the const-or-range one below.
    """
    branches = spec.get("anyOf")
    if not isinstance(branches, list) or len(branches) != 2:
        return None
    ref, null = branches
    if set(ref) == {"$ref"} and null == {"type": "null"}:
        return str(ref["$ref"])
    return None


@cache
def _vocabulary_ids() -> frozenset[str]:
    """Contract ids a schema may ``$ref``. Read from the manifest, never re-listed."""
    return frozenset(c.id for c in load_contracts() if c.kind == "vocabulary")


class Generator:
    def __init__(self, schema: dict[str, Any]) -> None:
        self.schema = schema
        self.contract_id = schema["$id"].rsplit("/", 1)[-1].removesuffix(".schema.json")
        self.defs: dict[str, Any] = schema.get("$defs", {})
        #: Emitted leaf-first, so a class is always defined before the class that
        #: references it. Avoids relying on pydantic forward-ref rebuilding.
        self.classes: list[str] = []
        #: The same classes by name, for the package __init__ this generator also
        #: writes. Kept beside the sources so the re-export list cannot name a
        #: class the module does not define.
        self.class_names: list[str] = []
        #: Both set by :meth:`run`: the model the contract id maps to, and the
        #: module source, kept so the __init__ writer need not generate twice.
        self.root_class = ""
        self.source = ""
        self.emitted: dict[str, str] = {}
        #: Import lines for the shared vocabularies this schema ``$ref``s, keyed by
        #: the contract id so a vocabulary referenced twice is imported once.
        self.imports: dict[str, str] = {}
        #: (class, property) -> the class names a ``oneOf`` property may hold,
        #: filled while annotating and read when that class's validators are
        #: emitted.

    # -- type mapping ------------------------------------------------------

    def _ref_target(self, ref: str) -> str:
        if is_contract_ref(ref):
            return self._contract_ref(ref)
        if not ref.startswith("#/$defs/"):
            raise UnsupportedConstruct(
                f"only #/$defs/ refs and <contract id>{CONTRACT_REF_SUFFIX} refs "
                f"are supported, got {ref!r}"
            )
        name = ref.removeprefix("#/$defs/")
        if name not in self.defs:
            raise UnsupportedConstruct(f"{ref!r} does not resolve")
        target = self.defs[name]
        if not _declares_object_properties(target):
            # A list, a scalar or a map has no class: emitting one would be an empty
            # extra="allow" model that accepts anything. Use the type it describes.
            return self._element(name, target, "")
        return self._emit_object(_pascal(name), target)

    def _contract_ref(self, ref: str) -> str:
        """A ``$ref`` to another contract's root, e.g. ``common.controller_ref.v1.schema.json``.

        Resolved to the shared model, imported from its own generated module, so
        a vocabulary has one class however many contracts use it. Only a
        ``vocabulary`` may be referenced: a payload is a message, and a message
        embedded in another would give two contracts one version history.
        """
        target = ref.removesuffix(CONTRACT_REF_SUFFIX)
        if target == self.contract_id:
            raise UnsupportedConstruct(f"{ref!r}: a contract cannot reference itself")
        if target not in _vocabulary_ids():
            raise UnsupportedConstruct(
                f"{ref!r} does not name a vocabulary contract in the manifest"
            )
        root = _pascal(target)
        self.imports[target] = (
            f"from cyberwave_contracts.models.{_module_stem(target)} import {root}"
        )
        return root

    def _annotation(
        self, prop: str, spec: dict[str, Any], owner: str
    ) -> tuple[str, list[str]]:
        """Return (annotation, Field constraints) for one property schema."""
        if unknown := _unmodelled(spec):
            raise UnsupportedConstruct(
                f"{prop}: schema uses {unknown}, which this generator does not "
                "model. Generating anyway would emit a model more permissive "
                "than the contract it claims to implement."
            )
        # ``dependentRequired`` is honoured in _emit_object, and _emit_object is
        # reached from here only for an object that declares properties. On a
        # $ref, an enum, an open bag mapped to dict[str, Any], an array or a
        # scalar there is no class to hang the rule on, so listing the keyword in
        # _MODELLED_KEYWORDS would let it vanish in silence -- the one thing this
        # generator exists to refuse. Checked before the branches, not inside
        # each of them, so a branch added later inherits the guard.
        if "dependentRequired" in spec and not _declares_object_properties(spec):
            raise UnsupportedConstruct(
                f"{prop}: dependentRequired needs an object with declared "
                "properties to attach to; here it would be dropped."
            )

        constraints: list[str] = []
        # `readOnly` documents that the server, not the client, sets the value. It
        # constrains no payload, so the model carries it as schema metadata for
        # the write path to read rather than as a validation rule.
        if spec.get("readOnly") is True:
            constraints.append('json_schema_extra={"readOnly": True}')
        elif "readOnly" in spec:
            raise UnsupportedConstruct(f"{prop}: readOnly must be true when present")
        self._refuse_misplaced_lengths(prop, spec)

        if "oneOf" in spec:
            return self._one_of_annotation(prop, spec, owner), constraints

        # Validated before the branches for the same reason as dependentRequired:
        # an enum/const/$ref branch returns early and would drop it unseen.
        if "pattern" in spec:
            constraints.append(f"pattern={_check_pattern(prop, spec)!r}")

        if "$ref" in spec:
            return self._ref_target(spec["$ref"]), constraints

        if (nullable_ref := _nullable_ref(spec)) is not None:
            return f"{self._ref_target(nullable_ref)} | None", constraints

        if "const" in spec:
            return f"Literal[{spec['const']!r}]", constraints

        # Checked before `type`: several properties carry `enum` with no `type`.
        if "enum" in spec:
            values = ", ".join(repr(v) for v in spec["enum"])
            return f"Literal[{values}]", constraints

        json_type = spec.get("type")

        # `"type": ["string", "null"]` -- nullable is a union member on the wire,
        # not an absent field. It stays required if `required` says so; what it
        # gains is `| None`, and that distinction is why this is not folded into
        # the optional-field handling below.
        nullable = False
        if isinstance(json_type, list):
            members = [t for t in json_type if t != "null"]
            nullable = "null" in json_type
            if len(members) > 1:
                return self._type_union(prop, spec, members, nullable, owner), constraints
            if len(members) != 1:
                raise UnsupportedConstruct(f"{prop}: unsupported union {json_type!r}")
            json_type = members[0]
            spec = {**spec, "type": json_type}

        if json_type == "array":
            items = spec.get("items")
            if not items:
                raise UnsupportedConstruct(f"{prop}: array without items")
            annotation = f"list[{self._element(prop, items, owner)}]"
            constraints.extend(
                f"{param}={spec[keyword]}"
                for keyword, param in _ARRAY_CONSTRAINTS.items()
                if keyword in spec
            )
        elif json_type == "object":
            values = spec.get("additionalProperties")
            if spec.get("properties"):
                annotation = self._emit_object(f"{owner}{_pascal(prop)}", spec)
            elif isinstance(values, dict):
                # A map: free keys, typed values -- e.g. settings keyed by a twin
                # uuid. The value schema is enforced, not widened to Any.
                annotation = f"dict[str, {self._element(prop, values, owner)}]"
            elif values is False:
                raise UnsupportedConstruct(
                    f"{prop}: a closed object with no properties admits only {{}}"
                )
            else:
                # An object with no declared properties is an open bag. Modelling
                # it as a class would invent a shape the contract does not state.
                annotation = "dict[str, Any]"
        elif json_type in _PRIMITIVES:
            annotation = _PRIMITIVES[json_type]
            if json_type == "string":
                constraints.extend(
                    f"{param}={spec[keyword]!r}"
                    for keyword, param in _STRING_CONSTRAINTS.items()
                    if keyword in spec
                )
            if "minimum" in spec:
                constraints.append(f"ge={spec['minimum']}")
            if "maximum" in spec:
                constraints.append(f"le={spec['maximum']}")
            # 2020-12 spells an exclusive bound as the number itself. draft-04
            # spelled it `true` alongside `minimum`, and that form would emit
            # `gt=True` -- a bound of 1, silently, on every value. Refuse it.
            for keyword, param in (
                ("exclusiveMinimum", "gt"),
                ("exclusiveMaximum", "lt"),
            ):
                if keyword not in spec:
                    continue
                bound = spec[keyword]
                if isinstance(bound, bool):
                    raise UnsupportedConstruct(
                        f"{prop}: {keyword} is draft-04's boolean form; these "
                        "schemas are 2020-12, where it carries the bound itself."
                    )
                constraints.append(f"{param}={bound}")
        else:
            raise UnsupportedConstruct(f"{prop}: unsupported type {json_type!r}")

        if nullable:
            annotation = f"{annotation} | None"
        return annotation, constraints

    def _type_union(
        self,
        prop: str,
        spec: dict[str, Any],
        members: list[str],
        nullable: bool,
        owner: str,
    ) -> str:
        """``"type": ["string", "array"]``: one annotation per member, joined.

        Each member is annotated as if it were the whole type. A bound or pattern
        has no single member to attach to (``minimum`` means nothing to the string
        member), so a union that carries one is refused rather than guessed at.
        ``items`` and ``properties`` ride with the member they describe.
        """
        bounded = sorted(
            k
            for k in (
                *_STRING_CONSTRAINTS,
                *_ARRAY_CONSTRAINTS,
                "pattern",
                "minimum",
                "maximum",
                "exclusiveMinimum",
                "exclusiveMaximum",
            )
            if k in spec
        )
        if bounded:
            raise UnsupportedConstruct(
                f"{prop}: a type union cannot carry {bounded}; they would apply "
                "to one member and be dropped for the others"
            )
        parts = [
            self._annotation(prop, {**spec, "type": member}, owner)[0]
            for member in members
        ]
        if nullable:
            parts.append("None")
        return " | ".join(parts)

    def _refuse_misplaced_lengths(self, prop: str, spec: dict[str, Any]) -> None:
        """String keywords on a non-string, array keywords on a non-array.

        pydantic spells both lengths ``min_length``/``max_length``, so a
        ``minItems`` on a string would quietly become a string-length rule.
        JSON Schema ignores a keyword that does not apply to the instance type;
        a generator that honoured it anyway would be stricter than the schema,
        and one that dropped it would hide an authoring mistake. Refuse.
        """
        json_type = spec.get("type")
        types = set(json_type) if isinstance(json_type, list) else {json_type}
        for keywords, wanted in (
            (_STRING_CONSTRAINTS, "string"),
            (_ARRAY_CONSTRAINTS, "array"),
        ):
            misplaced = sorted(k for k in keywords if k in spec)
            if misplaced and wanted not in types:
                raise UnsupportedConstruct(
                    f"{prop}: {misplaced} apply to type {wanted!r}, and this "
                    f"property is {json_type!r}"
                )

    def _element(self, prop: str, spec: dict[str, Any], owner: str) -> str:
        """The annotation for an array item or a map value, constraints included.

        A bound on the element (``items: {minimum: 0}``) has no field to attach to,
        so it rides on the element type through ``Annotated``. Dropping it would
        emit a list or map more permissive than its schema.
        """
        if "oneOf" in spec:
            raise UnsupportedConstruct(
                f"{prop}: oneOf on an array item or map value is not modelled"
            )
        element, constraints = self._annotation(prop, spec, owner)
        if constraints:
            return f"Annotated[{element}, Field({', '.join(constraints)})]"
        return element

    def _one_of_annotation(self, prop: str, spec: dict[str, Any], owner: str) -> str:
        """Model ``oneOf`` over object shapes: exactly one branch must match.

        A pydantic union picks the best-matching member and stops; JSON Schema's
        ``oneOf`` also rejects a value that matches two. The validator emitted in
        :meth:`_emit_object` restores that half, so a payload ambiguous between
        two shapes is an error rather than whichever the union tried first.
        """
        branches = spec["oneOf"]
        if "anyOf" in spec or any(k in spec for k in ("$ref", "type", "enum")):
            raise UnsupportedConstruct(
                f"{prop}: oneOf must stand alone, not beside anyOf, $ref, type or enum"
            )
        if not isinstance(branches, list) or len(branches) < 2:
            raise UnsupportedConstruct(f"{prop}: oneOf needs at least two branches")
        names = []
        for index, branch in enumerate(branches):
            if "$ref" in branch and len(branch) == 1:
                names.append(self._ref_target(branch["$ref"]))
            elif _declares_object_properties(branch):
                names.append(
                    self._emit_object(
                        f"{owner}{_pascal(prop)}Option{index + 1}", branch
                    )
                )
            else:
                raise UnsupportedConstruct(
                    f"{prop}: oneOf branches must be $refs or objects with "
                    f"properties; branch {index + 1} is {branch!r}"
                )
        return " | ".join(names)

    def _one_of_validator(self, prop: str, union: str) -> str:
        """The exactly-one check for a ``oneOf`` property typed as *union*.

        It returns the branch instance that matched, so the union does not
        validate the value a second time.
        """
        options = union.replace(" | ", ", ")
        return (
            f'\n    @field_validator({prop!r}, mode="before")\n'
            f"    @classmethod\n"
            f"    def _one_of_{prop}(cls, v: Any) -> Any:\n"
            f"        matches = []\n"
            f"        for option in ({options},):\n"
            f"            try:\n"
            f"                matches.append(option.model_validate(v))\n"
            f"            except ValidationError:\n"
            f"                continue\n"
            f"        if len(matches) != 1:\n"
            f"            raise ValueError(\n"
            f'                f"{prop} must match exactly one of {options}; "\n'
            f'                f"it matched {{len(matches)}}"\n'
            f"            )\n"
            f"        return matches[0]\n"
        )

    def _anyof_validator(self, prop: str, spec: dict[str, Any]) -> str | None:
        """Model the one anyOf shape the contracts use: a const escape OR a range.

        `duration_ms` is `{anyOf: [{const: 0}, {minimum: 50, maximum: 30000}]}` --
        a disjoint domain that ge/le cannot express, because 0 is legal and 1..49
        is not. Emitting a validator keeps that rule in the generated model rather
        than widening it to 0..30000, which is what the obvious mapping does and
        what nothing downstream would catch.
        """
        branches = spec.get("anyOf")
        if not branches or _nullable_ref(spec) is not None:
            return None

        consts = [b["const"] for b in branches if "const" in b]
        ranges = [b for b in branches if "minimum" in b or "maximum" in b]
        if not consts or len(ranges) != 1:
            raise UnsupportedConstruct(f"{prop}: unsupported anyOf {branches!r}")

        lo, hi = ranges[0].get("minimum"), ranges[0].get("maximum")
        allowed = " or ".join(f"v == {c}" for c in consts)
        spelled = "/".join(str(c) for c in consts)
        return (
            f"\n    @field_validator({prop!r})\n"
            f"    @classmethod\n"
            f"    def _check_{prop}(cls, v: int) -> int:\n"
            f"        if {allowed}:\n"
            f"            return v\n"
            f"        if {lo} <= v <= {hi}:\n"
            f"            return v\n"
            f"        raise ValueError(\n"
            f'            "{prop} must be {spelled} or between {lo} and {hi}"\n'
            f"        )\n"
        )

    def _dependent_required_validator(
        self, name: str, spec: dict[str, Any]
    ) -> str | None:
        """Model ``dependentRequired``: if one property is present, another must be.

        Presence, not truthiness. ``model_fields_set`` is exactly the set of keys
        the payload carried, so an explicit ``null`` still counts as present --
        which is what JSON Schema means, and what the hand-written check in
        ``cyberwave-sim/control/locomotion_policy.py`` (``if minimums and ...``)
        gets wrong for a falsy value. Emitting the rule rather than dropping it
        is the difference between a model that enforces the contract and one that
        only looks like it does.
        """
        rules = spec.get("dependentRequired")
        if not rules:
            return None
        if not isinstance(rules, dict) or not all(
            isinstance(trigger, str)
            and isinstance(dependents, list)
            and dependents
            and all(isinstance(d, str) for d in dependents)
            for trigger, dependents in rules.items()
        ):
            raise UnsupportedConstruct(
                f"{name}: dependentRequired must map a property name to a "
                f"non-empty list of property names, got {rules!r}"
            )

        pairs = "".join(
            f"            ({json.dumps(trigger)}, {_py_str_tuple(dependents)}),\n"
            for trigger, dependents in sorted(rules.items())
        )
        return (
            '\n    @model_validator(mode="after")\n'
            f"    def _check_dependent_required(self) -> {name}:\n"
            '        """Schema `dependentRequired`: one key present requires another.\n'
            "\n"
            "        Presence, not truthiness -- `model_fields_set` is the set of\n"
            "        keys the payload carried, so an explicit null still counts.\n"
            '        """\n'
            "        for trigger, dependents in (\n"
            f"{pairs}"
            "        ):\n"
            "            if trigger not in self.model_fields_set:\n"
            "                continue\n"
            "            missing = [\n"
            "                d for d in dependents if d not in self.model_fields_set\n"
            "            ]\n"
            "            if missing:\n"
            "                raise ValueError("
            "f\"{trigger} requires {', '.join(missing)}\")\n"
            "        return self\n"
        )

    # -- class emission ----------------------------------------------------

    def _emit_object(
        self, name: str, spec: dict[str, Any], *, root: bool = False
    ) -> str:
        if unknown := _unmodelled(spec, root=root):
            raise UnsupportedConstruct(
                f"{name}: schema uses {unknown}, which this generator does not "
                "model. Generating anyway would emit a model more permissive "
                "than the contract it claims to implement."
            )
        if isinstance(spec.get("additionalProperties"), dict):
            # Declared properties plus a schema for the rest: pydantic's
            # extra="allow" would accept any extra value, dropping the rule.
            raise UnsupportedConstruct(
                f"{name}: additionalProperties as a schema is modelled only on an "
                "object without declared properties (a map)."
            )
        if name in self.emitted:
            return name
        # Reserve the name before recursing so a self-referential $def terminates.
        self.emitted[name] = name

        properties: dict[str, Any] = spec.get("properties", {})
        required = set(spec.get("required", []))

        fields: list[str] = []
        validators: list[str] = []

        # Required first, so the generated class reads like the schema's own list.
        for prop in sorted(properties, key=lambda p: (p not in required, p)):
            pspec = properties[prop]
            annotation, constraints = self._annotation(prop, pspec, name)
            validator = self._anyof_validator(prop, pspec)
            if validator:
                validators.append(validator)
            if "oneOf" in pspec:
                validators.append(self._one_of_validator(prop, annotation))

            if description := pspec.get("description"):
                constraints.append(f"description={description!r}")

            if prop in required:
                default = "..."
            elif "default" in pspec:
                default = repr(pspec["default"])
            else:
                # Absent is distinct from null: a field the payload omits stays
                # None here, and `exclude_none` on dump keeps it omitted rather
                # than writing an explicit null another consumer has to handle.
                if not annotation.endswith("| None"):
                    annotation = f"{annotation} | None"
                default = "None"

            if constraints:
                fields.append(
                    f"    {prop}: {annotation} = Field({default}, "
                    f"{', '.join(constraints)})"
                )
            else:
                fields.append(f"    {prop}: {annotation} = {default}")

        if dependent_required := self._dependent_required_validator(name, spec):
            validators.append(dependent_required)

        # additionalProperties is load-bearing, not incidental: an open root lets
        # a v2 payload carry fields this version has never heard of, and a model
        # that dropped them would silently strip another component's data on a
        # round-trip. `false` is equally deliberate where a schema states it.
        extra = "allow" if spec.get("additionalProperties") is not False else "forbid"

        title = spec.get("title", name)
        description = spec.get("description", "")
        body = "\n".join(fields) if fields else "    pass"

        # A $def usually carries neither title nor description, and emitting the
        # blank summary+body form for those produces a docstring ruff format
        # collapses -- which reads as generator drift to the freshness test. Emit
        # the form ruff would leave alone.
        if description:
            docstring = f'    """{title}\n\n    {description}\n    """\n'
        else:
            docstring = f'    """{title}"""\n'

        self.class_names.append(name)
        self.classes.append(
            f"class {name}(BaseModel):\n"
            f"{docstring}\n"
            f'    model_config = ConfigDict(extra="{extra}")\n\n'
            f"{body}\n" + "".join(validators)
        )
        return name

    def _emit_enum_root(self, name: str, spec: dict[str, Any]) -> None:
        """A vocabulary whose root is a closed set of strings.

        A ``RootModel`` rather than a bare ``Literal`` alias so the contract id
        still maps to something with ``model_validate``, like every other
        contract; a contract that ``$ref``s it uses the class as a field type.
        """
        if unknown := _unmodelled(spec, root=True):
            raise UnsupportedConstruct(
                f"{name}: schema uses {unknown}, which this generator does not model."
            )
        values = spec["enum"]
        if (
            spec.get("type") != "string"
            or not values
            or not all(isinstance(v, str) for v in values)
        ):
            raise UnsupportedConstruct(
                f"{name}: a root enum must be a non-empty list of strings with "
                'type "string"'
            )
        if len(set(values)) != len(values):
            raise UnsupportedConstruct(f"{name}: enum lists a value twice")
        literal = ", ".join(repr(v) for v in values)
        docstring = _class_docstring(spec, name)
        self.class_names.append(name)
        self.classes.append(
            f"class {name}(RootModel[Literal[{literal}]]):\n{docstring}"
        )

    def _emit_container_root(self, name: str, spec: dict[str, Any]) -> None:
        """A section whose root is a list, a shared vocabulary, or a map of free keys.

        ``Environment.settings.missions`` is stored as a list and
        ``twin_motion`` as a map keyed by twin uuid, so neither has a root object
        to hang properties on. A ``RootModel`` keeps the contract id mapping to
        something with ``model_validate``; the element type is built by the same
        code a property goes through, so its bounds are enforced, not widened.
        """
        if unknown := _unmodelled(spec, root=True):
            raise UnsupportedConstruct(
                f"{name}: schema uses {unknown}, which this generator does not model."
            )
        shape = {
            k: v
            for k, v in spec.items()
            if k not in _DOCUMENT_KEYWORDS | {"title", "description", "$defs"}
        }
        is_array = shape.get("type") == "array"
        if is_array and "items" not in shape:
            raise UnsupportedConstruct(f"{name}: array without items")
        annotation, constraints = self._annotation(
            "items" if is_array else "values", shape, name
        )
        if constraints:
            annotation = f"Annotated[{annotation}, Field({', '.join(constraints)})]"
        self.class_names.append(name)
        self.classes.append(
            f"class {name}(RootModel[{annotation}]):\n{_class_docstring(spec, name)}"
        )

    def run(self) -> str:
        self.root_class = _pascal(self.contract_id)
        if "enum" in self.schema:
            self._emit_enum_root(self.root_class, self.schema)
        elif _is_container_root(self.schema):
            self._emit_container_root(self.root_class, self.schema)
        else:
            self._emit_object(self.root_class, self.schema, root=True)
        # A $def the root never references is still part of the contract: a
        # JSON Lines contract (simulation.replay_trace.v1) describes its header as
        # the root and each record kind as a $def. Emitted after the root, so a
        # schema whose $defs are all referenced generates exactly as before.
        for def_name in sorted(self.defs):
            # Only a $def that declares object properties becomes a class. An
            # enum, a scalar or an array $def has no class to emit, and emitting
            # one anyway yields an empty extra="allow" model that accepts
            # anything -- the silent widening this generator exists to refuse.
            if _declares_object_properties(self.defs[def_name]):
                self._emit_object(_pascal(def_name), self.defs[def_name])
        body = "\n\n".join(self.classes)

        # Emit only the imports the output actually uses. Generated code is
        # committed and linted like any other, so an unused import is a CI
        # failure rather than cosmetic -- and conditioning on the body is more
        # honest than a fixed block that happens to fit the widest schema.
        typing_names = [n for n in ("Annotated", "Any", "Literal") if n in body]
        pydantic_names = [
            n
            for n in (
                "BaseModel",
                "ConfigDict",
                "Field",
                "RootModel",
                "ValidationError",
                "field_validator",
                "model_validator",
            )
            if n in body
        ]
        scalar_names = [n for n in ("Boolean", "Integer", "Number") if n in body]

        imports = (
            [f"from typing import {', '.join(typing_names)}"] if typing_names else []
        )
        imports.append(f"from pydantic import {', '.join(pydantic_names)}")
        if scalar_names:
            imports.append(
                "from cyberwave_contracts.models._scalars import "
                f"{', '.join(scalar_names)}"
            )

        imports.extend(self.imports[target] for target in sorted(self.imports))
        self.source = (
            f"# !! GENERATED from {self.contract_id}.schema.json -- do not edit.\n\n"
            "from __future__ import annotations\n\n"
            + "\n\n".join(imports)
            + "\n\n\n"
            + body
            + "\n"
        )
        return self.source


def generate(schema: dict[str, Any]) -> str:
    return Generator(schema).run()


def _module_stem(contract_id: str) -> str:
    """The module a contract's model lives in. One rule, used by every writer."""
    return contract_id.replace(".", "_")


def _run_all() -> dict[str, Generator]:
    """Run the generator over every shipped schema, keyed by contract id."""
    generators = {}
    paths = [*SCHEMAS_DIR.glob("*.schema.json"), *SECTIONS_DIR.glob("*.schema.json")]
    for path in sorted(paths, key=lambda p: p.name):
        generator = Generator(json.loads(path.read_text(encoding="utf-8")))
        generator.run()
        generators[generator.contract_id] = generator
    return generators


#: Prose for the generated package __init__, quotes added at render time. Held
#: here rather than hand-edited in the output, which is the whole reason that file
#: used to be written by hand.
_INIT_DOCSTRING = """Pydantic models generated from the contract schemas in ``cyberwave_contracts/schemas``.

Generated, not written -- this file included: run ``make -C cyberwave-contracts
models``. A model here cannot drift from the schema it came from, which is the
whole reason it exists -- the backend's ``test_contract_conformance.py`` measures
the hand-written checks against these and fails on any undeclared disagreement.

Import the model, never re-implement the rule it carries.
"""


def render_init(generators: dict[str, Generator]) -> str:
    """The ``models/__init__.py`` source for *generators*.

    Every name in it is something the generator already computed, so the
    re-export list, the contract-id mapping and ``__all__`` cannot fall behind
    the modules beside them.
    """
    ordered = sorted(generators.items())
    owners: dict[str, str] = {}
    for contract_id, generator in ordered:
        for name in generator.class_names:
            other = owners.setdefault(name, contract_id)
            if other != contract_id:
                # The index flattens every module into one namespace, so the second
                # import would silently replace the first. Rename one `$defs` entry.
                raise UnsupportedConstruct(
                    f"class {name} is generated by both {other} and {contract_id}"
                )
    quote = '"""'
    imports = "\n".join(
        f"from cyberwave_contracts.models.{_module_stem(contract_id)} import ("
        + "".join(f"\n    {name}," for name in sorted(generator.class_names))
        + "\n)"
        for contract_id, generator in ordered
    )
    mapping = "".join(
        f"\n    {json.dumps(contract_id)}: {generator.root_class},"
        for contract_id, generator in ordered
    )
    exported = sorted(
        {name for generator in generators.values() for name in generator.class_names}
        | {"MODELS_BY_CONTRACT_ID"}
    )
    all_block = "".join(f"\n    {json.dumps(name)}," for name in exported)
    return (
        f"{quote}{_INIT_DOCSTRING}{quote}\n\n"
        f"{imports}\n\n"
        "#: Contract id -> its root model. Keyed so a caller can walk the manifest\n"
        "#: and find the model for each indexed contract without a second mapping\n"
        "#: to keep in step with it.\n"
        f"MODELS_BY_CONTRACT_ID = {{{mapping}\n}}\n\n"
        f"__all__ = [{all_block}\n]\n"
    )


def generate_all() -> dict[str, str]:
    """Return {filename: source} for every file ``make models`` writes."""
    generators = _run_all()
    sources = {
        f"{_module_stem(contract_id)}.py": generator.source
        for contract_id, generator in generators.items()
    }
    sources["__init__.py"] = render_init(generators)
    return sources


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(generate(json.loads(Path(sys.argv[1]).read_text())))
    else:
        out = Path(__file__).resolve().parent / "models"
        out.mkdir(exist_ok=True)
        for filename, source in sorted(generate_all().items()):
            (out / filename).write_text(source)
            print(f"  models/{filename}")
