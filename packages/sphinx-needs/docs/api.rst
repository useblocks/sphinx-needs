.. _api:

Python API
==========

.. page-summary::

   The Python API other Sphinx extensions use with Sphinx-Needs -- what is public and stable, adding
   configuration, reading it, creating needs, events, exceptions, and reading needs and their views --
   and how to migrate from ``add_need``.

**Sphinx-Needs** provides an open API for other Sphinx-extensions to provide specific need-types, create needs or
make usage of the filter possibilities.

The API allows the injection of extra configuration, but
does not support manipulation of it (e.g remove need types),
to keep the final configuration transparent for the Sphinx project authors.

.. _api_public:

What is public
--------------

A project or an extension may rely on the documented surface of Sphinx-Needs: its
configuration, its directives and their options, the filter names (``c.*`` included), the
``needs.json`` format, and the Python API this page documents (``create_need``,
``resolve_need_option`` and reading the configuration through ``NeedsSphinxConfig`` among
it). A name in it -- a configuration key, a directive or an option, a filter name, a
``needs.json`` key, a documented function, class, argument or attribute -- is renamed or
removed only after a deprecation: a ``needs.deprecated`` Sphinx warning (which
``suppress_warnings`` silences) or a Python ``DeprecationWarning``, naming the replacement;
the old spelling is removed only in a major release. What a name does is not frozen: a minor
release may fix what it outputs, or report with a new warning what it accepted in silence,
and the changelog says what changed and what to do.

What this page labels **provisional** follows its label. Through 9.x that is the hop types
and ``NeedItemSource``'s general constructor with its keywords: a minor release may add an
optional field, a hop kind or a keyword, while a rename, a removal, or a change to the
meaning or type of an existing one waits for 10.0, because published sibling extensions
construct them. They stay outside the stable surface until the final format version 2 of
``needs.json`` carries them: the draft ``"2a2"`` (:ref:`needs_builder_format_draft`), which writes them as they are,
does not end their provisional status.

What this documentation labels **experimental** may change, or be removed, in a minor release before it is
declared stable: the namespace names of :ref:`namespaced_ids` -- the filter names ``c.id.ns``, ``c.id.local``
and ``c.in_namespace()``, and the attributes ``id_ns``, ``id_ns_segments`` and ``id_local`` of a need and of a need
part; and the output of :func:`~sphinx_needs.api.get_resolved_model` (:ref:`api_resolved_model`), until format 2
of ``needs.json`` is final. The configuration value :ref:`needs_namespaced_ids` is stable; its default, ``False`` in 9.x, becomes ``True``
in 10.0.

Anything else is internal, and may change in a minor release without a deprecation: a name
this page does not document, a module or a name starting with ``_``, and whatever is reached
through one. The extensions developed in the Sphinx-Needs repository are changed with it in
the same pull request, and released with a raised minimum version of Sphinx-Needs; an older
release of one of them may need upgrading together with Sphinx-Needs. New internal modules
start with ``_``, and public names live in, or are re-exported from, a public module with
``__all__``; existing modules are not renamed wholesale.

.. _`api_configuration`:

Configuration
-------------

.. automodule:: sphinx_needs.api.configuration
   :members:

.. _api_reading_configuration:

Reading the configuration
~~~~~~~~~~~~~~~~~~~~~~~~~

.. py:currentmodule:: sphinx_needs.config

.. py:class:: NeedsSphinxConfig(config)

   The project's Sphinx-Needs configuration, for an extension to read:
   ``NeedsSphinxConfig(app.config).<name>`` is the configuration value ``needs_<name>`` as
   resolved, with :ref:`needs_from_toml` applied, and for ``types``, ``layouts``,
   ``functions`` and ``warnings`` with what extensions and the configured services add
   included. Read it from a ``builder-inited`` handler or later; in ``config-inited``, from
   a handler at a priority above 600, once sphinx-needs has merged its defaults and compiled
   the card layouts (``types`` alone is complete from a priority above 12). What an
   extension adds is included once the extension has added it.

   .. code-block:: python

      from sphinx_needs.config import NeedsSphinxConfig

      need_types = {t["directive"]: t for t in NeedsSphinxConfig(app.config).types}

   Every attribute named after a Sphinx-Needs configuration value (:ref:`config`),
   without the ``needs_`` prefix, is stable to read; ``functions`` gives the dynamic
   functions by name, a mapping, where ``needs_functions`` is a list. Reading only: setting
   a value through it is not supported. Its other members are internal, but one:

   .. py:attribute:: variant_data_proxy

      The ``var`` proxy that filters read over the variant data (``needs_variant_data``,
      merged with its file), or ``None`` when there is none. Read-only.

