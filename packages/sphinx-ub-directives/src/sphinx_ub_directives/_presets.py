"""Directive presets: ``[parse.directive_presets.<name>]`` (contract §3).

Once per build, before any document is read, every entry is checked (§3.1-§3.3), every
base class is snapshotted, and each accepted preset is registered as a subclass of its
base (§3.5). With sphinx-needs loaded that is at ``env-before-read-docs``, after
sphinx-needs has built THIS build's schema (a need type's options include the fields and
links declared on that type); without it, at ``builder-inited``. Both come after every
extension's ``config-inited``, so need types and sphinx-design's directives are
registered.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from importlib import import_module
from typing import Any, Final, cast

from docutils.parsers.rst import Directive, directives
from sphinx.application import Sphinx

from ub_project.project import render_path

from . import _refusal
from ._config import resolved
from ._log import at, warn

#: The keys an entry may have.
ENTRY_KEYS = frozenset(
    {"base", "description", "argument", "options", "append_options", "force_options"}
)
#: The option tables, in the order they are checked (§3.3).
VERBS = ("options", "append_options", "force_options")
Converter = Callable[[Any], Any]


@dataclass
class Base:
    """What a preset is based on."""

    #: The name the base is registered under (the need type, or the directive's name).
    name: str
    #: The class registered under it, snapshotted before any preset is registered.
    cls: type[Directive]
    #: Whether the base is a need type.
    need_type: bool = False
    #: The domain the base was found in, if any (a self-preset is registered there).
    domain: str | None = None


@dataclass
class Preset:
    """One accepted preset."""

    name: str
    base: Base
    self_preset: bool
    argument: str | None
    texts: dict[str, dict[str, str]] = field(default_factory=dict)


def _lookup_docutils(name: str) -> type[Directive] | None:
    """The docutils-registered directive ``name`` (lower case), loading a lazy built-in."""
    registry = cast("dict[str, Any]", getattr(directives, "_directives"))  # noqa: B009
    registered = registry.get(name)
    if registered is not None:
        return cast("type[Directive]", registered)
    lazy_registry = cast(
        "dict[str, tuple[str, str]]",
        getattr(directives, "_directive_registry"),  # noqa: B009
    )
    lazy = lazy_registry.get(name)
    if lazy is None:
        return None
    module_name, class_name = lazy
    try:
        module = import_module(f"docutils.parsers.rst.directives.{module_name}")
    except ImportError:
        return None
    found = getattr(module, class_name, None)
    return cast("type[Directive] | None", found)


def lookup(app: Sphinx, name: str) -> tuple[type[Directive], str | None] | None:
    """The directive ``name`` resolves to in a Sphinx build, and its domain: a qualified
    name in its domain; otherwise the primary domain, then ``std``, then docutils'
    registry -- the order Sphinx's own lookup takes."""
    name = name.lower()
    env = app.env
    if ":" in name:
        domain_name, _, local = name.partition(":")
        try:
            domain = env.get_domain(domain_name)
        except Exception:
            return None
        local_found = domain.directive(local)
        if local_found is None:
            return None
        return cast("type[Directive]", local_found), domain_name
    primary = str(app.config.primary_domain or "")
    for domain_name in dict.fromkeys([primary, "std"]):
        if not domain_name:
            continue
        try:
            domain = env.get_domain(domain_name)
        except Exception:
            continue
        in_domain = domain.directive(name)
        if in_domain is not None:
            return cast("type[Directive]", in_domain), domain_name
    found = _lookup_docutils(name)
    return (found, None) if found is not None else None


#: The qualifier of a need type's directive in sphinx-needs' ``need`` domain.
NEED_QUALIFIER: Final = "need:"


def reserved(name: str) -> bool:
    """Whether ``name`` starts with ``need:`` (compared ignoring case): the qualified
    directive of a need type, ``need:<type>``, so no NEW directive name -- a preset's
    (§3.2.7) or a declared template's (§5.1) -- may be such a name, whether or not the
    type exists or sphinx-needs is loaded. A self-preset ``need:<type>`` is not new: it
    gives that need type defaults."""
    return name.lower().startswith(NEED_QUALIFIER)


def reserved_message(name: str, what: str) -> str:
    """Why ``name``, a new directive name that is no directive yet, cannot be ``what``'s
    (one wording for presets and declared templates)."""
    return (
        f"{name!r} starts with {NEED_QUALIFIER!r}, which is kept for need types "
        f"({NEED_QUALIFIER}<type>); {what} cannot take that name"
    )


