"""Validation des saisies, compatible avec les deux générations de Pydantic.

Le serveur (image Docker) utilise Pydantic 2. L'application Android embarque le même code Python,
mais le cœur compilé de Pydantic 2 n'existe pas pour Android : elle utilise Pydantic 1, écrit
entièrement en Python. Les modules importent donc `BaseModel`, `Field` et `field_validator` d'ici
(écriture Pydantic 2), jamais de `pydantic` directement."""
import pydantic

PYDANTIC_1 = pydantic.VERSION.startswith("1.")

if not PYDANTIC_1:
    from pydantic import BaseModel, Field, field_validator
else:
    from typing import get_origin

    def Field(default=..., *, pattern=None, min_length=None, max_length=None, **options):  # noqa: N802 - même nom que Pydantic
        """`pattern` s'appelait `regex` ; pour une liste, les longueurs s'appelaient `min_items`/`max_items`
        (choisi par `_lists` ci-dessous, qui connaît le type du champ)."""
        if "default_factory" not in options:
            options["default"] = default
        info = pydantic.Field(regex=pattern, **options)
        info.extra["_lengths"] = (min_length, max_length)
        return info

    class _Lists(type(pydantic.BaseModel)):
        def __new__(mcs, name, bases, namespace, **options):
            for field, annotation in namespace.get("__annotations__", {}).items():
                info = namespace.get(field)
                if isinstance(info, pydantic.fields.FieldInfo) and "_lengths" in info.extra:
                    low, high = info.extra.pop("_lengths")
                    kinds = [annotation, *getattr(annotation, "__args__", ())]
                    if any(get_origin(k) in (list, set, tuple) for k in kinds):
                        info.min_items, info.max_items = low, high
                    else:
                        info.min_length, info.max_length = low, high
            return super().__new__(mcs, name, bases, namespace, **options)

    class BaseModel(pydantic.BaseModel, metaclass=_Lists):
        @classmethod
        def validate(cls, value):
            if not isinstance(value, (dict, cls)):  # Pydantic 1 lirait une liste vide comme un objet vide
                raise pydantic.errors.DictError()
            return super().validate(value)

        def model_dump(self, **options):
            return self.dict(**options)

    def field_validator(*fields):
        def decorate(function):
            return pydantic.validator(*fields, allow_reuse=True)(function)
        return decorate


# Pydantic 1 → codes de Pydantic 2, seuls connus des messages d'erreur (app/api_v4.py) et du front.
_CODES = {
    "value_error.missing": "missing", "value_error.jsondecode": "json_invalid",
    "value_error.any_str.max_length": "string_too_long", "value_error.any_str.min_length": "string_too_short",
    "value_error.str.regex": "string_pattern_mismatch", "value_error.const": "literal_error",
    "value_error.number.not_ge": "greater_than_equal", "value_error.number.not_le": "less_than_equal",
    "value_error.number.not_gt": "greater_than", "value_error.number.not_lt": "less_than",
    "value_error.list.max_items": "too_long", "value_error.list.min_items": "too_short",
    "type_error.integer": "int_parsing", "type_error.float": "float_parsing", "type_error.bool": "bool_parsing",
    "type_error.list": "list_type", "type_error.dict": "model_attributes_type",
}
_LIMITS = {"greater_than_equal": "ge", "less_than_equal": "le", "greater_than": "gt", "less_than": "lt",
           "string_too_long": "max_length", "string_too_short": "min_length", "too_long": "max_length",
           "too_short": "min_length"}


def errors(found):
    """Erreurs de validation aux codes de Pydantic 2, quelle que soit la version installée."""
    if not PYDANTIC_1:
        return found
    result = []
    for error in found:
        code = _CODES.get(error.get("type"), error.get("type"))
        context = dict(error.get("ctx") or {})
        if code in _LIMITS and "limit_value" in context:
            context[_LIMITS[code]] = context["limit_value"]
        if code == "literal_error":
            context["expected"] = ", ".join(repr(v) for v in context.get("permitted", ()))
        message = error.get("msg")
        if code in ("too_long", "too_short"):  # Pydantic 1 ne donne pas le nombre reçu
            message = f"{context.get('limit_value')} au {'maximum' if code == 'too_long' else 'minimum'}"
        result.append({**error, "type": code, "ctx": context, "msg": message})
    return result