.. py:currentmodule:: None

.. autoclass:: sphinx_needs.functions.functions.DynamicFunction
   :members: __name__,__call__

.. autoclass:: sphinx_needs.functions.functions.Reads

.. _api_resolved_model:

The resolved model
~~~~~~~~~~~~~~~~~~

What a build makes of the configuration -- each need type's parent, the fields and link types every
need type has, what a type declares anew, the defaults, the derive rules, how types and link types are
drawn -- can be printed whole, as one JSON-ready value, for a project to check or to compare with
another tool. It is **experimental**: its output may change until format 2 of ``needs.json`` is
final.

The model prints what the build resolved, not what the configuration says: an ``inherits`` on a cycle
is no parent, a narrowing a child repeats from its parent prints the same as one it inherits, an entry
the build refuses is not printed, and two spellings of one ``derive`` rule print the same. Its rules,
and a project for each of them with the model it gives, are the `resolved-model conformance corpus
<https://github.com/useblocks/sphinx-needs/blob/master/packages/sphinx-needs/tests/fixtures/resolved_model_conformance.toml>`__,
which ubCode is held to as well.

.. autofunction:: sphinx_needs.api.get_resolved_model

Need
----

.. autofunction:: sphinx_needs.api.need.create_need

.. automodule:: sphinx_needs.api.need
   :members:
   :exclude-members: create_need

.. autofunction:: sphinx_needs.api.generative_directive

.. autofunction:: sphinx_needs.api.calls_generative_run

No function here takes a namespace: a :ref:`namespaced id <namespaced_ids>` is built with
``ub_needs_exchange.join_id`` and given as the id, so
``create_need(..., id=join_id(["SUP"], "REQ_1"))`` creates the need ``SUP::REQ_1``, in the
namespace ``SUP`` with :ref:`needs_namespaced_ids` on, and so does ``add_external_need``
given the same id.

.. _api_migrating_add_need:

Migrating from ``add_need``
~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. deprecated:: 9.2.0

   :func:`~sphinx_needs.api.need.add_need` is deprecated, and is removed in 10.0. Each
   call is one Python ``DeprecationWarning`` at the calling line (not a Sphinx warning, so
   a ``-W`` build of a project using an extension that still calls it is not failed by
   it).

:func:`~sphinx_needs.api.need.create_need` takes the need's location as one
:class:`~sphinx_needs.need_item.NeedItemSource`, and its field values and links as two
mappings, kept apart from its own arguments, so no name a project gives a field meets one
of them. In a directive the source is ``NeedItemSource.from_directive(self)``:

.. code-block:: python

   # before
   from sphinx.util.docutils import SphinxDirective

   from sphinx_needs.api import add_need


   class ReqDirective(SphinxDirective):
       def run(self):
           return add_need(
               self.env.app, self.state, self.env.docname, self.lineno,
               "req", self.arguments[0],
               id=self.options.get("id"), status="open", priority="high", links="REQ_0",
           )

.. code-block:: python

   # after
   from sphinx.util.docutils import SphinxDirective

   from sphinx_needs.api import NeedItemSource, create_need


   class ReqDirective(SphinxDirective):
       def run(self):
           need, nodes = create_need(
               self.env.app, self.state, NeedItemSource.from_directive(self),
               "req", self.arguments[0],
               id=self.options.get("id"),
               fields={"status": "open", "priority": "high"},
               links={"links": "REQ_0"},
           )
           return nodes