def need_types(app: Sphinx) -> list[str]:
    """The need types' directive names, from sphinx-needs' public API (empty when it is
    not loaded)."""
    if "sphinx_needs" not in app.extensions:
        return []
    from sphinx_needs.api import get_need_types

    return [str(t) for t in get_need_types(app)]


def _resolver() -> Callable[[Sphinx, str, str], str | None] | None:
    """sphinx-needs' public ``resolve_need_option`` (9.2 and later), or ``None`` for an
    older sphinx-needs, whose need types are then no preset base (§3.2)."""
    api = import_module("sphinx_needs.api")
    resolve = getattr(api, "resolve_need_option", None)
    return (
        cast("Callable[[Sphinx, str, str], str | None]", resolve)
        if callable(resolve)
        else None
    )


def _need_option(app: Sphinx, need_type: str, name: str) -> str | None:
    """The option of need type ``need_type`` that ``name`` names, by its DECLARED name, or
    ``None`` when the type's directive matches no such option (§3.3.3): sphinx-needs'
    public ``resolve_need_option``, which answers as the need directive matches a written
    option (exactly, else ignoring case).

    The one place this package asks sphinx-needs about a need type's options. Called only
    once this build's schema exists (presets register at ``env-before-read-docs`` priority
    600, §3.5), and only for a base that :func:`need_types` lists.

    :raises RuntimeError: Before this build's schema exists (sphinx-needs' own guard).
    """
    resolve = _resolver()
    if resolve is None:
        msg = "need-type presets need sphinx-needs 9.2 or later"
        raise RuntimeError(msg)
    try:
        return resolve(app, need_type, name)
    except ValueError as error:
        # every call site passes a type need_types() listed
        msg = f"{need_type!r} is no need type of this project"
        raise AssertionError(msg) from error


def float_text(value: float) -> str:
    """A float as option text (§3.1.1): the shortest decimal that reads back as the same
    float, with no exponent, and ``.0`` appended when it is integral."""
    text = format(Decimal(repr(value)), "f")
    return text if "." in text else f"{text}.0"