``from_directive`` works for any docutils ``Directive``, not only a ``SphinxDirective``.
With it, ``need["lineno"]`` is the line the directive is written on, which differs from
``self.lineno`` where ``rst_prolog``, an include or generated input shifts the parser's
count; to keep the old number exactly, use
``NeedItemSource.on_page(self.env.docname, lineno=self.lineno)``, which is the source
``add_need`` built. ``on_page`` gives the need its page and the line the caller passes,
nothing more, so it is the source wherever the caller chooses the line: the directive's own
parser line, as ``add_need`` took it, or the lines a directive's data names. It works in a docutils
``Directive`` and in a nested parse alike, and is also the ``need_source`` to give
``generate_need``; ``create_need`` records the page's file on its hop, ``generate_need``,
which has no application, does not.
``from_directive`` and ``on_page`` are stable, as the class's name is; the hops they build,
and ``NeedItemSource``'s general constructor with its keywords (``hops``, ``lineno``,
``lineno_content``, ``parser_lineno``, ``is_import``, ``upstream``), are provisional until the final
needs.json format version 2 carries them (the draft ``"2a2"`` does not end that): through 9.x a minor release only adds to them, and a rename or a removal
waits for 10.0 (see :ref:`api_public`, and the provisional note under "Data", below). The
constructor is for sphinx-needs' own producers and advanced use. ``create_need`` takes a
``NeedItemSource`` and nothing else: an object with the ``NeedItemSourceProtocol``
interface alone is refused with a ``TypeError``.

A need placed on a page is created with a parser state, through ``create_need`` as through
``add_need``: an event handler or a role, which has none, cannot create one, and without a
state only an external need can be created (``add_external_need``). Where ``add_need``
refused that with an ``AssertionError``, ``create_need`` raises ``ValueError``.

.. deprecated:: 9.2.0

   A ``need_source`` that is not a ``NeedItemSource`` -- an object with the
   ``NeedItemSourceProtocol`` interface alone -- given to
   :func:`~sphinx_needs.api.need.generate_need`,
   :func:`~sphinx_needs.api.need.add_external_need` or
   :func:`~sphinx_needs.api.need.ingest_need_record` is one Python ``DeprecationWarning``
   at the calling line, and the need is created as before; it is refused from 10.0, as
   ``create_need`` refuses it now. ``add_need`` gives no second warning for it.

``add_need``'s other arguments:

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - ``add_need``
     - ``create_need``
   * - ``docname``, ``lineno``
     - ``source=NeedItemSource.from_directive(self)``; for a line the caller gives
       (``add_need``'s ``self.lineno``), ``NeedItemSource.on_page(docname, lineno=lineno)``
   * - ``lineno_content``
     - ``from_directive`` sets it (the provisional constructor takes ``lineno_content=``)
   * - ``need_source``
     - ``source``, a ``NeedItemSource`` (an object with the ``NeedItemSourceProtocol``
       interface alone, which ``add_need`` took, is refused)
   * - ``status``, ``tags``, ``constraints``, ``hide``, ``collapse``, ``style``,
       ``layout``, ``template``, ``pre_template``, ``post_template``, and every field
     - ``fields={...}``
   * - every link type
     - ``links={...}``
   * - ``id``, ``content``, ``doctype``, ``jinja_content``, ``full_title``,
       ``allow_type_coercion``
     - the same keyword
   * - ``is_external``, ``external_url``, ``external_css``
     - :func:`~sphinx_needs.api.need.add_external_need`, which is not deprecated (an
       ``external`` hop as ``create_need``'s source, with ``state=None``, is the
       provisional hop type, and takes no ``external_css``)
   * - ``is_import``
     - ``NeedItemSource(..., is_import=True)`` (the provisional constructor), or
       :func:`~sphinx_needs.api.need.ingest_need_record` for a needs.json-style record
   * - ``parts``, ``{part_id: {"id": part_id, "content": text}}``
     - ``parts={part_id: text}``, a mapping of part id to text, kept by the same rule:
       the parts the need's content marks, then the given ones it does not mark
       (:ref:`stated parts <need_stated_parts>`); a part id is one word: ``create_need``
       refuses one holding white space or a control character, where ``add_need``
       leaves such a part out of a need on a page;
       :func:`~sphinx_needs.api.need.add_external_need` takes ``add_need``'s shape
   * - ``arch``, ``sections``, ``signature``
     - none: for a need on the page they are computed from its content and the page (a
       record's ``arch`` through :func:`~sphinx_needs.api.need.ingest_need_record`); an
       external need ``add_need`` made kept them as given, and so does one
       :func:`~sphinx_needs.api.need.add_external_need` makes, which takes them as
       keyword arguments
   * - the deprecated ``links_string``, ``hide_tags``, ``hide_status``, ``delete``,
       ``constraints_passed``
     - none (``add_need`` drops them, with a warning)
   * - the return value, ``list[nodes.Node]``
     - ``(need, nodes)``: the need as recorded, and the nodes

The five source classes of 9.1.0, ``NeedItemSourceUnknown``, ``NeedItemSourceDirective``,
``NeedItemSourceService``, ``NeedItemSourceExternal`` and ``NeedItemSourceImport``, are
deprecated names of :mod:`sphinx_needs.need_item` until 10.0: each is a function taking its
class's keywords and returning the ``NeedItemSource`` with the legacy keys that class gave,
and reading one is a ``DeprecationWarning``. ``NeedItemSourceUnknown(docname=docname,
lineno=lineno)`` is ``NeedItemSource.on_page(docname, lineno=lineno)``.

.. _api_content_markup:

Content written in another markup
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An extension that creates needs whose text was written somewhere else -- a comment in a
source file, an imported file -- in a markup that is not the page's passes
``MarkupContent(text, markup=..., source=...)`` as the ``content`` of
:func:`~sphinx_needs.api.need.create_need` (:func:`~sphinx_needs.api.need.add_need` takes
the same ``content``). ``markup`` is the source suffix of that markup
(``".rst"``, ``".md"``, or any suffix ``source_suffix`` maps to a reStructuredText or MyST
parser): the content is parsed by that parser, whatever the page's parser, and the need
records the suffix as its ``doctype``. With ``source=(path, first_line)``, the warnings
raised while parsing the content, and those for references in it that do not resolve,
name ``path`` and the line the content came from rather than the page -- through
``sphinx.util.docutils.switch_source_input``, the same mechanism ``sphinx.ext.autodoc`` uses
to report a docstring's lines at the Python file. ``create_need`` takes no other argument
for this, and takes the fields and links as mappings, so no field or link name is reserved.
:func:`~sphinx_needs.api.need.ingest_need_record` creates a need from a needs.json-style
record, and is the path :ref:`needimport` itself takes for each need it imports; with
:ref:`needs_import_parse_by_doctype` or its ``:parse_by_doctype:`` option set, needimport
passes a record's ``doctype`` as the content's markup when the project parses it and the
need is not rendered through a template.

.. autoclass:: sphinx_needs.api.MarkupContent

The content is parsed into the page it is rendered on, so a label defined in it belongs to
that page and other pages reference it there. The warnings myst-parser logs itself, such as
an unknown directive or role in Markdown content, name the page with the content's line;
with myst-parser 4 their file is the content's path with ``.rst`` appended. In a
reStructuredText page, MyST content's ``[text](#anchor)`` links are not resolved and a
missing anchor is not reported; use the ``{ref}`` and ``{need}`` roles, which work in both.

What such content should not contain
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

This version parses the content as the page would parse it, and refuses none of the
following; a later version will, as ubCode's reader already does:

- directives that read files (``include``, ``literalinclude``, ``csv-table`` with
  ``:file:``, ``raw`` with ``:file:``), and images and other references to files by a
  relative path: Sphinx's ``include``, ``literalinclude`` and images, and everything in
  MyST content, resolve against the page, while ``csv-table :file:`` and ``raw :file:``
  in reStructuredText content resolve against the content's file;
- ``raw``, and raw HTML in Markdown;
- need or ``needimport`` directives: the needs they create are recorded against the page;
- anything relying on the page's substitutions or ``rst_prolog``: it works, but the same
  text means something else on another page.

For the content of a need :ref:`needimport` creates, :ref:`needs_import_restrict_content`
switches off docutils' file insertion and raw markup, removes raw HTML in Markdown and
refuses a ``needimport`` there; its entry lists what it does not cover.

.. _api_events:

Events
------

**Sphinx-Needs** registers two Sphinx events, which an extension connects to with
``app.connect(event_name, callback)``. Both are emitted once per build, in the main
process (also in a parallel build), when the needs are first requested after all
documents are read. Once the build has finished, they are emitted once more when the needs
are requested after a need was created or removed, or after
``SphinxNeedsData.get_needs_mutable()`` was called (a lookup included): the needs are then
post-processed again, and the warnings of the post-processing are logged again. Each
callback is called as ``callback(app, needs)``, where ``needs`` is the mutable mapping of
need ids to needs, :py:obj:`~sphinx_needs.data.NeedsMutable`.

``needs`` is this build's copy of the needs as read, not the needs the environment
stores: what a callback writes into it counts for this build, every later step of it and
its view, and is not kept for the next build, which gives its callbacks a new copy. So a
callback's write is applied once per build, however many times an application is built.
A need a callback adds or removes through the API
(:func:`~sphinx_needs.api.need.add_external_need`,
:func:`~sphinx_needs.api.need.create_need`, :func:`~sphinx_needs.api.need.del_need`) is this
build's too, but for its content, which is not copied: a need a callback removes is back
in the next build of the same application that has no such callback, without its content
(a :ref:`needextract` of it finds none) until its page is read again. The environment
Sphinx pickled during the removing build still has the content when the needs were
post-processed after the pickle (in the write phase, as by default), so a new process over
it has it too.

``needs-before-post-processing``
   Emitted before the ``needextend`` directives are applied and before dynamic
   functions, links and constraints are resolved. This is the hook for an extension that
   writes into the needs: a ``needextend`` in a document is applied afterwards, and can
   override what the extension wrote.

``needs-before-sealing``
   Emitted after those steps, and before the needs become read-only. A callback sees
   the needs as the ``needextend`` directives left them, with dynamic functions, links
   and constraints resolved.

.. code-block:: python

   def default_status(app, needs):
       for need in needs.values():
           if need["type"] == "req" and not need["status"]:
               need["status"] = "draft"

   def setup(app):
       app.connect("needs-before-post-processing", default_status)

A field with a :ref:`derive <needs_derive>` rule cannot be set from a callback, a
:ref:`filter function <filter_func>` or a :ref:`dynamic function <dynamic_functions>`: it holds
what its rule computes, and ``need[name] = value`` raises ``KeyError``.

A value must be of the type the field's declaration gives: ``need[name] = value`` raises
``TypeError``, naming the field, the need and the type expected, for a value of another type
(``need["tags"] = "a,b"`` for a list of strings, ``True`` for an integer) and for ``None`` where
the field does not admit it (not nullable, at severity ``violation``, the default), as it does for a
link value that is not a list. The value is kept
as written (an integer in a ``number`` field is not converted to a float). Write a new value
rather than change the one a need holds in place (``need["tags"] = [*need["tags"], "new"]``, not
``need["tags"].append("new")``): a list changed in place is not checked.

.. versionchanged:: 9.5.0

   A value of the wrong type for a field is refused with ``TypeError``; it was kept, and a
   later :ref:`needextend` appending to the field could end the build with a traceback.


Exceptions
----------

.. automodule:: sphinx_needs.exceptions
   :members:

Data
----

.. automodule:: sphinx_needs.need_item
   :members: NeedItem, NeedLink, NeedPartItem, NeedItemSource, NeedItemSourceProtocol, NeedsContent, NeedPartData, NeedModification, NeedConstraintResults

.. note::

   **Stable**: ``NeedItemSource``'s name, ``NeedItemSource.from_directive`` and ``NeedItemSource.on_page``, and
   reading a source through ``NeedItemSourceProtocol`` (``dict_repr``). **Provisional**: ``NeedItemSource``'s general
   constructor and its keywords (``hops``, ``lineno``, ``lineno_content``, ``parser_lineno``, ``is_import``,
   ``upstream``), the stored legacy facts a later release turns into projections, for sphinx-needs' own producers and
   advanced use; and the hops, below. ``upstream`` holds the hops a need read from a needs.json of the draft format
   ``"2a2"`` was recorded with in the project that wrote it (:ref:`needs_builder_format_draft`); no legacy key and no
   ``c.source`` facet reads them. Provisional means additions only through 9.x: a minor release may add an optional field, a hop
   kind or a keyword, and a rename, a removal, or a change to an existing one's meaning or type waits for 10.0,
   because published sibling extensions construct them (:ref:`api_public`).

   **Provisional**: a :class:`~sphinx_needs.need_item.NeedItemSource` has ``hops``, where the need's text came from,
   innermost first; the hop types, ``NeedSourceHop``, ``NeedSourcePhysical`` and ``NeedSourceSemantic``, are
   importable from ``sphinx_needs.api``. The first hop is the innermost place sphinx-needs knows the need came through: for a need
   directive or ``list2need``, the file the need is written in (an included file's own, in an include; the module,
   for an autodoc docstring); for an imported need, the ``needs.json`` it was read from (where the exporting project
   wrote the need is not a hop yet); for a service, the service that made it, then the file of the ``needservice``
   directive; for an external need, its page on the other site, its only hop, with the need's sections there as its
   semantic location, outermost first (the legacy ``sections`` keeps them innermost first). In a nested reStructuredText include,
   the included file's hop is followed by one ``file`` hop per file it was included through, innermost first, each
   with its path and suffix and no line, as docutils' ``include_log`` names them. Two known gaps: myst-parser's
   ``{include}`` is never logged, so a chain through MyST includes records its reStructuredText links alone (a
   reStructuredText include in ``eval-rst`` is logged, a MyST include around it is not), and under docutils 0.22 and
   later a file included with ``:parser:`` is not logged (it is parsed into a document of its own), so it is no link
   of a chain through it, and a need written in that file itself records no chain at all (docutils 0.21 logs it). A
   need created
   through ``add_need`` or ``NeedItemSource.on_page`` has its page alone, whose file ``create_need`` records with no line
   (the line the caller gives is not checked in the file); ``generate_need`` has no application, so it records no
   page path; and no hops without a document
   (``NeedItemSource.from_directive`` records the directive's file and lines, as a need directive does). The last hop with a ``document`` is
   the page the need is placed on (an external need has none), and carries its sections and the domain objects it
   is written in, outermost first. A hop has a line
   range only where the file, read from disk, holds the need's text there: in reStructuredText every line of the
   directive equals the file's line (whole lines, after a block quote's or a table cell's border, and the bullets of
   the list item the directive opens); in MyST the line opens the directive's fence with its name and title.
   Elsewhere the hop has no line. A recorded line can still be wrong only where the file holds an identical copy of
   the need's text at the line the parser claims: a MyST need nested at once inside an identical twin (same name, same
   title). In reStructuredText, a need in an included slice (``:start-after:``, ``:start-line:``) records the line it
   is written on in the file, as its ``lineno`` and on its file hop, although docutils' own messages about the same
   text (an unknown role in its content, say) name the line counted from the slice's start. It keeps the slice's line
   where the slice cannot be matched with the file (an ``include-read`` handler that rewrote it, a file decoded
   otherwise than with the project's ``source_encoding``, a ``:parser:`` include), and for a need in a table cell, in
   ``list2need`` item content, in content parsed in a declared markup, or generated by a ``test-report``. Every path
   is POSIX and relative to its hop's root: the source directory (``"srcdir"``, with ``..`` for a file outside it),
   or, where ``root`` is ``None``, the producer's own root, which this build does not know, the path as the producer
   gives it (a test report's test file, relative to the test run's root). A hop's ``semantic`` is ``None`` where it is
   not determined, or where nothing finer than the file is known. Until the shape reaches ``needs.json``, a 9.x minor
   release only adds to it, as above; ``NeedItemSourceProtocol`` does not include it, so read it with
   ``getattr(need.source, "hops", ())``. A filter reads it through the ``c.source`` facets (:ref:`filter_source`),
   its stable view: each facet names a position in the hops (``c.source.path`` the innermost, ``c.source.paths`` every
   one), and keeps its meaning when the hops change shape. Nothing a table or ``needs.json`` shows depends on it.

   A hop's ``language`` is what its text is written in, by the kind of hop: for a ``page`` hop, the page's suffix
   its parser keys on (``.rst``, ``.md``); for a ``file`` hop, the file's own suffix (``.rst``, ``.json``; an
   included ``inc.rst.txt`` records ``.txt``, whichever parser reads it); for a ``code`` hop, the language's name
   (``python``, ``cpp``, ...), as sphinx-codelinks records it, as the ``code`` hop of a docstring autodoc reads
   records it (``python``), and as sphinx-test-reports names a test case's file by its suffix (none for a suffix it
   does not know).

   A semantic entry's ``kind`` is in the vocabulary of its hop's kind and producer: a ``page`` hop's entries use the
   document's (``section``, ``<domain>:<objtype>``), an ``external`` hop's are the ``section`` entries of the other
   site's page, a ``generated`` hop's name its generator (``service``), and a
   ``code`` hop's use its producer's entity kinds, read with the hop's ``language``: sphinx-codelinks' bare ones
   (``function``, ``method``, ``class``, ``impl``, ...). In a ``code`` hop the kinds may carry
   identity the names alone do not (Python's ``<locals>`` boundary is implied by a function or method followed by
   another entry), so code hops compare by their producer's identity rule, not entry by entry. The innermost entry
   of a ``code`` hop, the entity, carries its qualified name in its file as the producer renders it, a
   ``("qualified_name", ...)`` extra: sphinx-codelinks' analysis renders it by the language (``ns::Widget::draw``,
   ``<Widget as Shape>::area``, ``Shape.area.<locals>.inner``), and autodoc's docstring hop renders a Python entity
   as sphinx-codelinks does (``make.<locals>.Made.go``), except a name CPython NFKC-normalises (``ﬁle`` reads
   ``file`` in autodoc's hop and as written in sphinx-codelinks'). It is the producer's rendering of the entries'
   names, so it adds no identity, and identity comparisons (sphinx-codelinks' ``name_chain``) leave it out. The
   entity's own line range is not recorded: it is not identity.

   Autodoc's docstring hop uses the same Python kinds as sphinx-codelinks, read from the syntax of the file the
   docstring is defined in: ``class``, ``method`` for a ``def`` directly in a class, ``function`` for any other
   ``def``, with ``<locals>`` implied, so a method of a class made in a function is ``function make > class Made >
   method go``. A ``property``, a ``staticmethod`` or a ``classmethod`` is a ``method``, an exception a ``class``:
   the page hop keeps autodoc's object type (``py:property``). An attribute documented with ``#:`` is a leaf
   ``attribute`` (``class Shape > attribute sides``), where sphinx-codelinks attaches the same comment to the
   enclosing class, or to the file. Autodoc names a docstring by its object's module and qualified name; the name is
   tried at each module it starts with, longest first, and the definition it resolves to is trusted only where its
   docstring holds every line of the need. The file is then that definition's, so a member inherited from another
   module records that module's file. A module docstring
   records its file alone. Where no definition holds the text, the hop records the file autodoc gives and nothing
   finer, never another entity: an alias (autodoc names it by the object it aliases), an override that inherits its
   docstring, an object made at run time, a function with no Python source. A function whose ``__module__`` is
   rewritten to another module records that module's file, which does not hold the text either: a known gap.

.. autoclass:: sphinx_needs.api.NeedSourceHop
   :members:

.. autoclass:: sphinx_needs.api.NeedSourcePhysical
   :members:

.. autoclass:: sphinx_needs.api.NeedSourceSemantic
   :members:

.. automodule:: sphinx_needs.data
   :members: NeedsInfoType, NeedsInfoComputedType, NeedsSourceInfoType, NeedsMutable, NeedsPartType

Views
-----

These views are returned by certain functions, and injected into filters,
but should not be instantiated directly.

.. automodule:: sphinx_needs.views
   :members:
   :undoc-members:
   :special-members: __iter__, __getitem__, __len__

Schema
------

.. automodule:: sphinx_needs.needs_schema
   :members: FieldsSchema, TypeFieldsSchema, FieldShape, LinkShape, FieldSchema,
             FieldFunctionArray, LinksFunctionArray, FieldLiteralValue, LinkSchema,
             LinkDisplayConfig, LinkTargetTypes, LinksLiteralValue, BackLinksSchema,
             TypedCountSchema,
             AllowedTypes, narrowing_problems

.. automodule:: sphinx_needs.derive
   :members: DeriveRule, DeriveJoin, DeriveInvalid, DeriveCall

.. automodule:: sphinx_needs.schema.config
   :members: FieldStringSchemaType, FieldBooleanSchemaType,
             FieldIntegerSchemaType, FieldNumberSchemaType,
             FieldMultiValueSchemaType,
             LinkSchemaType, LinkItemSchemaType