def _text(value: object, converter: Converter | None) -> str | None:
    """A TOML scalar as option text (§3.1.1), or ``None`` when it cannot be one."""
    if isinstance(value, bool):
        if converter is directives.flag:
            return "" if value else None
        return "true" if value else "false"
    if isinstance(value, float):
        return float_text(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    return None


class Resolver:
    """The once-per-build check of every entry (§3.1-§3.3)."""

    def __init__(self, app: Sphinx, table: Mapping[str, Any], file: str | None) -> None:
        self.app = app
        self.table = table
        self.location = file
        self.types = need_types(app)
        #: the template directives of the project (§3.2.5: none is a preset base)
        self.template_names = {"ub-template"} | {
            str(n).lower() for n in resolved(app)["directive_templates"]
        }

    def warn(self, code: str, segments: Iterable[str], message: str) -> None:
        warn(code, render_path(tuple(segments)), message, location=self.location)

    def base_of(self, name: str, base: str) -> Base | str:
        """The base an entry names, or why it names none."""
        # a need type is also written ``need:<type>`` (sphinx-needs' ``need`` domain)
        qualified = base.lower().startswith(NEED_QUALIFIER)
        typed = base[len(NEED_QUALIFIER) :] if qualified else base
        exact = [t for t in self.types if t == typed]
        if exact and exact[0] != exact[0].lower():
            return (
                f"the need type {typed!r} is spelled with upper-case letters, which a "
                "Sphinx build cannot use as a directive, so it is no preset base"
            )
        lowered = [t for t in self.types if t == typed.lower()]
        if lowered:
            if _resolver() is None:
                return (
                    f"{base!r} is a need type, and need-type presets need sphinx-needs "
                    "9.2 or later"
                )
            cls = _lookup_docutils(lowered[0])
            # the need directive sphinx-needs' ``need`` domain serves for the type (none
            # from a sphinx-needs that has no such domain)
            in_domain = lookup(self.app, f"{NEED_QUALIFIER}{lowered[0]}")
            if in_domain is not None and not qualified and name.lower() == base.lower():
                # a self-preset gives the directive its name resolves to defaults
                # (§3.2.3): where the bare name is not the need's (directive_name
                # "yield" or "qualified"), that is the other directive, or none
                bare = lookup(self.app, lowered[0])
                if bare is None:
                    return (
                        f"the bare directive {lowered[0]!r} is not the need type's (its "
                        "directive_name), and no other directive has the name; a "
                        "preset of the need type names the base "
                        f"'{NEED_QUALIFIER}{lowered[0]}'"
                    )
                if not issubclass(in_domain[0], bare[0]):
                    # another directive (a domain's adapter is never the need's base)
                    return Base(lowered[0], bare[0], domain=bare[1])
            if in_domain is not None and (
                qualified or cls is None or not issubclass(in_domain[0], cls)
            ):
                # qualified, or the bare name is not the need's (the type's
                # directive_name is "yield" or "qualified"): the need is the domain's
                cls = in_domain[0]
            if cls is not None:
                return Base(
                    lowered[0],
                    cls,
                    need_type=True,
                    domain=NEED_QUALIFIER[:-1] if qualified else None,
                )
        if base.lower() in self.template_names:
            return f"{base!r} is a template directive, which is no preset base"
        found = lookup(self.app, base)
        if found is None:
            return f"{base!r} names no directive this project knows"
        cls, domain = found
        if getattr(cls, _refusal.TEMPLATE_MARKER, False):
            return f"{base!r} is a template directive, which is no preset base"
        return Base(base.lower(), cls, domain=domain)

    def taken(self, name: str) -> bool:
        """Whether ``name`` is already a directive of the project: a need type's, bare or
        ``need:``-qualified, or any directive Sphinx resolves."""
        lowered = name.lower()
        typed = lowered.removeprefix(NEED_QUALIFIER)
        return any(t.lower() == typed for t in self.types) or (
            lookup(self.app, lowered) is not None
        )

    def resolve(self) -> list[Preset]:
        """Every accepted preset, each failure reported once at its path."""
        prefix = ("parse", "directive_presets")
        names = sorted(self.table)
        # [A6] names compare case-insensitively: the first spelling in key order is
        # used, and ONE finding is reported at the second
        groups: dict[str, list[str]] = {}
        for name in names:
            groups.setdefault(name.lower(), []).append(name)
        kept = []
        for spellings in groups.values():
            kept.append(spellings[0])
            if len(spellings) > 1:
                self.warn(
                    "directive_preset_name_taken",
                    (*prefix, spellings[1]),
                    f"presets {', '.join(map(repr, spellings))} differ only in case, and "
                    f"directive names do not; {spellings[0]!r} is used",
                )
        entries: dict[str, Mapping[str, Any]] = {}
        for name in kept:
            entry = self.table[name]
            path = (*prefix, name)
            if not isinstance(entry, Mapping):
                self.warn(
                    "directive_preset_invalid_value",
                    path,
                    f"the preset {name!r} is not a table",
                )
                continue
            problems = False
            for key in sorted(entry):
                if key not in ENTRY_KEYS:
                    self.warn(
                        "directive_preset_unknown_key",
                        (*path, key),
                        f"{key!r} is not a preset key (one of "
                        f"{', '.join(sorted(ENTRY_KEYS))}); it is ignored",
                    )
            for key in ("base", "description"):
                if key in entry and not isinstance(entry[key], str):
                    self.warn(
                        "directive_preset_invalid_value",
                        path,
                        f"the preset {name!r}: {key} must be a string",
                    )
                    problems = True
            for verb in VERBS:
                if verb in entry and not isinstance(entry[verb], Mapping):
                    self.warn(
                        "directive_preset_invalid_value",
                        path,
                        f"the preset {name!r}: {verb} must be a table",
                    )
                    problems = True
            if problems:
                continue
            base = entry.get("base")
            if not isinstance(base, str) or not base.strip():
                self.warn(
                    "directive_preset_unknown_base",
                    path,
                    f"the preset {name!r} names no base",
                )
                continue
            entries[name] = entry
        # which names a preset may take: [A5] needs to know the accepted non-self names
        self_names = {
            n for n, e in entries.items() if n.lower() == str(e["base"]).strip().lower()
        }
        free = {
            n.lower()
            for n in entries
            if n not in self_names and not reserved(n) and not self.taken(n)
        }
        presets = []
        # [A4] every base is resolved (snapshotted) before anything is registered
        for name, entry in entries.items():
            preset = self.check(name, entry, name in self_names, free)
            if preset is not None:
                presets.append(preset)
        return presets

    def check(
        self,
        name: str,
        entry: Mapping[str, Any],
        self_preset: bool,
        free: set[str],
    ) -> Preset | None:
        path = ("parse", "directive_presets", name)
        base_name = str(entry["base"]).strip()
        if not self_preset and base_name.lower() in free:
            self.warn(
                "directive_preset_base_is_preset",
                (*path, "base"),
                f"the base {base_name!r} is another preset; presets do not chain",
            )
            return None
        base = self.base_of(name, base_name)
        if isinstance(base, str):
            self.warn("directive_preset_unknown_base", (*path, "base"), base)
            return None
        if not self_preset and self.taken(name):
            self.warn(
                "directive_preset_name_taken",
                path,
                f"{name!r} is already a directive of this project; a preset of that "
                f"name would replace it (name it as its base, {name!r}, for defaults)",
            )
            return None
        if not self_preset and reserved(name):
            # a need: name no directive has yet (§3.2.7)
            self.warn(
                "directive_preset_name_taken", path, reserved_message(name, "a preset")
            )
            return None
        ok = True
        spec = base.cls.option_spec
        seen: dict[str, str] = {}
        texts: dict[str, dict[str, str]] = {verb: {} for verb in VERBS}
        for verb in VERBS:
            for key in sorted(entry.get(verb, {})):
                value = entry[verb][key]
                where = (*path, verb, key)
                # a need type's key is its option's DECLARED name (§3.3.3); any other
                # base's key is the option as written
                option = (
                    _need_option(self.app, base.name, key) or key
                    if base.need_type
                    else key
                )
                if option in seen:
                    self.warn(
                        "directive_preset_option_conflict",
                        where,
                        f"{key!r} is already in {seen[option]}",
                    )
                    ok = False
                    continue
                seen[option] = verb
                if (base.need_type and option == "id") or (
                    not base.need_type and key == "name" and spec and "name" in spec
                ):
                    self.warn(
                        "directive_preset_identity_option",
                        where,
                        f"{key!r} identifies each use; a preset cannot set it",
                    )
                    ok = False
                    continue
                converter = self.converter(base, key)
                if converter is None:
                    self.warn(
                        "directive_preset_unknown_option",
                        where,
                        f"the base {base.name!r} has no option {key!r}",
                    )
                    ok = False
                    continue
                if verb == "append_options" and not (
                    key == "class" or key.startswith("class-")
                ):
                    self.warn(
                        "directive_preset_append_not_list",
                        where,
                        f"append_options is for class options only, not {key!r}",
                    )
                    ok = False
                    continue
                text = _text(value, converter)
                if text is None:
                    why = (
                        "a flag cannot be switched off by a preset"
                        if value is False
                        else "a value must be a string, boolean or number"
                    )
                    self.warn("directive_preset_invalid_value", where, why)
                    ok = False
                    continue
                if not base.need_type:
                    try:
                        converter(
                            text if converter is directives.flag else text or None
                        )
                    except (ValueError, TypeError, AttributeError) as error:
                        self.warn(
                            "directive_preset_invalid_value",
                            where,
                            f"{text!r} is not a value of {key!r}: {error}",
                        )
                        ok = False
                        continue
                texts[verb][option] = text
        argument = entry.get("argument")
        argument_text: str | None = None
        if argument is not None:
            if isinstance(argument, bool) or not isinstance(
                argument, str | int | float
            ):
                self.warn(
                    "directive_preset_invalid_value",
                    (*path, "argument"),
                    "argument must be a string or a number",
                )
                ok = False
            else:
                argument_text = str(argument).strip() or None
                if argument_text is not None and (
                    base.cls.required_arguments + base.cls.optional_arguments == 0
                ):
                    self.warn(
                        "directive_preset_argument_not_accepted",
                        (*path, "argument"),
                        f"the base {base.name!r} takes no argument",
                    )
                    ok = False
        if not ok:
            return None
        return Preset(name, base, self_preset, argument_text, texts)

    def converter(self, base: Base, key: str) -> Converter | None:
        """The base's converter for option ``key``, or ``None`` when it takes no such
        option."""
        if base.need_type:
            known = _need_option(self.app, base.name, key) is not None
            return (lambda text: text) if known else None
        spec = base.cls.option_spec
        if not spec:
            return None
        try:
            return cast("Converter", spec[key])
        except KeyError:
            return None


def _option_spec(base_spec: Any, forced: Iterable[str]) -> Any:
    """[A2] A mapping that behaves as the base's, except that the FORCED keys map to
    ``unchanged`` -- so an authored value the base would reject still reaches ``run()``
    and is reported as forced. A subclass of the base's own mapping type, so sphinx-needs'
    ``DummyOptionSpec`` keeps accepting any key."""
    forced_keys = frozenset(forced)
    parent: type[dict[str, Any]] = type(base_spec) if base_spec is not None else dict

    def getitem(self: dict[str, Any], key: str) -> Any:
        if key in forced_keys:
            return directives.unchanged
        return parent.__getitem__(self, key)

    def contains(self: dict[str, Any], key: object) -> bool:
        return key in forced_keys or parent.__contains__(self, key)

    def get(self: dict[str, Any], key: str, default: Any = None) -> Any:
        return getitem(self, key) if contains(self, key) else default

    forced_spec = type(
        "ForcedSpec",
        (parent,),
        {
            "__getitem__": getitem,
            "__contains__": contains,
            "get": get,
            "__bool__": lambda self: True,
        },
    )
    return forced_spec(base_spec or {})


def _calls_generative_run(run: Callable[..., Any]) -> Callable[..., Any]:
    """``run``, marked as calling its base's ``run`` for sphinx-needs where sphinx-needs
    is imported (a generative base is one of its classes), whichever of its modules came
    first; else, or before sphinx-needs 9.5.0, as it is: a project without sphinx-needs
    imports nothing of it for a preset."""
    if "sphinx_needs" not in sys.modules:
        return run
    mark = getattr(import_module("sphinx_needs.api"), "calls_generative_run", None)
    return run if mark is None else mark(run)


def preset_class(preset: Preset) -> type[Directive]:
    """The directive class a preset is registered as (§3.5)."""
    base = preset.base
    base_spec = base.cls.option_spec
    defaults, appends, forced = (preset.texts[verb] for verb in VERBS)
    attrs: dict[str, Any] = {}
    if preset.argument is not None:
        attrs["required_arguments"] = 0
        attrs["optional_arguments"] = max(
            1, base.cls.required_arguments + base.cls.optional_arguments
        )
        attrs["final_argument_whitespace"] = base.cls.final_argument_whitespace
    if forced:
        attrs["option_spec"] = _option_spec(base_spec, forced)

    def converter(key: str) -> Converter:
        if base.need_type or not base_spec:
            return lambda text: text
        return cast("Converter", base_spec[key])

    def convert(key: str, text: str) -> Any:
        conv = converter(key)
        if conv is directives.flag:
            return conv(None)
        return conv(text or None)

    def run(self: Directive) -> Any:
        if not self.arguments and preset.argument is not None:
            self.arguments = [preset.argument]
        # each written option by the option it names: for a need type, its declared name
        # (§3.3.3), so a written ``:priority:`` and a preset's ``Priority`` are one option
        written: dict[str, str] = {}
        for name in self.options:
            option = name
            if base.need_type:
                # the build's application, never the deprecated ``env.app``
                from ._templates import app_of

                option = _need_option(app_of(), base.name, name) or name
            written.setdefault(option, name)
        for key in sorted({*defaults, *appends, *forced}):
            if key in defaults:
                if key not in written:
                    self.options[key] = convert(key, defaults[key])
            elif key in appends:
                existing = self.options.get(key) or []
                self.options[key] = [*convert(key, appends[key]), *existing]
            else:
                if key in written:
                    # the written spelling goes, so the need directive sees one option
                    del self.options[written[key]]
                    owner = (
                        f"the project defaults for {base.name!r} "
                        f"([parse.directive_presets.{preset.name}])"
                        if preset.self_preset
                        else f"the preset {preset.name!r}"
                    )
                    warn(
                        "preset_forced_option",
                        preset.name.lower(),
                        f"the option {key!r} is fixed by {owner} to {forced[key]!r}; "
                        "the value written here is not used",
                        location=at(self),
                    )
                self.options[key] = convert(key, forced[key])
        self.name = base.name
        if base.name.lower() == "video" and _refusal.refuses_video(self):
            return []
        return base.cls.run(self)

    # the base decides in imported content: a preset of a generative directive is
    # refused by its base's run, with its options and name set (sphinx-needs#2658)
    attrs["run"] = _calls_generative_run(run)
    # what the output refusal judges a preset by (§7.10): its base, with its merged options
    attrs[_refusal.PRESET_BASE] = base.name
    attrs[_refusal.PRESET_KEYS] = frozenset({*defaults, *forced})
    attrs[_refusal.PRESET_ARGUMENT] = preset.argument is not None
    safe = re.sub(r"\W", "_", preset.name)
    cls = type(f"Preset_{safe}", (base.cls,), attrs)
    assert issubclass(cls, Directive)
    return cls


def register_early(app: Sphinx) -> None:
    """``builder-inited``: register the presets now when sphinx-needs is not loaded."""
    if "sphinx_needs" not in app.extensions:
        register(app)


def register_with_needs(app: Sphinx, *_args: Any) -> None:
    """``env-before-read-docs``, after sphinx-needs' ``create_schema`` (priority 500): with
    sphinx-needs loaded, its schema is now this build's, so register the presets."""
    if "sphinx_needs" in app.extensions:
        register(app)


def register(app: Sphinx) -> None:
    """Check every entry and register the accepted presets (before any document is read:
    see the module docstring for when)."""
    reading = resolved(app)
    table = reading["directive_presets"]
    # process state: a build without presets must not see a previous build's (D12), and
    # a second build of the same application judges and registers its presets afresh
    _unregister_previous()
    _REGISTERED[:] = []
    if not table:
        return
    source = reading["sources"].get("directive_presets") or reading["file"]
    presets = Resolver(app, table, source).resolve()
    # [A4] the classes are built from the snapshotted bases before registering any
    classes = [(preset, preset_class(preset)) for preset in presets]
    _REGISTERED[:] = []
    for preset, cls in classes:
        if preset.self_preset and preset.base.domain is not None:
            domain = preset.base.domain
            local = preset.base.name.removeprefix(f"{domain}:")
            app.add_directive_to_domain(domain, local, cls, override=True)
            # the build's domain was made from the registry before the presets were
            # registered, so it is given the preset as Sphinx gives a new one the
            # registry's directives; its cache of what it served goes with it
            live = app.env.get_domain(domain)
            _DOMAIN_REGISTERED.append((live, local, live.directives.get(local), cls))
            _serve(live, local, cls)
        else:
            app.add_directive(preset.name.lower(), cls, override=preset.self_preset)
            _REGISTERED.append((preset.name.lower(), cls, source, preset.self_preset))


def _serve(domain: Any, name: str, cls: type[Directive] | None) -> None:
    """Make the build's ``domain`` serve ``cls`` as its directive ``name`` (none when
    ``cls`` is ``None``), dropping what it cached for the name."""
    if cls is None:
        domain.directives.pop(name, None)
    else:
        domain.directives[name] = cls
    # Sphinx's per-domain cache of the adapter it served for the name
    cache = getattr(domain, "_directive_cache", None)
    if isinstance(cache, dict):
        cache.pop(name, None)


def _unregister_previous() -> None:
    """Take this package's own preset directives of a previous build out of the docutils
    registry, where they are still registered when the same application builds again: a
    new name is removed, so it is not taken by itself; a self-preset's base gets back the
    original class it wrapped, so the snapshot is not of the old preset. An entry another
    extension (or a test application's cleanup) has since replaced is left alone."""
    registry = cast("dict[str, Any]", getattr(directives, "_directives"))  # noqa: B009
    for name, cls, _file, self_preset in _REGISTERED:
        if registry.get(name) is not cls:
            continue
        if self_preset:
            registry[name] = cls.__mro__[1]
        else:
            del registry[name]
    # a domain's self-preset: the build's domain serves what it served before
    for domain, name, original, cls in reversed(_DOMAIN_REGISTERED):
        if domain.directives.get(name) is cls:
            _serve(domain, name, original)
    _DOMAIN_REGISTERED[:] = []


#: The self-presets of a domain's directive this build: the build's domain, the
#: directive's name in it, what the domain served before, and the preset.
_DOMAIN_REGISTERED: list[tuple[Any, str, type[Directive] | None, type[Directive]]] = []

#: The presets registered in the docutils registry this build, each with its source and
#: whether it is a self-preset (§3.4.7).
_REGISTERED: list[tuple[str, type[Directive], str | None, bool]] = []


def check_replaced(app: Sphinx, *_args: Any) -> None:
    """``env-before-read-docs``, after the presets are registered: warn once per preset
    whose directive another extension registered over it since (§3.4.7) -- a self-preset's
    defaults are then not applied, and a new name is the other extension's directive. It
    runs in both registration modes (§3.5)."""
    registry = cast("dict[str, Any]", getattr(directives, "_directives"))  # noqa: B009
    for name, cls, file, self_preset in _REGISTERED:
        if registry.get(name) is not cls:
            lost = (
                "the project defaults of this self-preset are not applied"
                if self_preset
                else "this preset is not used"
            )
            warn(
                "preset_base_replaced",
                render_path(("parse", "directive_presets", name)),
                f"another extension registered {name!r} after the presets were, so {lost}",
                location=file,
            )
