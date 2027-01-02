.. _ubcode: https://ubcode.useblocks.com/
.. _changelog:

Changelog
=========

Unreleased
----------

Improvements
............

- ✨ **A need states its parent, and has at most one**: a need written in no need may now state its parent with
  ``:parent_needs:`` on its directive. A written id was ignored before; now the need gains that parent, the parent
  lists it in ``parent_needs_back``, and a :ref:`needflow` draws the need inside its parent. The parent is checked as
  every link is, so a stated parent that does not exist, is of a type the ``target_types`` of ``parent_needs``
  refuse, or fails its condition is now reported (``needs.link_outgoing``, ``needs.link_target_type``,
  ``needs.link_condition_failed``), which fails a build under ``-W``; those are silenced by their own names. A need
  written inside another keeps that need as its parent: a ``needextend`` can no longer replace, append to or delete
  it (``:-parent_needs:`` removed it before). A need given a parent beside the need it is written in, more than one
  parent (two ids in its option or in a ``needextend``, a ``needextend`` appending to the parent it has, a
  ``needs.json`` record a :ref:`needimport` reads, a computed ``[[…]]`` value computing two), or that is its own
  ancestor (a cycle of ``parent_needs``) now warns, ``needs.parent_needs``, which fails a build under ``-W``: the
  need it is written in, or the first parent as written, is kept, and a cycle stays as stated. Add
  ``"needs.parent_needs"`` to ``suppress_warnings`` to silence it. A need of :ref:`needs_external_needs` keeps every
  parent its record states, with no warning; a :ref:`list2need` item states no parent, as before. See
  :ref:`need_parent_needs`. ``ENV_DATA_VERSION`` is 42: the first build after upgrading reads every document again.
  (:issue:`2661`) **(changed output)**

- ✨ **Print the rules a configuration resolves to**: a project, or an extension, can now print what its
  configuration means once Sphinx-Needs has resolved it, per need type -- the parent it inherits, every field and link
  type it has with its schema, default, predicates and ``derive`` rule, its typed counts and ``id_regex`` patterns, the
  value an absent field reads as, and how its needs and links are drawn -- with the new
  :func:`~sphinx_needs.api.get_resolved_model`, which returns it as one JSON-ready value. It is experimental until
  format 2 of ``needs.json`` is final. A new shared conformance corpus pins the model of a set of projects, so that
  another tool reading the same configuration can be held to the same answer. Nothing a need stores, and nothing the
  ``needs.json`` writes, changes. See :ref:`api_resolved_model`. (:pr:`2651`)

- ✨ **Counts by the type at the other end**: a need type can now say "every requirement is satisfied by at least one
  specification", which a ``back_links`` count could not, as it took a link from a need of any type. A
  ``back_links`` entry takes a table ``from``, keyed by need type (``[needs.types.req.back_links.satisfies.from.spec]``
  with ``schema = { minItems = 1 }``), and a type's ``links`` entry the outgoing mirror ``to``
  (``[needs.types.spec.links.satisfies.to.req]``: "every specification satisfies at least one requirement", which a
  link to a test or to no need no longer meets). Each count takes the need type named and the types inheriting from
  it, is inherited and narrowed per key as a ``back_links`` count is, and is checked by the schema validation apart
  from the total: a need failing one is a ``link_fail`` naming the type, in its message and as ``source_type`` or
  ``target_type`` in ``schema_violations.json``. A ``from`` count counts source needs, a ``to`` count links as the
  ``needs.json`` writes them; neither is checked on a need from :ref:`needs_external_needs`. A count that cannot be
  used is one ``needs.type_conflict`` or ``needs.type_widening`` warning and is ignored alone, the rest of the entry
  standing. Nothing a need stores, and nothing the ``needs.json`` writes, changes. Sphinx-Needs 9.4 ignores a
  ``back_links`` entry holding ``from`` whole, its total included, and only the ``to`` of a ``links`` entry, so a
  project that uses typed counts requires this release. See
  :ref:`need_types_typed_counts` and :ref:`needs_types_fields`. ``ENV_DATA_VERSION`` is 39: the first build after
  upgrading reads every document again. (:pr:`2644`)

- ✨ **A draft needs.json says which contents were made by a template** (experimental): the text of a need that a
  template made is not the text at the lines its source names, so a tool that opens a need at its source, or compares
  the two, could not tell such a need from one whose text was changed. With :ref:`needs_json_format_version`
  ``= "2a2"``, the ``content`` of a need the project rendered with its ``template`` or ``jinja_content`` now has
  ``"rendered": true``; every other need has no such key. :ref:`needimport` and :ref:`needs_external_needs` keep it, so
  a re-export says it again, and a need whose content the importing project renders with a template of its own (the
  ``:template:`` of a ``needimport``, or a default, which an external need takes too) is marked as well. A file that
  was imported and written again by Sphinx-Needs 9.4 has lost the key, and nothing is derived from the ``template`` or
  ``jinja_content`` of a format-1 record, so its absence says nothing. No page and no format-1 file changes. The draft
  keeps the name ``"2a2"``; see :ref:`needs_builder_format_draft`. ``ENV_DATA_VERSION`` is 49: the first build after
  upgrading reads every document again. (:pr:`2767`)

- 👌 **A need lost in the content of a hidden imported need is reported**: a :ref:`needimport` with ``:hide:``, or
  a record whose own ``hide`` is true, never read its needs' content, so a need directive there whose ``:id:`` is no
  record of the file was lost with no warning, where the same import without ``:hide:`` reports it; the text a hidden
  need's ``pre_template`` and ``post_template`` render was not read even under ``needs_hidden_needs = "collapsed"``.
  Now each text a drawn need would read is looked through for the generative directives, and gives the same
  ``needs.import_nested`` and ``needs.needimport`` warnings as a visible import, at the ``needimport``: it is parsed
  apart from the page, where no other directive or role runs and nothing it holds (a label, an equation, a glossary
  term) is recorded in the build. So a record hidden itself gives the warning also on an import without ``:hide:``.
  Only a directive standing directly in that text is judged: one inside the body of another directive that parses its
  body (``note``, ``only``), or in a file the text includes, is reported by a visible import and not by a hidden one.
  Nothing the build stores changes. A ``-W`` build that hides such a file now fails where it passed; add
  ``"needs.import_nested"`` to ``suppress_warnings`` to silence it. A subclass of a generative directive is
  generative: the ``run`` it has when it is made (its own, or a mixin's) is refused first, unless
  :func:`~sphinx_needs.api.calls_generative_run` marks it as calling the base's (as a directive preset's does); a
  ``run`` set on the class later is not supported. See :ref:`needimport_nested`. (:issue:`2658`)
  **(changed output)**

- 👌 **A needextend that applied nothing is no modification**: a :ref:`needextend` now counts as a modification of
  a need -- ``is_modified`` true, ``modifications`` one more, in ``needs.json`` and to every filter, ``need_count``
  and table that reads them -- only when it applied at least one of its options to that need; whether the value
  changed is not considered, so an extend setting the value a need already has, or appending a link it already has,
  still counts. Every extend that matched a need counted before, so a need whose extend applied nothing read as
  modified: one whose every option was skipped with a warning (for example a value that cannot be converted, a
  ``[[…]]`` or ``<<…>>`` that cannot be parsed, or an unknown option), or refused on the need with a warning (a field
  its need type does not allow to extend, a parent the need cannot take), and one written with no options at all,
  the one such input that builds with no warning and now reads as unmodified. A value that reads the counts (a
  ``[[copy("modifications", …)]]``) moves with them. The two fields' descriptions in the ``needs.json`` schema state
  the new rule. No warning is added. See :ref:`needextend_modifications`. ``ENV_DATA_VERSION`` is 45: the first build after upgrading reads
  every document again. (:issue:`2123`, :pr:`2727`)
  **(changed output)**

- 👌 **An undefined name or an unresolved field in a need template is reported**: a need template (``:template:``,
  ``:pre_template:``, ``:post_template:``, ``:jinja_content:``) naming what nothing defines -- a typo, a field another
  need type declares -- rendered empty with no word of it. It still renders empty, and is now one
  ``needs.template_undefined`` warning at the need, naming the template and the expression: each template is rendered
  strictly first and, when that fails, leniently again, as before. A hidden need's pre and post templates, whose output
  is in ``needs.json`` alone, are reported too. A render-context function returning a plain value is called once per
  call, as with one render; any other call runs again in the second render. A template naming a field that holds a
  dynamic function, a variant or a derived value is one ``needs.template_unresolved`` warning naming the field: such a
  value is resolved only after every document is read, so it renders as its unset value, as before (a derived value an
  imported need's record gives is final, and is shown). A ``-W`` build that has such a template now fails where it
  passed, typically on a template shared across need types that reads one type's own field. Guard the name in the
  template (``{{ x | default('') }}``, ``{% if x is defined %}``: neither is reported), take the unresolved field out
  of the template, or add ``"needs.template_undefined"`` or ``"needs.template_unresolved"`` to ``suppress_warnings``.
  See :ref:`need_templates_portability`. (:pr:`2474`)

- 👌 **A need template that publishes a file from outside the source directory is reported**: Sphinx copies the file
  an image, a figure or a download names into the site, and a need template (``:template:``, ``:pre_template:``,
  ``:post_template:``, ``:jinja_content:``) may take that name from a field, so from data. Output naming a file outside
  the source directory (``../secret.png``, or ``[text](../secret.txt)`` on a MyST page) is now one
  ``needs.template_output_reads_file`` warning per file and need, naming both and the template. On a page sphinx-mounts
  provides, the folders of its mount take the place of the source directory, so ``/_static/logo.png`` from a template
  is reported there. The file is published as before; **Sphinx-Needs 10.0 will not publish it**. A path that stands
  whole in the need's own body is not reported, nor is any file a page or a need without a template names, nor a
  picture that matplotlib's ``plot`` directive draws from a script, or on a page, inside the folder of ``conf.py``.
  A ``-W`` build that has such a template now fails where it passed. Move the file into the source directory, link it
  there and name it without a ``..``, write its path in the need's body, or, for a mounted page, list it in the mount's
  ``path_check_allow``; or add ``"needs.template_output_reads_file"`` to ``suppress_warnings`` until 10.0. Nothing a
  need stores, and nothing the ``needs.json`` writes, changes. See :ref:`need_templates_portability`. (:pr:`2763`)

- ⬆️ ``jsonschema-rs`` is allowed up to 0.67 (``>=0.37.1,<0.68``; 9.4.0 capped it below 0.65)
  **(changed output)** (:pr:`2674`, :pr:`2755`)

  Schemas that were refused now compile and are checked: a ``pattern``, a ``patternProperties`` key or a
  ``propertyNames`` ``pattern`` that uses the escape ``\0`` (NUL) or ``[\b]`` (backspace, inside a class), from 0.65,
  or an empty class (``[]`` matches nothing, ``[^]`` any character) or a UTF-16 surrogate escape (``\uD83D\uDE00``,
  or a lone ``\uD800``, which matches nothing), from 0.67. Each was reported as ``"…" is not a "regex"`` and checked
  nothing. ``\0`` followed by a digit, lookarounds and backreferences are still refused.
  One pattern that already compiled matches differently: in a class, a range that ends in an escape and is followed
  by a doubled hyphen now reads the rest as a second range, as ECMA 262 does, so ``^[a-\x7A--a]$`` (the range ``-``
  to ``a`` after ``a`` to ``z``) accepts ``A`` and ``5``, which it rejected before. No message changes; 0.65 and 0.66
  otherwise fix memory, stack and run-time blow-ups of ``$ref`` under ``unevaluatedProperties`` or
  ``unevaluatedItems``, and make ``required``, ``enum``, ``const`` and ``uniqueItems`` faster.

Deprecations
............

- ⚠️ **A needimport applying a record's own pre or post template**: where a ``needs.json`` record names a
  ``pre_template`` or ``post_template`` and the importing project has a template of that name, :ref:`needimport` still
  applies it, now with one ``needs.deprecated`` warning at the directive for each such template, and stops in 10.0.
  This fails a build under ``-W``. To keep the output and end the warning, name the template on the directive
  (``:pre_template:``, ``:post_template:``), which decorates every need it imports, or as a default of the field in
  :ref:`needs_fields`, which decorates every need, one whose record names no template too (its ``predicates`` say
  which): where this project's own default gives a need the template its record names, nothing is reported. Or add
  ``"needs.deprecated"`` to ``suppress_warnings``. Where the importing project has no such template, the name is no
  longer applied, and no longer loses the need (below). See :ref:`needimport_templates`. (:pr:`2474`)

Bug fixes
.........

- 🐛 **A password in the URL of a needs.json is no longer published**: a :ref:`needimport` can read its file from a
  URL that holds a user and a password, or a signed link's token in its query, and so can :ref:`needs_external_needs`.
  Three places published it. **The page of a needimport whose download failed** showed the URL whole, password and
  token included, and so did the site's search index (``searchindex.js``), whatever the ``needs.json`` format; seen
  with 9.0.0, 9.3.0 and 9.4.0. **A needs.json of the draft format** held the URL whole on each need imported from it
  (``"2a1"`` in 9.3.0, ``"2a2"`` in 9.4.0), and a project that imported that file copied it on. **The build log and the
  warnings** of a ``needimport`` showed the password. If a build of yours had such a URL, change the password or the
  token, and build again. Now the page and the draft file hold the URL without its user, password, query and
  fragment, also where the need was read from a file that holds it whole; where an ``@`` stands after the host, the
  page names it ``url`` alone. An ``external`` need's link to its page is written as before. The log and the warnings
  show the user and the password as ``****:****`` and keep the query. For an external source, whose messages hid most
  passwords already, they now also hide one that is percent-encoded, empty or holds a character such as ``$``, and the
  namespace warnings hide it too. A failed download is reported by the HTTP status (``getting it failed: 404 Not
  Found``) or by the kind of the error (``ConnectionError (ConnectionRefusedError)``), no longer by the error's or the
  server's own text, which could name a piece of the password or a token; and a ``needimport`` of a URL with brackets
  that are no IPv6 address is a warning, where it ended the build. See
  :ref:`what is published of a URL <needimport_address>` for what is still shown. (:pr:`2759`) **(changed output)**

- 🐛 **A needs.json written for a project whose version is a number can be read again**: with ``version = 1.0`` (a
  number, not text) in ``conf.py``, Sphinx warns about the type and keeps the number, and the ``needs`` builder wrote it
  as it was, ``"current_version": 1.0``, so :ref:`needimport` and :ref:`needs_external_needs` refused the file unless
  a version was asked for, and a second build onto the file through :ref:`needs_file` failed and left it cut short.
  Now every place the file names the project's version writes it as text: ``current_version`` and the key of the
  version (``"1.0"``, as before), the files of the ``needs_id`` builder, and ``project.version`` in the draft format
  ``"2a2"``; a ``version`` that a ``conf.py`` hands as it is to the writer of a file of its own is written as text
  too. ``None`` is written as ``""``, as an unset ``version`` is, and any other value as Python's ``str()`` of it. A
  project whose ``version`` is text, or unset, writes the same file as before. (:pr:`2746`) **(changed output)**

- 🐛 **A layout placeholder naming no field, and a needuml error, no longer bypass Sphinx's error handling**:
  ``SphinxNeedLayoutException`` and ``NeedumlException`` derived from ``BaseException``, so they escaped every
  ``except Exception``, including Sphinx's own. They now derive from ``Exception``. (:issue:`2254`)

- 🐛 **A label written directly before a need no longer crashes the build**: a reStructuredText ``.. _label:`` or a
  MyST ``(label)=`` written directly before a need -- also one in another need's content, collapsed, hidden under
  ``needs_hidden_needs = "collapsed"``, or before a :ref:`needimport` or a :ref:`list2need` -- ended the build in
  Sphinx's ``std`` domain (``KeyError`` on Sphinx 9, ``TypeError`` on Sphinx 7 and 8). Now the label is an anchor on
  the need's card, as a label before a note or a paragraph is an anchor on it: ``:ref:`text <label>``` and ``label_``
  link to it, and a bare ``:ref:`label``` gets Sphinx's own "title or caption not found" warning, as it does for a
  label before a note; :ref:`role_need` is the reference that shows the need's title. An input that built before
  renders as it did, except where an id pattern lets a label's id equal the need's id and another label or an
  anonymous target is stacked with it: the card now carries each label's own anchor, and references that led to an
  anchor the page did not have, or to the need's, now lead to it. (:issue:`2126`, :pr:`2722`)

- 🐛 **Under -j N, a need created without a document that loses its id is reported and not rendered**: a need an
  extension creates with no document (``add_need(..., docname=None)``) whose id a need read by another worker also
  has was, when the merge of a parallel build kept the other need, neither reported nor dropped: the build showed two
  cards, one of them the kept need's title over the dropped need's content, where a serial build refuses the second
  need. Now the merge warns ``needs.duplicate_id`` about it, without a location (the need has no document), and its
  card is not rendered, as for any other duplicate: one need, one card, one warning. A build that showed two cards
  shows one, and now fails under ``-W``: give the need a document or an id of its own, or add
  ``"needs.duplicate_id"`` to ``suppress_warnings``. Two needs created without a document under one id, in two
  workers, are reported the same way, unless they are equal in every field (then neither is reported), but both
  cards are still rendered. (:issue:`2121`, :pr:`2724`) **(changed output)**

- 🐛 **A warning located at a need in an included file names that file**: the node of a need written in a file an
  ``.. include::`` (or MyST's ``{include}``) reads, also through a nested include, an include's slice
  (``:start-line:``), a :ref:`needimport`, a :ref:`list2need` or another need's content there, named the including
  page as its source with the included file's line, so a warning located at the need's node, such as a layout's
  missing icon (``needs.layout``), named a line of the wrong file. Now the node names the included file, with the
  need's line in it; so does a need in any other text docutils attributes to a source of its own, such as a docstring
  autodoc reads, which is named as Sphinx names its own warnings there (``mymod.py:docstring of mymod.func``). A
  need's ``docname`` and ``lineno`` (and ``needs.json``) are unchanged: they pair the including document with the line
  in the included file, by design. ``ENV_DATA_VERSION`` is 46: the first build after upgrading reads every document
  again. (:issue:`2122`, :pr:`2723`)

- 🐛 **An unclosed dynamic function or variant is text, not a call**: a value that opens ``[[``, ``<<`` or ``<{``
  and does not close it -- ``:status: [[copy("id")`` in a need or a :ref:`needextend`, a field's ``default`` or
  ``predicates``, a string in a ``needs.json`` record that :ref:`needimport` or :ref:`needs_external_needs` reads,
  an argument of the API -- was applied as if it were closed whenever its inside parsed, silently, and a lone ``<<``
  in a field with ``parse_variants`` ate the text after it (``a << b`` gave ``a  b``). In a string or array field,
  and in a link field where it starts an item, such an opener is now two characters of text: the value is kept as
  written, and a ``,`` after it still ends an item (``a, <<va:x, y`` is three items). Closed calls and values
  without an opener are unchanged, and so are boolean, integer and number fields, where an unclosed value is refused
  as before, with no new warning; in a link field, an opener after the start of an item was and is the link's text
  (``see [[note`` is refused there as before). Each such value warns once where it is written,
  ``needs.unclosed_function``, which fails a build under ``-W``; a ``default`` or ``predicates`` value warns once
  for its declaration, not for every need. To silence it, close the call (``]]``, ``>>``, ``}>``) if a call was
  meant; for literal text there is no escape syntax, so turn the field's parsing off (``parse_dynamic_functions:
  False`` or no ``parse_variants`` in its declaration), or add ``"needs.unclosed_function"`` to
  ``suppress_warnings``. Values with such an opener that were refused before are now set to their text, with this
  warning: in a need, ``see [[note``, a lone ``[[`` or ``[[copy("id"), b`` dropped the need
  (``needs.create_need``), and in a ``needextend`` skipped the option (``needs.needextend``); a ``default`` or
  ``predicates`` whose call did not parse was dropped (``needs.config``), a need type's entry holding one was
  ignored (``needs.type_conflict``), and a ``default`` beside ``derive_by_type`` was refused
  (``needs.derive_invalid``). ``[[copy(need.id)``, which was parsed as a call and resolved to nothing
  (``needs.dynamic_function``), is now its text too. A list value (a list in a record, a Python list given to a
  ``default`` or the API) is data and is not reported. The other way round, some values accepted before are now
  refused or read differently: in a field with ``parse_variants``, an unclosed ``<<`` or ``<{`` took the rest of the
  value as its variant, a ``[[…]]`` in it included, and that ``[[…]]`` is now read on its own. In a need,
  ``:status: a << b [[x]]`` gave ``a  b [[x]]`` and ``:tags: a, << b [[x]]`` gave ``a`` and ``b [[x]]``; both now
  drop the need (``needs.create_need``), and in a ``needextend`` the first skips the option (``needs.needextend``),
  with no ``needs.unclosed_function`` since the refusal comes first. ``a <{ b [[x]]``, empty before with
  ``needs.dynamic_function``, now drops the need too, and ``a << b [[copy("id")]]`` now runs the call (with
  ``needs.unclosed_function``). To keep the value it gave before, close the variant (``a << b [[x]]>>``); to keep
  the text as written, turn the field's ``parse_dynamic_functions`` off (it then warns ``needs.unclosed_function``).
  ``ENV_DATA_VERSION`` is 47: the first build after upgrading reads every document again. See
  :ref:`dynamic_functions`. (:issue:`2120`, :pr:`2725`) **(changed output)**

- 🐛 **An application built again gives what a first build gives**: when one Sphinx application was built more than
  once in a process (an editor integration, an auto-rebuilding server, a test calling ``app.build()`` twice), the
  second build filtered with the first build's needs view, so a need added since was missing from ``needs.json``,
  and a need added or changed since from every view a filter narrows by type, status or tag (a :ref:`needtable` with
  ``:types:``, ``:status:`` or ``:tags:``, a filter such as ``status == 'closed'``, ``filter_has_tag``). It also
  post-processed again the needs of the documents it did not read again: a :ref:`needextend`'s ``+`` option was
  applied twice (``:+tags: added`` gave ``['added', 'added']``), and so were the modification count and a failed
  constraint's style, while a ``:+constraints:`` failed the build. The environment Sphinx pickled during such a build
  carried the stale view and the extended needs, so every later build over the same doctree directory, in a new
  process too, showed the same until a fresh environment (``-E``). And a build that failed left the next one broken: a
  ``build-finished`` handler that raised left the needs locked ("Needs have already been post-processed and frozen."),
  and after a build failing before it read, the next ``get_needs_view()`` applied every ``needextend`` again. Now
  every build post-processes its own copy of the needs as read, the needs Sphinx pickles are always the needs as read,
  and each build starts afresh, whatever the previous one left. A second build of one application also re-writes fewer
  pages: after an edit of any page holding needs, only the edited page (with the page whose toctree lists it, as
  Sphinx does) and the pages showing a need that changed are written again, where every page showing or linking to
  one of that page's needs was. The ``needs-before-post-processing`` and ``needs-before-sealing`` callbacks are given
  that copy, so what a callback writes counts for its build and is written again by the next one, where it was kept
  in the stored needs and compounded (:ref:`api_events`). After the build, ``SphinxNeedsData.get_needs_mutable()``
  returns the needs as read, where it returned them as the build post-processed them: read resolved values through
  :func:`.get_needs_view`. Any call of it after the build, a lookup included, makes the next ``get_needs_view()``
  post-process again, emit both events again and log the post-processing warnings again, where it returned the
  build's view. And ``get_needs_view()`` before an application's first build, over the environment an earlier build
  pickled, no longer locks the needs, where a later ``create_need`` was refused and the build failed ("frozen").
  ``ENV_DATA_VERSION`` is 43: the first build after upgrading reads every document again.
  (:issue:`2693`, :issue:`2694`, :issue:`2695`)

- 🐛 **A needextend applies its options in the order they are written**: a :ref:`needextend` applied its options
  last written first, in reStructuredText and in MyST, so ``:+tags: z`` followed by ``:-tags:`` kept ``z`` and
  ``:-tags:`` followed by ``:+tags: z`` left no tags. Now they are applied top to bottom. This changes the result of a
  ``needextend`` that resets a field and also appends to or replaces it (``:-x:`` with ``:+x:`` or ``:x:``), and of
  one that both appends to and replaces it (``:x:`` with ``:+x:``); a ``needextend`` that writes each field once
  gives what it gave. The warnings of one ``needextend``'s options come in the order written too. See
  :ref:`needextend`. ``ENV_DATA_VERSION`` is 41: the first build after upgrading reads every document again.
  (:issue:`2641`) **(changed output)**

- 🐛 **An imported nested need keeps the data of its record**: a need written inside another need is, in a
  ``needs.json``, both directive text in its parent's ``content`` and a record of its own. :ref:`needimport` ran that
  text, so the child was made again from its parent's content, and its record -- its own status, tags, links and
  every field a ``needextend`` gave it -- was refused as a duplicate (or, its record sorting before its parent's, the
  text was refused); under ``:id_prefix:`` a child written without ``:id:`` was even created twice. Now a
  generative directive in the content of a need made by ``needimport`` is never run, whatever
  :ref:`needs_import_restrict_content` says and in every markup: every need type's directive (bare, ``need:<type>``,
  or a directive preset of either), ``list2need``, ``needimport``, ``needreport``, and, with the sibling releases,
  ``src-trace`` and ``test-file``, ``test-suite``, ``test-case`` and ``test-report`` (``needreport`` creates no need, but
  generates a document). Each need the directive selects is made once, from its record, whatever the order of the
  records, and keeps the ``parent_needs`` its record names when the same ``needimport`` creates that parent (prefixed
  as the import prefixes it); otherwise its parent is, as before, the need the ``needimport`` is written in, or none.
  The parent's stored ``content`` is unchanged. A need directive whose ``:id:`` is a record of the file is silent,
  whether or not ``:ids:`` or ``:filter:`` select it, and so is one without ``:id:``; one whose ``:id:`` is no record of
  the file is one new ``needs.import_nested`` warning, as is each other generative directive there, and a nested
  ``needimport`` is its ``needs.needimport`` warning also with the option off, each located at the ``needimport``. So a
  ``-W`` build that imports a file with a reported directive fails where it passed (a file whose nested needs are all
  records of the file reports nothing); add ``"needs.import_nested"`` to ``suppress_warnings`` to silence it
  (:ref:`needimport_nested`). Extensions mark a generative directive of their own with
  :func:`~sphinx_needs.api.generative_directive`. ``ENV_DATA_VERSION`` is 40: the first build after upgrading reads
  every document again.
  (:issue:`1320`) **(changed output)**

- 🐛 **Graphviz reads a link style with a no-break space as the link look does**: the Graphviz ``needflow`` trimmed each
  token of a link type's ``style`` (and ``style_part``) of every Unicode blank, so ``"\u00a0dashed"`` (a no-break
  space, U+00A0, before the word) drew the edge dashed, while the link look, which trims the six ASCII blanks alone,
  read it as no line word. Now Graphviz trims the same six blanks, so a word token holding a no-break space is an
  unknown token, as it already was to the link look and to PlantUML: Graphviz warns ``Unknown link style ... for
  graphviz engine`` (``needs.needflow``), naming the token trimmed of the ASCII blanks, and draws the edge solid. The
  same holds for the other characters ``str.strip()`` used to trim and the link look does not, such as U+2009, U+3000,
  U+001C and U+0085: a word token holding one is unknown on Graphviz too. A token starting with ``#`` is still passed to
  dot as a colour, now as written: ``"#AA0000\u00a0"`` was trimmed to ``#AA0000`` and is now passed with its no-break
  space, which dot draws red all the same, with no warning (the link look reads no colour from it); a token whose ``#``
  follows a no-break space is a word token, and unknown. Nothing a need stores changes. (:issue:`2657`)
  **(changed output)**

- 🐛 **A need role that does not resolve is text, not a link, and a condition in its target is named as one**: a
  ``:need:``, ``:need_outgoing:`` or ``:need_incoming:`` whose target names no need, or a part its need does not
  have, was drawn as a link to the anchor ``#Unknown need``, which no page has; it is now its text, not a link, with
  the CSS class ``needs_dead_link`` that a dead link in a link field has (and LaTeX no longer writes a
  ``\hyperref`` to a missing label). The ``needs.link_ref`` warning stays. And a target that is
  an id followed by ``[…]``, such as ``:need:`REQ_1[status == "open"]```, was reported as ``linked need … not
  found`` even where ``REQ_1`` exists, while the same text in a link option is a link with a condition: it is now
  reported as ``:need:`REQ_1[status == "open"]` is not resolved: need roles take no condition``, under the same
  ``needs.link_ref``. The role stays unresolved, so a build that warned does not start resolving it; a need
  whose id holds the brackets is still found, and keeps its report where a part of it is missing, as does an id a
  namespace hint is offered for
  (:ref:`a target that does not resolve <role_need_unresolved>`). (:issue:`2649`, :issue:`2650`) **(changed output)**

- 🐛 **A need role naming a need on a page the builder leaves out is its text**: a ``:need:`` naming a need on a
  page the ``latex`` or ``texinfo`` builder does not write, such as an ``:orphan:`` page, was drawn as a link to the
  anchor ``Unknown need``, which no page has, with the role's text as written (the id, the text given, or an inline
  ``[[…]]`` template unrendered). ``:need_outgoing:`` and ``:need_incoming:`` left such a need out of their list:
  ``:need_outgoing:`` kept the separator after it, so a list of two such needs read ``,``, and ``:need_incoming:`` the
  one before it, while a list of one such need, or a ``:need_incoming:`` of only such needs, read ``None``. The same
  went for each need's own link lines in its layout (``links outgoing:``, ``links incoming:`` and one line per further
  link type), which are these roles: ``verifies: None`` where the need verifies one such need. Each is now the text
  the ``html`` builder links (for ``:need:``, the text its template renders), with no link, no dead-link class and
  no warning, and every entry of a list is kept. A need whose page is written is linked as before, a role that does
  not resolve is drawn and reported as before, and the ``html`` output does not change
  (:ref:`a need on a page the builder leaves out <role_need_left_out_page>`). (:issue:`2672`) **(changed output)**

- 🐛 **A needflow over a cycle of parents is drawn**: a :ref:`needflow` showing needs whose ``parent_needs`` form a
  cycle -- a need naming itself, or two needs naming each other, as a ``needs.json`` read by :ref:`needimport` or
  :ref:`needs_external_needs` can, or as a :ref:`needextend` can set -- recursed until Python's recursion limit and
  failed the build, when a need of the cycle was also nested in a need outside it, and drew none of the cycle's
  needs when none was (and PlantUML reports a diagram left empty as an error). Now each need of the cycle is drawn
  once, nested as its parents say, and a nesting that would close the cycle, or reach one of its needs again
  through another parent, is left out: the first need of the cycle the diagram reaches holds the others, and a cycle
  no need outside it holds is headed by its need that comes first in the diagram's result (its filter's order, or
  ``:sort_by:``). A diagram without such a cycle is drawn as before, and nothing a need stores changes.
  (:issue:`2656`)

- 🐛 **The needs view asked for after the build is the one the build finished with**: :func:`.get_needs_view`
  called once the build had finished -- in a ``build-finished`` handler of a priority above 9999, or after
  ``app.build()`` returned -- post-processed the needs a second time, with any builder: every warning of the
  post-processing was logged again, and a :ref:`needextend`'s ``+`` option was applied again (``:+tags: added`` gave
  ``['added', 'added']``); the same application could then not be built again ("Needs have already been
  post-processed and frozen."). Now, after a build that post-processed the needs, such a call returns the view the
  build finished with and post-processes nothing, and the next build in the same process, of a new application or of
  the same one, post-processes once, over every need of the environment. After a build that post-processed nothing
  (it failed before, or, with Sphinx 7, no document was out of date, so nothing was written), the first such call
  post-processes once, as before, and the same application can now be built again after it. A handler of the
  default priority saw the finished view already, and still does. A need created after the build
  (:func:`.create_need`) drops that view: the next ``get_needs_view()`` post-processes once more, the new need with
  the others, so a need it links to lists its back link. (:issue:`2683`)

- 🐛 **The schema report counts findings, as the build log does**: ``validation_summary`` in ``schema_violations.json``
  counted the needs having a finding, while the build log's summary line counts the findings, so a need with two
  findings read "2 warning(s)" in the log and "1 warning(s)" in the report. Now both count the findings.
  ``validated_needs_count`` still counts the needs validated, and ``validation_warnings`` still files the findings by
  need. See :ref:`schema_violation_json`. (:issue:`2671`) **(changed output)**

- 🐛 **A need whose template cannot be rendered is created**: a template file (or template folder) that does not
  exist, a template that does not parse and one that fails while rendering dropped the need, and made every link to
  it a dead link; through :ref:`needimport`, every imported need naming a template the importer lacked was dropped.
  Now the need is created with that template's output empty, and one ``needs.template_missing``,
  ``needs.template_syntax`` or ``needs.template_render`` warning is reported at it, where the lost need was reported as
  ``needs.create_need`` (a need directive, :ref:`list2need`), ``needs.import_need`` (:ref:`needimport`),
  ``needs.load_external_need`` (:ref:`needs_external_needs`), ``needs.load_service_need`` (:ref:`needservice`),
  sphinx-codelinks' ``codelinks.oneline`` or ``codelinks.multiline_need`` (a marker in source code, still at its file
  and line) or sphinx-test-reports' ``test_reports.need``. A build that adds one of those to ``suppress_warnings`` for
  such a template can now fail under ``-W``: correct the template or its name, or add the new code. ``create_need`` and
  ``add_need`` no longer raise ``InvalidNeedException`` for a template that cannot be rendered. See
  :ref:`need_templates_portability`. (:pr:`2474`) **(changed output)**

- 🐛 **A needimport never applies a record's template or jinja_content again**: a record's ``content`` is already its
  templates' output. :ref:`needimport` wrapped it a second time where the importer had a template of the same name,
  rendered a ``jinja_content`` record's content as Jinja a second time (changing it in transit), and with
  ``:parse_by_doctype:`` parsed a templated record in the page's markup. Now the content is imported as written and
  parsed by its ``doctype`` like any other record's, and the imported need names no template; the directive's own
  template options and the project's defaults still decorate it. ``needs.json`` ``content`` with ``doctype`` is the
  final description of a need's body. See :ref:`needimport_templates`. (:pr:`2474`) **(changed output)**

- 🐛 **A changed need template re-reads the documents that render it**: editing, creating or deleting a ``.need`` file,
  or changing :ref:`needs_template_folder` or a value of :ref:`needs_render_context`, left the pages stale until a full
  build. Now a template file is a dependency of the documents rendering it, and a change of the two options re-reads
  the documents with a templated need. A render-context value is compared when it survives a pickle unchanged: data,
  and a module-level function, which is compared by its name (an edit of its body re-reads nothing); a ``lambda``, a
  closure or an object without equality is left out, and forces no re-read. A document whose template is missing is
  read again on every build until the file exists; a record's pre or post template a :ref:`needimport` does not find
  re-reads its page once it is created (or the template folder changes), and not before. (:pr:`2474`)

- 🐛 **A heading in a pre or post template's output on a MyST page opens its section in place**: it is where the output
  is, before or after the need, as on a reStructuredText page, where it landed after the need. So
  :ref:`needs_import_restrict_content` now covers what stands under such a heading in the output for an imported need:
  its raw HTML, which stayed on the page, is removed, with the ``needs.import_restrict`` warning any HTML there gives,
  which fails a build under ``-W``. (:pr:`2474`) **(changed output)**

- 🐛 **A need written in reStructuredText on a MyST page has the doctype .rst**: a need inside ``{eval-rst}``, or in the
  reStructuredText output of a sphinx-ub-directives template, has the ``doctype`` ``.rst``, the markup its content is
  written in, where it had the page's ``.md``. The changes above and this one are made when a document is read, and
  the templates a document was read with are stored, so ``ENV_DATA_VERSION`` is 48: the first build after upgrading
  reads every document again. (:pr:`2474`) **(changed output)**

Internal changes
................

- 🧪 The next draft of the ``needs.json`` format, ``"2a3"``, is being built in slices, and no release writes or reads
  it until the last one: no value of :ref:`needs_json_format_version` reaches it, and nothing a build writes
  changes but the environment version. Its first slice records where each need's project comes from (an
  ``origins`` table of each project's repository, commit and source directory, copied along a chain of imports).
  An imported need gains a place for what its upstream file says about its origin, for each step of its source
  another project recorded; it stays empty until the draft is released. So ``ENV_DATA_VERSION`` is 44: the first
  build after upgrading reads every document again. (:pr:`2703`)

- 🧪 The ``"2a3"`` draft's reader of a source directory's git files follows one rule: a path it cannot examine, a
  file that is not a regular one, a ``HEAD`` that names neither a branch nor a commit, or a work tree that its
  configuration places elsewhere gives no repository, where the reader used to read on and could name another one.
  A ``.git`` file and ``commondir`` are read as git reads them, a blank at either end of the path included, so a git
  directory whose name ends in a blank is read rather than another one beside it; the inputs measured where it
  still answers otherwise than git are listed in the draft's contract. Where the work tree is read, which is only
  where the project asks for it (``git = true``, :pr:`2717`), an include or a rewritten url in the configuration
  leaves out only the remote, with one warning per build saying how to tell it. Nothing a build writes changes: the
  draft is unreachable. (:pr:`2711`)

- 🧪 The ``"2a3"`` draft writes git facts only on request: the source directory's repository is read only where
  ``needs_json_origin`` tells ``git = true``, never by default, and told facts imply nothing (a told ``commit`` alone
  reads no branch or remote). An include in the git configuration is warned of where no origin url can be read too,
  since the included file may hold it. The reader gives no repository for a start whose path holds ``..``, for a
  branch name that could leave the ref directory (an empty, ``.`` or ``..`` segment, or a ``\``, ``:`` or NUL in
  it: such a name could read another repository's commit), and for a ``packed-refs`` that names the branch twice.
  A ``"2a3"`` writer leaves out one field, the project's own local-link field, which sphinx-codelinks names to
  Sphinx-Needs by a private call (its value is a path into the project's own output); a field of any other name is
  written as before, so a local link copied from a format 1 or ``"2a2"`` file into any field of the project that is
  not its own local-link field (one it declares, or one an extension registers) is still written. Format 1 and
  ``"2a2"`` still write the local-link field. Nothing a build writes changes: the draft is unreachable. (:pr:`2717`)

- 🧪 The ``"2a3"`` draft names the repository a need's file is really in. Where the project asks for git facts, a step
  of a need's source was a path relative to the source directory whatever repository its file was in, so a file in a
  submodule, a second repository or a nested clone read as a path in the project's own. Now such a step is written
  under a root that names its repository, and one whose file is in no repository that can be named under ``local``, or
  as before where the source directory's own root names no repository. A second checkout of the project's own
  repository (a linked work tree, or the checkout a staged docs directory was copied from) is that repository where it
  is at the same commit and its own remote says so. No step is written under the root of a repository found at more
  than one commit, with one ``needs.config`` warning per repository and build, which says what to do. The choice is
  made when the file is written: nothing the build holds, and no filter, changes. A project whose name is empty
  (``project = ""``) names no project in the draft. Nothing a build writes changes: the draft is unreachable.
  (:pr:`2737`)

Documentation
.............

- 📚 The typed counts under :ref:`needs_types_fields` now say that a count takes its own ``severity``, never its
  entry's: beside a total at ``warning``, a count that gives none reports at ``violation``. The behaviour is
  unchanged. (:issue:`2655`)

- 📚 :func:`~sphinx_needs.api.generative_directive` and :ref:`needimport_nested` now say that a subclass of the need
  directive needs no decorator: it is already generative, and refused as a need directive is. Decorating it puts the
  generic refusal in front, so a nested need whose ``:id:`` is a record of the file, or which has no ``:id:``, is
  reported too. The behaviour is unchanged. (:issue:`2680`)

.. _`release:9.4.0`:

9.4.0
-----

:Released: 07.12.2026
:Full Changelog: `sphinx-needs-v9.3.0...sphinx-needs-v9.4.0 <https://github.com/useblocks/sphinx-needs/compare/sphinx-needs-v9.3.0...sphinx-needs-v9.4.0>`__

Need parts lead this release: a part is read wherever a need is. Its address ``ID.part`` stands for its need
wherever a need id is expected, a derived value and a join read through it, an imported need keeps the parts its
record states (and :func:`~sphinx_needs.api.need.create_need` takes ``parts``), and with :ref:`needflow_show_parts`
a needflow draws each need with its parts inside it. :ref:`needs_views_include_parts` says whether a view's filter
selects need parts beside needs: unset, it is ``True`` in 9.x and ``False`` from 10.0. How needs and links are drawn
is configurable: a style class can carry a diagram-node look (:ref:`needs_styles`), and a link type its ``line``,
``arrow`` and ``color`` (:ref:`links_look`). With :ref:`needs_hidden_needs` set to ``"collapsed"`` a hidden need is
read in full and drawn closed in HTML. :ref:`needimport_namespace` imports a supplier's needs under a namespace, a
link type may say where the linked need stands (``points_to``), a :ref:`needs_from_toml` file follows ``extend``,
through ub-project, and the draft ``needs.json`` "2a2" replaces "2a1" (experimental). Several changes alter output,
and some stop a build or fail a ``-W`` build that passed. The widest-reaching: while
:ref:`needs_views_include_parts` is unset, every view whose result holds a need part, an imported need's parts
included, reports ``needs.views_include_parts``, so a ``-W`` build of a project with need parts in its views fails;
set the value either way (``True`` keeps the parts, ``False`` selects needs alone). The report is made while the
view's page is written, so a build that writes no such page (a no-op incremental build) does not make it again:
build with ``-E`` to see each one. Also: a wrong-typed variant key beside ``[variants]`` is now a configuration
error, where it was a warning (the ‼️ entry); a card's ``side`` region with no ``position`` is drawn on the right;
``LinkDisplayConfig.color`` is empty by default, and a link type's ``color`` that is no hex colour is a warning; a
field or link type whose name ends in ``_`` is a ``needs.option_name_underscore`` warning; the warning for unknown
keys of a need's given parts is now ``needs.unknown_part_keys``, so a project that suppressed it as ``needs.part``
sees it again; and a need naming a layout that is not defined is a ``needs.layout_unknown`` warning, also where no
build drew it. ``ENV_DATA_VERSION`` is 38, was 28: the first build after upgrading reads every document again. This
release requires ub-needs-exchange 1.3.0 and ub-project 1.4.0.

Improvements
............

- ✨ **needs_from_toml follows extend**: a :ref:`needs_from_toml` file whose top-level ``extend`` names a base file is read
  with the base, and with every file the base extends in turn, merged as ubCode merges them: each ``[needs]`` key is taken whole
  from the nearest file that sets it, the variant data is merged across the chain, and a relative path is resolved at the
  directory of the file that sets it (:ref:`a file that extends another <needs_from_toml_extend>`). So need types, link types and fields kept in a shared
  base file are known to the Sphinx build too, where every directive of such a type used to be an "Unknown directive type"
  error. A chain that cannot be followed (a cycle, a missing or invalid base) is one ``needs.config`` warning, as an unreadable
  file is; under :ref:`needs_from_toml_table <needs_from_toml>` ``extend`` is not followed, and is reported as a
  ``needs.config`` warning. It requires ub-project 1.4.0. (:issue:`2469`)
- ‼️ **A wrong-typed variant key in the ignored location fails the build**: a ``[needs] variant_data`` that is not a
  table, or a ``[needs] variant_data_file`` that is not a string, beside a ``[variants]`` table that is read is now a
  configuration error naming the file and the key, as ubCode refuses it, where it was a ``needs.variant_data_location``
  warning (:ref:`needs_from_toml_variants`). (:issue:`2469`)
- ✨ **A style class can carry a diagram look**: :ref:`needs_styles` (``[needs.styles.<class>]`` in
  ``ubproject.toml``) gives a class a ``node`` look, ``{ fill, text, border, shape }``, and a need whose
  :ref:`style <need_style>` names the class is drawn with it by :ref:`needflow`, on PlantUML and Graphviz, and by
  ``flow()`` in :ref:`needuml` and :ref:`needarch`. So one need type can draw its databases as cylinders
  (``[needs.styles.database] node = { shape = "cylinder" }`` and ``:style: database``), and a predicate of the
  ``style`` field can give the open requirements an outline in a needflow and in ``flow()`` (a needflow's own
  ``:border_color:`` and ``:highlight:`` are drawn above it). A colour is ``#`` and three or six hex digits; a
  shape is one of ten names (``rectangle``, ``rounded``, ``circle``, ``ellipse``, ``diamond``, ``hexagon``,
  ``cylinder``, ``document``, ``folder``, ``box3d``), drawn on PlantUML and Graphviz as the table of
  :ref:`needs_styles` says. Property by property the last class of the need's list wins; a class's fill is above
  the need type's ``color``, its shape above the type's ``style``, its border below a needflow's
  ``:border_color:`` and ``:highlight:`` (:ref:`needflow_styles`). A problem of an entry is one
  ``needs.config`` warning, the entry's usable properties kept. The built-in styles carry no node look, so a
  project that writes no entry draws what it drew. Not in this release: a class's look on a need's page, a
  table row or an edge, in a legend, in :ref:`needsequence` or :ref:`needgantt`, the colour of
  ``:highlight:``, and a border's width or line style. (:pr:`2599`)
- ✨ **A link type says how its edges are drawn**: a link type (:ref:`needs_links`, ``[needs.links.<name>]``)
  gains ``line`` (``solid``, ``dashed``, ``dotted``, ``thick``) and ``arrow`` (``normal``, ``none``, ``both``,
  ``circle``, ``diamond``), and its ``color`` is drawn at last: :ref:`needflow` draws the three on PlantUML and on
  Graphviz alike, ``arrow`` on the edges to need parts too, whose line and colour stay as they were drawn
  (:ref:`links_look`). So ``[needs.links.verifies] line = "dashed"``, ``arrow = "diamond"``, ``color = "#00AA00"``
  draws every verification as a dashed green line with a hollow diamond, on either engine. ``style``,
  ``style_start`` and ``style_end`` are written as they were, and read as these values where a link type does not
  set them, as the engines draw them (the last of two line words or colours, a ``.`` of the ends as ``dashed``); a
  key that is set changes its own value alone (``line`` the line words of ``style``, ``color`` its colours), but for
  ``arrow``, which takes the place of ``style_start`` and ``style_end`` whole but for the line they drew, so a
  direction, a length or a colour written in them goes with them (on PlantUML a ``line`` or ``color`` is written in
  the arrow's brackets, and PlantUML loses the whole diagram where they come before the arrow's first line
  character, among other places: :ref:`needflow_style_start`). A colour is ``#`` and three or six hex digits; a
  value of the three keys that is not usable is one ``needs.config`` warning and unset, and an empty one unset. A link
  type's ``color`` was accepted whatever it held, so one that is no hex colour now fails a ``-W`` build: correct it,
  or add ``needs.config`` to ``suppress_warnings``, which silences every warning about the configuration. The
  built-in ``links`` and ``parent_needs`` lose their colours (``#000000``, ``#333333``), which no engine drew, so a
  project naming no colour draws what it drew, and ``LinkDisplayConfig.color`` is empty by default. Fixed with it:
  ``solid`` in a ``style`` or ``style_part`` (``"solid"``, ``"solid,#777777"``) lost the whole PlantUML diagram; it
  is no longer written for PlantUML, nor, where it is the last line word, any line word, so the line is drawn solid, as
  Graphviz draws a lower-case ``solid``; a ``style`` beside an empty ``style_start`` lost the diagram too, its
  brackets written right after the source name: the first ``-`` or ``.`` of ``style_end`` is now written before
  them; and the
  documentation no longer teaches ``red`` and ``#red`` as colours (PlantUML refuses the first, Graphviz draws the
  second black). The first build after upgrading reads every document again.
  (:pr:`2605`)
- ✨ **A hidden need, read in full**: :ref:`needs_hidden_needs` (``[needs] hidden_needs``) set to ``"collapsed"``
  reads a need with :ref:`hide <need_hide>` set as a visible need is read, however ``hide`` was set (the option, a
  field default or predicate, :ref:`needimport`'s ``:hide:``, a record's ``hide``, a :ref:`list2need` item, a need
  another extension creates): it has the parts its content marks and its anchor, the needs written inside it exist
  with it as their parent, a ``content_links`` rule and :ref:`links_from_content <links_content>` read its
  references (no ``no stored node`` warning), :ref:`needlist` links it, :ref:`needextract` draws it, and the
  children of a hidden ``list2need`` item are that item's children. It is drawn, from its ``hide`` once every
  :ref:`needextend` is applied, as its card in a closed disclosure in a builder writing HTML, its anchor outside the
  disclosure and its header as the summary, and in every other builder, which has no disclosure, as a visible
  need's card is drawn, so that builder writes what it writes with the ``hide`` taken off, but for a hidden
  need's templates, which stay unrendered, and for what reads ``hide`` itself (and a ``gettext`` catalog holds
  the hidden text). A project that sets it can newly see needs that did not exist, a nested need
  refused for an id another need has, a markup error or a ``:need:`` reference to a missing need in hidden content
  reported for the first time, ``needs.views_include_parts`` and ``needs.needextract`` notices about what a hidden
  need now has, and a ``text`` or ``man`` build that ends where a hidden need holds a need nested in it, as it ends
  for a visible need (:ref:`need_hide` has the list). Unset, nothing changes: a hidden need is read and drawn as
  before. The new configuration value makes every project's first build after upgrading re-read every document,
  once.
  (:pr:`2597`)

- ✨ A join can link :ref:`need parts <need_part>`: :ref:`links_from_match` takes ``include_parts``, and so does a
  derived ``links`` rule with :ref:`join <needs_derive_join>`, where it was refused (``needs.derive_invalid``). With
  it, the parts of every need are candidates too, each read as a part answers a filter: its own ``id`` and
  ``id_complete``, its text as ``content`` and ``title``, no ``parent_need``, its need's value of every other field.
  So ``[[links_from_match("id_complete", "case", include_parts=True)]]`` links the parts whose address the need's
  ``case`` names. A part that matches is linked as ``<need>.<part>``, after its need, in part-id order, and the
  need's own parts are left out with it unless ``include_self``. Without it, nothing changes. (:pr:`2567`)

- ✨ **An import under a namespace**: ``:namespace: SUP`` on :ref:`needimport` (:ref:`needimport_namespace`), or
  ``namespace = "SUP"`` on a :ref:`needs_external_needs` source, puts the file's needs into the namespace ``SUP``,
  so that a supplier's ids cannot clash with the project's: the file's ``REQ_1`` becomes ``SUP::REQ_1``, its
  ``nc::REQ_2`` becomes ``SUP::nc::REQ_2``, and every reference inside the file to one of its own needs follows.
  It is ``id_prefix`` with the text ``SUP::``, with the namespace checked; several levels are allowed
  (``sup::m2``). A value that is not a namespace, or one given beside an ``id_prefix``, is refused: at a
  ``needimport`` with one ``needs.needimport`` warning, and the directive imports nothing; for a source, as a
  missing ``base_url`` is, stopping the build. With :ref:`needs_namespaced_ids` off (the default in 9.x) the ids
  get the prefix all the same and are read as plain ids, and each such import gives one
  ``needs.namespaced_ids_off`` warning. With it on, a need whose id cannot be joined to a namespace (``a::::b``,
  or an id starting with ``:``) is imported as ``SUP::a::::b``, a plain id outside the namespace, and each import
  holding such ids gives one warning of a new type, ``needs.import_namespace``, naming how many and the first
  five. A sphinx-needs older than this one ignores the ``namespace`` key of a source without a word (the needs
  arrive with the file's own ids), and reports the ``needimport`` option as unknown. (:pr:`2568`)

- ✨ **What a view's filter selects**: :ref:`needs_views_include_parts` (``[needs] views_include_parts``) says
  whether the filter of a :ref:`needtable`, :ref:`needlist`, :ref:`needflow` or :ref:`needgantt`, of a
  :ref:`needpie` line or a :ref:`needbar` cell (and of either chart's scope) and of :ref:`need_count` is tested on
  the :ref:`need parts <need_part>` beside the needs. ``True`` tests every need and every part, as every release so
  far has; ``False`` tests the needs alone, so a view shows a need's parts only where it asks (a needtable's or a
  needflow's ``:show_parts:``), a filter that tests each need on its own selects the needs it selects under ``True`` in the
  same order, ``is_part`` selects nothing, a needflow draws a link to a part of a need it shows as an edge to
  that need, in the link type's ``style_part`` (dotted by default), and filter code and a filter function are
  handed needs alone (a part they build themselves is dropped, unless :ref:`needs_allow_unsafe_filters`). Unset, it
  is ``True`` in 9.x and ``False`` from 10.0. While it is unset, each view, chart line or cell and ``:need_count:``
  whose result holds a need part reports ``needs.views_include_parts``, once, at the place it is written, while that
  page is written (an incremental build that writes no such page does not report it again), saying how many
  need parts its filter selects (a count: how many it counts), before any ``:max_items:`` cap; so does a needflow
  that from 10.0 draws links to parts of its needs as edges to the parts' needs, saying how many: those of the needs
  its ``max_items`` window keeps once it holds needs alone. Set the value either way (``True`` keeps the views as
  they are, ``False`` selects needs alone now) or suppress the warning type to silence it; until then a ``-W``
  build of such a project that writes such a page fails on this release. A needtable with ``:show_parts:`` reports the parts whose need it
  does not list, and is not reported where its matched parts are each listed under their need; :ref:`needextract`
  is not reported.
  The report is decided from each place's result: it cannot see a view whose filter string, filter code or filter
  function reads ``needs`` itself (a needflow among them can be reported with a number of links it does not then
  draw), nor a chart's ``:filter-func:``, and it can name a place whose output stays the same (filter code that
  builds parts itself, with unsafe filters allowed; a ``:need_count:`` ratio whose two halves both hold parts; a
  needflow drawn by graphviz whose filter selects parts of a need it does not show, which graphviz does not draw).
  Functions and rules that take ``include_parts``, needextend, warning checks, constraints, the builder's filter
  and ``needs.json`` do not read the value; changing it re-reads no document.
  From 10.0 a view lists needs, not need parts, unless it asks: set ``needs_views_include_parts`` either way to
  keep a project's views through that release. (:pr:`2571`)

- ✨ **A needflow's edge to a need names the parts it links**: with :ref:`needs_views_include_parts` ``False``
  (the default from 10.0) a :ref:`needflow` draws the links of one need, of one link type, to parts of one need it
  draws as ONE edge to that need, in the link type's ``style_part``, labelled with the part ids in the need's order
  of its parts, each once: ``SPEC_2``, linking ``REQ_1.zeta`` and ``REQ_1.alpha``, is one dotted edge to ``REQ_1``
  labelled ``zeta, alpha``, where it was two unlabelled edges. A link to the need itself stays an edge of its own,
  unlabelled; each link type draws its own edge; with :ref:`needflow_show_link_names` the label is the link type's
  name and the part ids, on two lines (:ref:`needflow_need_parts`). An external need's part now links the part's
  anchor, as ``:need:`` links it, where it linked the need's URL: its :ref:`needtable` row, a needtable cell naming
  it, its node in a needflow and needuml's ``ref()`` of it. Under ``True`` and unset a needflow draws what it drew
  but for two kinds of line: an external part's node, which links the part's anchor, and graphviz's edge from a
  need to its own part, which no longer names the need's cluster as its tail (``dot`` warned on it, and the build
  did not show the warning). Separately, a link type whose ``style_part`` is empty draws a plain line in a PlantUML
  needflow, where it wrote ``-[]->``, a syntax error. The ``needs.views_include_parts`` report still counts a
  needflow's links, not its edges. (:pr:`2588`)

- ✨ **A needflow draws each need's parts inside it**: with :ref:`needflow_show_parts` a :ref:`needflow` draws each
  need it draws with every :ref:`need part <need_part>` it has, inside it, in the need's order of its parts, whether
  a link names the part or not, and a link to a part as an edge to the part's node, in the link type's
  ``style_part``. Its result then holds needs alone: a part its filter selects is drawn only inside its need,
  ``:max_items:`` counts needs, and a filter that selects parts alone draws nothing. What it draws is the same
  whatever :ref:`needs_views_include_parts` says, but for a filter that reads ``needs`` itself (a filter string,
  filter code or a filter function), which is handed needs and parts under ``True`` and needs alone under
  ``False``, as in every view; it makes no ``needs.views_include_parts`` report, and the report of a needflow
  without the option now names it. An upgraded project re-reads every document once, as the
  needflow's stored options gain a key. (:pr:`2589`)

- ✨ **An imported need keeps the parts its record states**: a :ref:`needimport` record's ``parts`` that its
  content does not mark with a :ref:`need_part` role were dropped, and every link and ``:need:`` reference to one
  was dead (``needs.link_outgoing``, ``needs.link_ref``). The need now has them, after the parts its content
  marks, in the record's order, each with its key as its id and its text on one line: each run of white space
  that holds a line break (LF, VT, FF, CR, NEL U+0085, LS U+2028 or PS U+2029) is one space, in the stored part
  and so in ``needs.json``, filters and every place the text is written, and every other character is kept;
  where both give an id, the content's part is the part, with its text, and nothing is reported. A part id is
  one word: a record part whose id holds white space or a control character is not taken, and is dropped as
  before. On the page the stated parts are shown in a block after the need's content (the class
  ``needs-stated-parts``), one line per part with its text, its id and its anchor ``NEED.part``, styled as a part
  in the content with the class ``need-part-stated`` beside ``need-part``. html, singlehtml, epub, LaTeX and texinfo
  anchor each line; text and man print each line's text and id after the need's content, text in the need's
  cell with every paragraph of it on one line, man with no blank line before the first. Links and references to
  a stated part are live and land on its line, their warnings go, and the importing project's ``needs.json``,
  tables, flows and filters have it (see :ref:`stated parts <need_stated_parts>`). A need's parts are stored in
  that order, its content's as written then the stated ones, and a needtable's ``:show_parts:`` rows, needlist,
  needflow, needextract and the block list them in it; a needtable whose filter selects parts sorts them as it
  sorts its rows, and :ref:`links_from_match` and a derived join take them in part-id order, as before.

  **A view now lists the stated parts**: a stated part is a part like any other, so a view's filter tests it
  while :ref:`needs_views_include_parts` is unset or ``True``. With the value unset (the 9.x default), every
  view whose filter an imported need passes now also lists that need's stated parts and reports
  ``needs.views_include_parts`` once where it is written, so a ``-W`` build that passed fails. Set the value to
  ``False`` to select needs alone, or to ``True`` to keep the parts without the report. One more warning can
  appear: a PlantUML :ref:`needflow` that draws a stated part whose one-word id holds a double quote, a
  backslash, ``@`` or a square bracket fails to draw it and reports ``[plantuml]`` (graphviz draws it).

  Importing a ``needs.json`` that Sphinx-Needs wrote changes nothing on the page for a need that had no stated
  part there, where this project reads each need's content as the writing project did: its record states only
  the parts its content marks. A need that had stated parts there (imported, or given by ``create_need``) is
  written with them in the file's order, which is by id, and this project takes them in that order, with the
  same texts, so its block can list them in another order than the writing project's. In two cases a
  record's parts are now stated parts, where they were dropped: a content holding an ``.. include::`` this
  project cannot resolve, or may not read (:ref:`needs_import_restrict_content`), whose parts the record carries
  without their text; and a content in another markup than this project reads it in, such as a MyST need read
  as reStructuredText, whose ``{np}`` role is no role there, so that its part's text is on the page twice, in
  the content and in the block (:ref:`needs_import_parse_by_doctype` reads each content in the markup its record
  names, where this project has a parser for it, and removes that case). A hidden imported need and an external
  need keep their record's parts alone, as the record gives them, as before.

  Through the API, :func:`~sphinx_needs.api.need.create_need` takes ``parts``, a mapping of part id to text,
  merged by the same rule; it refuses a part id that is not one word. The deprecated ``add_need`` keeps the
  ``parts`` it is given for a need on a page, where it dropped them with one ``needs.part`` warning per need.
  ``NeedPartData`` records whether a part comes from its need's content or is stated (``origin``), which
  needs.json and filters do not read. Every project re-reads its sources once after upgrading. (:pr:`2581`)

- 👌 The warning for the keys of a need's given parts that the format does not define (any but ``id``,
  ``content`` and the ``<link>_back`` of a link type the project has) now has its own code,
  ``needs.unknown_part_keys``, and comes once per need, naming each such part in the order given with its keys,
  where it came once per part under ``needs.part``, the code of a part outside a need. Only a project that
  imports or loads records whose parts carry such keys is affected: a :ref:`needimport` or a
  :ref:`needs_external_needs` source, or ``parts`` given to ``add_need``, ``add_external_need``,
  ``generate_need`` or ``ingest_need_record``. A project that lists ``needs.part`` in ``suppress_warnings`` to
  silence it sees it again, and a ``-W`` build then fails: list ``needs.unknown_part_keys``. Which parts a need
  keeps is unchanged. (:pr:`2586`)

- ✨ **needs.json draft "2a2" (experimental), replacing "2a1"**: with :ref:`needs_json_format_version`
  ``= "2a2"``, a need's :ref:`parts <need_part>` are a section of its record, ``"parts": [{"id": "zeta",
  "text": "last id first"}, {"id": "alpha", "text": "first id second"}]``, beside its ``content`` and in the
  order the need holds them -- the parts its content marks in the order written, then the parts it states (its
  record's, or those it was given) in the order given --
  where "2a1" wrote them as ``content.parts``, which a file written without its content lost. Leaving out the
  ``content`` (:ref:`needs_json_exclude_fields`) keeps the parts, with their texts; naming ``parts`` leaves out the
  section alone; a need without parts has no ``parts``. A link to the empty part, ``REQ_1.``, stays the dead link it
  is through a draft file: written ``{"id": "REQ_1", "part": ""}``, read back as ``REQ_1.`` and reported again,
  where a 2a1 file turned it into a live link to ``REQ_1``. :ref:`needimport` and :ref:`needs_external_needs` read
  "2a2" and refuse a "2a1" file, with the warning they give every format they do not read; a part entry of a wrong
  shape, or a second entry of one id, is one warning, and the need is read without it. The value ``"2a1"`` is an
  unknown value now: a project that sets it gets one ``needs.config`` warning, which names ``"2a2"``, and a
  ``needs.json`` of format 1, until it sets ``"2a2"``. ``ENV_DATA_VERSION`` is 35, was 34, so that a page whose
  ``needimport`` read a "2a1" file reads it again: the first build after upgrading reads every document again.
  See :ref:`needs_builder_format_draft`. (:pr:`2594`)

- ✨ A link type may say where the linked need stands: ``points_to = "upstream"`` (the linked need comes first, the
  default), ``"downstream"`` (it comes after) or ``"peer"`` (neither) (:ref:`needs_links`), and a need type's entry
  may give its own value for the links written on its needs, read through ``inherits`` (:ref:`needs_types_fields`);
  ``FieldsSchema.points_to(need_type, link_type)`` answers it. It is checked and kept, and sphinx-needs does not
  act on it, so a configuration shared with a tool that reads it builds under ``-W``: before, the key was reported
  as unknown. A value that is none of the three names is a ``needs.config`` warning, and ignored. It is not in the
  ``needs.json``. ``ENV_DATA_VERSION`` is 37: the first build after upgrading reads every document again.
  (:pr:`2554`)

- ⬆️ ``jsonschema-rs`` is allowed up to 0.64 (``>=0.37.1,<0.65``; it was capped below 0.59)
  **(changed output)** (:pr:`2596`, :pr:`2626`)

  A link schema's ``minContains`` or ``maxContains`` violation now says how many links matched: where it said
  ``None of ["SPEC_1"] are valid under the given schema``, which was untrue whenever some links matched, it says
  ``["SPEC_1"] has less than 2 items valid under the given schema`` (or ``has more than 1 item``).
  0.64 changes no message; it fixes ``multipleOf`` for numbers past ``f64`` precision, and rejects a
  ``contentEncoding: base16`` string holding a character whose uppercase form is a hex digit.

- ⚡️ A need that does not set a link type takes the link type's default (or a predicate's) as a new list of the
  same links, rather than a deep copy of each link: a project of 1452 needs and 484 link types builds about 15 %
  faster (24.0 s to 20.4 s on Python 3.13, 27.5 s to 23.3 s on Python 3.12, measured locally). A default holding a
  dynamic function is still copied deeply. No output changes. (:pr:`2616`)

Bug fixes
.........

- 🐛 **An appended style keeps every class's look**: a :ref:`needextend`'s ``:+style:`` adds
  its classes after a comma and a blank, so ``:style: red`` and ``:+style: green_bar`` give ``red, green_bar``, and
  the need's card and its node in a :ref:`needflow` or ``flow()`` draw both classes. The append joined with a blank,
  which merged the need's last class and the first appended one into one token, ``red green_bar``: the card drew
  ``red`` and a bare ``green_bar`` class that no style rule names, and a diagram neither class's
  :ref:`needs_styles` look, with no warning. Only the parts that are not empty are joined, a computed part
  (``[[copy("status")]]``) by the text it resolves to, blanks alone being empty, so an empty ``:+style:`` leaves no
  trailing blank, and an append onto an unset style sets it as written. An appended text is taken as written:
  ``:+style: , green_bar`` on ``red`` gives ``red, , green_bar``, whose empty token is no class.
  Every other string option still joins an append with a blank.
  ``ENV_DATA_VERSION`` is 38: the first build after upgrading reads every document again.
  **(changed output)** (:pr:`2623`)

- 🐛 **A blank between a variant's name and its** ``:`` **is ignored**: ``<<v1 :a, b>>`` kept the blank in its
  condition, ``"v1 "``, which names no :ref:`needs_variants` key, so the condition was evaluated as an expression and
  the field failed with ``name 'v1' is not defined`` -- or, where the need has a field named like the variant, read
  that field instead of the variant. The blanks between a condition written without brackets and its ``:`` are now
  dropped, as those before the condition and after the ``:`` already were, so ``<<v1 :a, b>>`` names the variant
  ``v1`` as ``<<v1:a, b>>`` does, in a field and in a needflow's ``:border_color:`` alike. A condition in brackets
  is taken as written: ``<<[ v1 ]:a, b>>`` reads as it did (:ref:`needs_variant_support`).
  **Changed output**: where a need has a field named like the variant, ``<<safety :a, b>>`` resolved silently from
  that field; the variant now decides, as it does without the blank. (:pr:`2621`)

- 🐛 **A** ``schema`` **key of** ``[needs]`` **in** :ref:`needs_from_toml` **is ignored, as ubCode ignores it**: a
  ``[needs.schema]`` sub-table holding a ``schema_``-prefixed key (``schema_debug_path``) stopped the build with a
  ``KeyError``, and a ``schema`` that is not a table was an ``Error loading 'needs_from_toml' file`` warning and nothing
  of the file was read. The sub-table never set anything (its keys without the prefix were skipped), and ubCode does not
  read it. The ``schema_*`` options are keys of ``[needs]`` itself (``schema_definitions_from_json = "schemas.json"``),
  as they always were; a ``schema`` key is now ignored, as any other unknown key of ``[needs]`` is. (:pr:`2619`)

- 🐛 **A word ending in** ``_`` **in a need card's label no longer ends the HTML build** (:issue:`2613`): the need
  card parses its labels as inline reStructuredText -- a link type's ``outgoing`` and ``incoming`` labels (by
  default its name and ``<name> incoming``), the field names
  :func:`meta_all <sphinx_needs.layout.LayoutHandler.meta_all>` shows, the lines of a layout and the ``prefix``
  of its ``meta``, ``image`` and ``link`` -- and a reference no card can resolve ended the build with
  ``AssertionError: References must have "refuri" or "refid" attribute`` (or a ``KeyError`` or
  ``NotImplementedError``): a word ending in ``_`` such as ``see_``, a field or link type named ``a_`` (set through
  ``:a\_:``, MyST or :ref:`needimport`), and a footnote, citation or substitution reference (``[1]_``, ``[CIT]_``,
  ``|sub|``). Each is now shown as written, ``see_``, and the build goes on; ``**strong**``, roles and a
  reference with an embedded URI are drawn as before. (:pr:`2614`)

- 🐛 **A field or link type whose name ends in** ``_`` **is one warning** (:issue:`2610`): docutils reads a
  reStructuredText option's name as inline markup and may read a name ending in ``_`` as a hyperlink reference, so
  ``:a_:`` reaches the directive as the option ``a``, and a field or link type named ``a_`` is not set by it
  (``Unknown option 'a'``, or, where ``a`` is declared too, ``a`` set instead). Each such name, from ``needs_fields``,
  ``needs_extra_options``, ``needs_links``, ``needs_extra_links``, a need type's ``fields`` or ``links``, or their
  :file:`ubproject.toml` tables, is now one ``needs.option_name_underscore`` warning naming its declaration; the name
  is declared and works as before. **A** ``-W`` **build of a project declaring such a name now fails on it**: rename
  the field or link type, or add ``"needs.option_name_underscore"`` to ``suppress_warnings``
  (:ref:`option names and case <needs_option_name_case>`). (:pr:`2612`)

- 🐛 **A link type's older keys no longer end the build, and lose a PlantUML needflow in fewer places**
  (:issue:`2607`): PlantUML loses the whole diagram where an arrow's brackets come before its first line character
  (``-``, ``.``, ``=``, ``~``), and a ``style``, ``style_part``, ``line`` or ``color`` was written there:
  beside an empty ``style_start`` and a ``style_end`` starting with ``<``, a head (``o->``), a blank, ``=`` or ``~``,
  and beside a ``style_start`` of blanks alone or ending in a head (``<``, ``o``, ``*``).
  Where ``style_start`` holds no line character, the brackets are now written right after the first line character
  of the arrow (``<-[dotted]>``, ``o-[dotted]>``, ``=[dotted]>``),
  drawn with the heads, the direction and the length the arrow has without them,
  but for a ``style_end`` with a second line character before a direction word,
  or before a ``0`` with more of the arrow after it
  (``<`` and ``--up->`` are ``<-[dotted]-up->``), which is still lost;
  a ``style_start`` that holds one, and ends holding brackets of their own (``-[norank]->``),
  which PlantUML would draw otherwise, are written as before (:ref:`needflow_style_start`).
  A ``style`` or ``style_part`` with a blank around a token or an empty piece (``dotted, #AA0000``, ``dotted,``)
  lost the PlantUML diagram too; it is given to PlantUML trimmed of blanks, its empty pieces left out
  (:ref:`links_style`).
  And a ``style``, ``style_part``, ``style_start`` or ``style_end`` that is no string (a number, ``None``, a list)
  in ``needs_links`` or ``needs_extra_links`` ended the build with a Python exception on Graphviz,
  and a ``style_start`` or ``style_end`` on PlantUML too:
  it is drawn as the link type's look reads it, a ``style`` with no line and no colour
  and a ``style_start`` or ``style_end`` as empty,
  but for a ``style`` or ``style_part`` that is truthy on PlantUML, written in the brackets as before;
  on Graphviz, a ``style_start`` and a ``style_end`` that are both empty or no string
  get the existing ``Unknown link start/end style ''`` warning, where the build ended.
  Such a value is now also said, once per link type and key, as a new ``needs.config`` warning,
  in ``needs_links``, ``needs_extra_links`` and their ``ubproject.toml`` tables
  (a need type's ``links`` already reported it, and ignores the key):
  a ``-W`` build of such a project now fails on it;
  write the value as a string, or add ``needs.config`` to ``suppress_warnings``.
  Every arrow whose text changed lost its diagram, or the build, before. (:pr:`2609`)

- 🐛 **A need naming a layout that is not defined no longer ends the build** (:issue:`2324`): written on the need
  (:ref:`need_layout`), carried by a record :ref:`needimport` reads, given by a :ref:`needextract`'s ``:layout:``, or
  naming a card of :ref:`needs_card_layouts` that was skipped when it was compiled (an ``extends`` naming no
  specification, regions no grid can draw), the name is reported as a warning of a new type, ``needs.layout_unknown``,
  naming the need, the layout and the layout used instead: :ref:`needs_default_layout`, or ``clean`` when that one is
  not defined either. The name a need carries is checked on the need, as a dead link is, and on the same builds (every
  build that reads or writes a page, and from Sphinx 8 one that does neither too): every need of the project that is not
  hidden and not external, once, at the need where it has a location, however often it is drawn, also one no builder
  writes (none under ``needs_include_needs = False``). A hidden or an external need is reported only where it is
  drawn (by a view, or a hidden need drawn collapsed under :ref:`needs_hidden_needs`), while that page is written; a needextract's ``:layout:`` is reported while its page is written, at the need it
  draws. A report made while a page is written is made again only by a build that writes that page. Where the need was
  drawn, the name ended the build with ``SphinxNeedLayoutException``: such a project did not build before, and a
  ``-W`` build of it now fails on the warning, as on any other. Newly warned is a project in which such a need was
  never drawn: one built only with the ``needs`` builder, which draws no need, or one that defines a layout in
  :file:`conf.py` only under a tag and uses it in needs under ``.. only::`` of that tag. It built without a word, and
  now gets one warning per such need, which fails a ``-W`` build. Define the layout, or add
  ``"needs.layout_unknown"`` to ``suppress_warnings``, which silences every such name, also of a need that is drawn.
  An error inside a layout's own lines (an unknown layout function or grid, an argument a function refuses) still ends
  the build. (:pr:`2598`)

- 🐛 **An unresolvable** :ref:`needs_default_layout` -- empty, or naming no layout (a skipped card of
  :ref:`needs_card_layouts` among them) -- is one ``needs.config`` warning, on the builds that check the needs' layout
  names, and ``clean`` is used in its place; it ended the build at the first need drawn with it. It is checked with
  those names, when the needs are post-processed, so a layout an extension adds before the documents are read
  resolves; one that ``add_need_layout`` adds after that step (from a ``doctree-resolved`` handler, say) is drawn, but
  reported as not defined. A project whose every need names a layout of its own built with such a value without a
  word, and now gets the warning. (:pr:`2598`)

- 🐛 A card of :ref:`needs_card_layouts` with ``collapse = "open"`` draws the meta region's toggle, starting
  open whatever the need's ``:collapse:`` says, as ``"closed"`` draws it starting closed; it drew no toggle, so a
  reader could not close the meta region. The compiled layout says so with a new optional keyword of the
  ``collapse_button`` layout function, ``fixed=True`` (the button starts as ``initial`` says, whatever the need's
  ``:collapse:`` says), which a :ref:`needs_layouts` entry can use too. ``"honour"`` and ``"closed"`` compile and
  draw as they did. (:pr:`2598`)

- 🐛 A card of :ref:`needs_card_layouts` with ``header = false`` and a meta region (and neither a footer nor a side
  region) is drawn, the meta region above the content, on a new grid, :ref:`grid_simple_headless`; it was skipped
  as not expressible, and a need naming it ended the build. With a footer or a side region it is still skipped,
  and a need naming it is now a ``needs.layout_unknown`` warning. No other grid changes. (:pr:`2598`)

- 🐛 **Changed default**: a card of :ref:`needs_card_layouts` whose ``side`` region names no ``position`` draws it on
  the right; it drew it on the left. A project with such a card sees its side column move: write
  ``position = "left"`` to keep it where it was. A card extending one that names a position (``clean_l``, say) keeps
  that position, and the built-in layouts (``clean_l``, ``clean_r``, ``focus_l``, ``focus_r``, ...) do not move.
  (:pr:`2598`)

- 🐛 In the places below that take a need id, a :ref:`need part <need_part>`'s address ``ID.part`` reads as its need,
  as a link to a part already did.

  The places: the targets of :ref:`role_need_outgoing` and :ref:`role_need_incoming`, the :ref:`needuml_jinja_uml`
  and :ref:`needuml_jinja_flow` functions and the links ``import()`` follows, the ``:start:`` of :ref:`needsequence`,
  the ``need_id`` of ``copy`` and of ``links_from_content``, and the ``from`` of a :ref:`derived field
  <needs_derive>`'s ``copy`` and ``content_links`` rules; ``links_from_content`` and ``content_links`` read the
  need's whole content. ``:need_incoming:`` given a part address lists the links that point at the part,
  its own back links. The roles, the needuml functions and needsequence ended the build on a part
  address, and ``copy``, ``links_from_content`` and a rule's ``from`` reported an error and gave no value. An
  address naming a part its need does not have is
  treated as an id naming no need, except that the two roles report it as ``:need:`` reports a missing part.
  **Changed output**: a ``:need_outgoing:`` or ``:need_incoming:`` naming no need, which ended the build too, is now
  reported as ``:need:`` reports one (a ``needs.link_ref`` warning) and rendered as an unresolved reference. The need
  card's outgoing row and the list ``:need_outgoing:`` renders show a link to a part of an external need as they show
  one to a local part, linked to the part's anchor as ``:need:`` links it, where they showed the need's id and linked
  the need. (:pr:`2551`, :pr:`2553`, :pr:`2567`)

- 🐛 Seven more places read a :ref:`need part <need_part>`'s address ``ID.part``, or a link to a part, as a link to a
  part is read: the address is split once at its first ``.``, and names the need when the need has the part.

  - :ref:`needextract` given ``REQ_1.p1`` extracts ``REQ_1``, where it read the address as it read any argument naming
    no need (as a filter, reported as invalid, or, under an id pattern accepting it whole, as an id naming no need).
    An argument that is the address of a part an existing need has always names that need, also when it could be read
    as a filter: given a need ``var`` with a part ``flag``, ``var.flag`` extracts ``var``. Any other argument is read
    as before, an address of a part the need does not have included.
  - :ref:`needextend` given a part address still refuses it, with the same warning and strictness, now saying that
    the address names a part of the need and to extend the need.
  - :ref:`needflow`'s ``:root_id:`` naming a part starts the walk at the part's need, where it drew nothing, and the
    walk follows a link to a part to the part's need. The walk's first incoming step follows only the links that
    point at the part, its first outgoing step follows the need's links, and every later step follows the links of
    the need it reaches.
  - A schema's network rule validates the need a link to a part names, where it reported a broken link
    (:issue:`2337`).
  - A link to the empty part, ``REQ_1.``, which no need has, keeps its ``.`` where the link is stored, written to
    needs.json and reported, where the ``.`` was dropped.

  Given to needextend or ``:root_id:``, an address naming a part its need does not have is treated as an id naming no
  need, and a link to one stays a dead link.

  **Changed output**:

  - A ``:root_id:`` diagram whose needs link to parts now holds the needs those links lead to.
  - A :ref:`needtable` link cell splits a link at its first ``.``, where it took the second dot-separated segment as
    the part, and writes a link to a part its need does not have as text, as it writes a link to a need that does not
    exist, where it linked ``#ID.part`` (:issue:`2488`). A link naming a need whole, whose id holds a ``.``, is
    written as before.
  - A needflow edge is drawn as a part edge when its link names a part, so a link from a need whose id holds a ``.``
    is drawn as a link between needs, where it was drawn as a part edge (:issue:`2488`).
  - A link written ``REQ_1.`` is ``REQ_1.`` in needs.json, in its dead-link warning and in a filter
    (``"REQ_1." in links``), where it was ``REQ_1``. So a needtable link cell writes it as text, a needflow draws no
    edge for it and its walk does not follow it from the need that holds it (it still counts in ``REQ_1``'s back
    links, so a walk into ``REQ_1`` reaches the need holding it), and a schema's network rule reports it as a broken
    link, where each read it as a link to ``REQ_1``.

  The first build after upgrading reads every document again. (:pr:`2552`, :pr:`2553`)

- 🐛 The text of a :ref:`need part <need_part>` written ``(id) text`` no longer keeps the white space after its
  ``(id)`` (:issue:`1437`): ``(p1) first`` has the text ``first``, where it had ``" first"``, and a text written on the
  line after its ``(id)`` no longer starts with a line break. White space at the end, which a MyST role can hold, is
  removed too; white space and line breaks inside the text are kept. White space is Unicode's ``White_Space``. No
  part id changes, and a part with no ``(id)`` keeps its whole text as written. A part a record states keeps its
  text as given wherever that part is kept, as the ``parts`` of an external need are, but for its line breaks
  where a need whose content is read takes it (see the entry on the parts a record states, above).

  **Changed output**: a part's text wherever it is shown or read: in needs.json ``parts`` (and ``content.parts`` of
  the draft format 2a1); as ``content`` in a filter; in the text of ``:need:`` and of a need card's link to a part,
  whose 30-character cut (:ref:`needs_role_need_max_title_length` for ``:need:``) now counts from the first word; in
  :ref:`needtable` ``:show_parts:`` rows and :ref:`needflow` labels, so a needflow image is written again under a new
  name; and on the page where a part directly follows a character other than white space, such as punctuation:
  ``(\ :np:`(p1) first`)`` renders ``(first p1)`` where it rendered ``( first p1)``. A filter comparing
  ``content == " first"`` must drop the space. The first build after upgrading reads every document again. (:pr:`2555`)

- 🐛 A :ref:`need part <need_part>` in a need's content no longer stops a builder from writing its page. ``text``,
  ``man`` and ``epub`` ended the build on a page with a part (``departing unknown node type: NeedPart``), and
  ``texinfo`` warned ``unknown node type``: only ``html`` and ``latex`` knew the node. A writer, another extension's
  included, now gets such a part as the inline text it is, with its id and its link. **Changed output**: ``xml`` and
  ``pseudoxml`` no longer write a ``NeedPart`` element around a part; the part's ``inline`` (class ``need-part``, the
  part's id) inside it is written as before. ``html`` and ``latex`` output does not change. (:issue:`2556`, :pr:`2558`)

- 🐛 A :ref:`needflow` drawn with the graphviz engine renders when it draws a :ref:`need part <need_part>` with no
  text, or a need with no title: ``dot`` refused the empty ``<b></b>`` that took the text's place, and the whole
  diagram was not rendered. Such a node is now labelled by its type and id. The PlantUML engine was not affected.
  (:issue:`2557`, :pr:`2558`)

- 🐛 A :ref:`needflow` drawn with the graphviz engine renders when it draws a need whose type has an empty title in
  :ref:`needs_types`: ``dot`` refused the empty ``<font point-size="12"></font>`` that took the type's place, and the
  whole diagram was not rendered. A node whose type title is empty, or white space only, now has no type line and
  is labelled by the rest (its title, where it has one, and its id); a :ref:`need part <need_part>` keeps its
  ``(part)`` line. Every other node's label does not change. (:pr:`2561`)

- 🐛 A page with a :ref:`needflow` drawn with the graphviz engine builds with the ``epub`` builder, which ended the
  build on it (``departing unknown node type: NeedflowGraphiz``): ``epub`` writes with the html writer but looks the
  visitors of a node up under its own name, and another extension sphinx-needs loads registers one there, so a node
  registered for ``html`` alone was unknown to it. Every node sphinx-needs registers for ``html`` is now registered
  for ``epub`` with the same visitors. So a ``:need:`` role in the title of a page that a toctree lists, and a
  :ref:`need part <need_part>` in a section title, no longer end an ``epub`` build either. **Changed output**: a
  :ref:`needtable` in an epub carries the attributes it carries in html (``data-needstable-*`` on the table,
  ``data-*`` and ``scope`` on its rows and header cells). ``html``, ``latex`` and every other builder's output does
  not change. (:pr:`2561`)

- 🐛 A :ref:`needlist`, :ref:`needtable` or :ref:`needextract` that lists a need on a page the ``latex`` or ``texinfo``
  builder leaves out, such as an ``:orphan:`` page or one only another of the ``latex_documents`` reaches, no longer
  ends the build (``sphinx.errors.NoUri``). The need is listed, its text with no link, as Sphinx writes a
  cross-reference whose target the builder leaves out. Where the need's page is written, nothing changes, and the
  output of every other Sphinx builder does not change. (:issue:`166`, :issue:`347`, :issue:`902`, :issue:`1288`,
  :pr:`2564`)

- 🐛 An incremental build no longer keeps needs of :ref:`needs_external_needs` that an earlier build loaded and the
  sources no longer give. Such needs stayed in the environment beside the current ones, and kept warning, when a
  source's ``id_prefix``, ``json_path``, ``json_url`` or ``version`` changed, when a source was removed, or when a need
  was removed from a source's file, until a build started from a fresh environment (``-E``). The needs the previous
  build loaded are now removed before the sources are loaded again. That step removes nothing else: a need of the
  project that has taken one of their ids, and an external need an extension added through ``add_external_need``, are
  left as they are. A fresh build does not change. The first build after upgrading reads every document again.
  (:issue:`2523`, :pr:`2565`)

- 🐛 An incremental build re-writes the page of a need showing a value copied from another need, a derived ``copy``
  rule's ``from`` or the ``need_id`` of ``copy`` naming it, in two cases where the page kept the old value until a
  full build: the need named has a ``.`` in its id and changed, and a need whose id is a part's address ``ID.part``
  was added or removed in another document, so the copy reads that need, or the part's need again. The page of the
  need a :ref:`needextend` names by an id holding a ``.`` is re-written when the extend changes, likewise. (:pr:`2567`)

- 🐛 A :ref:`need part <need_part>`'s ``title`` is its text, wherever a part is read, as a :ref:`needtable` row and
  ``:need:`` already showed it; :ref:`filter_string` said a part keeps its own, and the code read the title of the
  part's need (:issue:`2356`). A need's own ``title`` does not change, and a :ref:`needflow` with its default labels
  shows a part's text as before.

  **Changed output**: a filter that meets a part reads its ``title`` as its text, whether or not it asks for parts.
  The filter of a :ref:`needtable`, :ref:`needlist`, :ref:`needflow`, :ref:`needgantt`, :ref:`needpie` or
  :ref:`needbar`, or of :ref:`need_count`, that tests ``title``, a needflow's :ref:`highlight <needflow_highlight>`
  or :ref:`border_color <needflow_border_color>`, a needgantt's :ref:`milestone_filter <needgantt_milestone_filter>`
  and a :ref:`sort_by <option_sort_by>` ``title`` now match or order a need part by its text, where the view's
  filter tests need parts (:ref:`needs_views_include_parts`), so such a view lists, counts or marks a need's parts
  only where their text matches, where it matched them by their need's title:
  ``:filter: title == 'Alpha'`` listed the need titled *Alpha* and each of its parts, and now lists the need alone.
  A needlist line of a part shows the part's text (``p1: brake fast``), where it showed its need's title
  (``p1: Alpha``); a needgantt element of a part is labelled by its text; a needtable sorted by ``title`` sorts the
  rows of parts by their text. A filter or join that asks for parts (``include_parts``) and tests ``title`` --
  :ref:`links_from_filter`, a derived ``links`` rule's ``where``, and the joins of :ref:`links_from_match` and of a
  ``links`` rule with ``join`` -- matches a part by its text, and no longer matches the parts of a need by the need's
  title, so the links it derives can change. In Python, ``NeedPartItem["title"]``
  (:py:class:`~sphinx_needs.need_item.NeedPartItem`, what an extension, filter code, a
  :ref:`filter-func <filter_func>` or a dynamic function reads of a part) is the part's text, and a custom
  :ref:`needs_diagram_template` that reads ``{{title}}`` gets the part's text. The need's title is the title of the
  need a part's ``id_parent`` names: a filter meant for the parts of a need names that need, such as
  ``is_part and id_parent == "REQ_1"``. needs.json does not change, except through such a derived link and the back
  links it gives. (:pr:`2570`)

- 🐛 A :ref:`needtable` with :ref:`show_parts <needtable_show_parts>` lists a :ref:`need part <need_part>` once,
  under its need, where a filter matching the need and the part listed the part twice: as a row of its own, and
  again under its need (:issue:`336`). A part the filter matches whose need is not a row keeps its row of its own.
  This is decided before the sort and the ``:max_items:`` cap.

  **Changed output**: such a table has fewer rows, and its ``:max_items:`` cap counts a need with its parts as one
  entry, so it can keep more needs than before, and its notice and ``needs.max_items`` warning give the smaller
  total. A part the filter matched is listed once, under its need, without the row style its own row had:
  ``:style_row:`` is not applied to a ``:show_parts:`` row. This fix changes no table without ``:show_parts:``; such
  a table whose filter or sort reads ``title`` changes through the fix above. (:pr:`2570`)

- 🐛 A :ref:`needgantt` draws an element whose title holds a line break or brackets, or is empty, where PlantUML
  refused the whole chart. A need part's title is its text, where each of these is ordinary, and a need's title could
  hold them too. The element's label is now its title on one line, each run of white space one space, the
  element's id when the title is empty, and each bracket written so that the chart draws it as a bracket.

  **Changed output**: a double space, a tab or a no-break space inside a title is drawn as one space. A title
  with single spaces and no bracket is drawn as before. (:pr:`2570`)

- 🐛 The text of a :ref:`need part <need_part>` role is on the page where the role makes no part. A second role
  with a part id its need already has, such as ``(p1) the second`` after ``(p1) the first``, and a role outside
  every need rendered nothing, in every builder: ``Marks the first p1 and the second here.`` read ``Marks the first
  p1 and  here.``. Such a role is now its text, as plain text: no id, no anchor, no link and no ``need-part``
  class. The first role of an id is still the part, and the ``needs.duplicate_part_id`` warning, still one per
  repetition, now says so (``Need 'REQ_1' already has a part 'p1': the first role of an id marks the part, this
  one is shown as plain text.``), where it said the part "may get overridden", which has not been so since 6.0.0.
  A role in a section title is not changed and still shows no text.

  A part's address ``ID.part`` is now an anchor in ``latex`` and ``texinfo`` output. LaTeX wrote no label for it,
  so every link and :ref:`need <role_need>` reference to a part was an undefined reference in the PDF, and texinfo
  wrote the anchor at the end of the output file, so a link to a part landed there. Both now anchor it at the start
  of the part's text, once per page: where a page shows the part twice, as a ``needextract`` of a need on the
  need's own page does, at the first, as a browser does with an id a page holds twice. A part is not anchored at
  its text in a caption (of a figure, a code block or a ``literalinclude``), where a LaTeX anchor stops
  ``pdflatex``, so there it is left as it was in both, nor, in texinfo, in text that writer writes as plain text
  (an admonition's title, a hyperlink's text, a ``centered`` line), so its anchor stays where it was.

  **Changed output**: the repeated and the outer roles' text, in every builder; in ``latex``, a label at the start
  of each part, once per page: ``\phantomsection\label`` in running text, a bare ``\label`` in a title, none in a
  caption; in ``texinfo``, its ``@anchor`` there instead of at the end of the file. A part in ``html``,
  ``dirhtml``, ``singlehtml`` and ``epub`` is written byte for byte as before, its id on the ``need-part`` span,
  and so is a part in ``xml`` and ``pseudoxml``. Stored parts, ``needs.json``, filters and links do not change.
  (:pr:`2577`)

Documentation
.............

- 📚 Three corrections: the example under :ref:`needs_default_style` set ``needs_default_layout`` to
  ``'border_yellow'``, which is neither the option nor a style; it sets ``needs_default_style = 'yellow_border'``.
  The class list under :ref:`layouts_styles` printed the style class as ``needs_style_needs_blue``; it is
  ``needs_style_blue``, and the list now shows the line a build writes, ``needs_type_<type>`` included.
  :ref:`needs_flow_link_types` and :ref:`needflow_link_types` taught the setting as choosing the link types a
  needflow draws; it changes no diagram on either engine (a needflow without ``:link_types:`` draws every link
  type but the summary ones), and the two pages now say so. The setting is not deprecated. (:pr:`2598`)

Internal changes
................

- 🧪 A contract for :ref:`need parts <need_part>` and a conformance corpus that pins it,
  ``tests/fixtures/parts_conformance.toml``: a part is an id, a text and the links that point at it, of one need,
  with no fields, no type and no outgoing links. Its cases, one project each, pin the role's grammar, which need a
  part belongs to, a repeated id, the address ``ID.part[condition]``, links to a part and their back links, and what
  a part answers in a filter that asks for parts; ``design/parts-contract.md`` states the rules and names what is
  not on the page yet. This repository is the corpus's repository of record, and ubCode vendors it. One case is
  marked as an expected failure of sphinx-needs: a hidden need has no parts (:issue:`1321`). No behaviour changes.
  (:pr:`2550`)

.. _`release:9.3.0`:

9.3.0
-----

:Released: 19.11.2026
:Full Changelog: `sphinx-needs-v9.2.0...sphinx-needs-v9.3.0 <https://github.com/useblocks/sphinx-needs/compare/sphinx-needs-v9.2.0...sphinx-needs-v9.3.0>`__

Qualified need directives lead this release: every need type is also written ``.. need:<type>::`` (a
``{need:<type>}`` fence in MyST), and :ref:`needs_directive_name` says whether the bare ``.. <type>::`` is the need
where another directive has that name too, so a project keeps both sphinx-design's ``step`` and a need type
``step``. A need id may name a namespace: with :ref:`needs_namespaced_ids` on, ``nc::m2::REQ_1`` is the need
``REQ_1`` in the namespace ``nc::m2``, and ``c.in_namespace()``, ``c.id.ns`` and ``c.id.local`` select by it. The
switch is off by default in 9.x and on by default from 10.0: set it either way to keep a project's reading through
that release. Two further additions are opt-in: the draft ``needs.json`` format 2a1 (experimental), whose records
carry each need's source from project to project, and :ref:`needs_import_restrict_content`, which parses imported
content with file insertion and raw markup switched off. Templates render with minijinja 3.1, where 9.2.0 used 2.x,
and a value a template builds itself may print differently. Several fixes change output; two to read before
upgrading: a boolean is no longer accepted as an ``integer`` or ``number`` value (:pr:`2540`), and a filter that
fails where it is tested need by need, or a needsequence or needgantt over a part link, a dead link or an unknown
link type, no longer ends the build (:pr:`2541`). ``ENV_DATA_VERSION`` is 28, was 25: the first build after
upgrading reads every document again. This release requires ub-needs-exchange 1.2.0 and ub-project 1.3.0.

Improvements
............

- ✨ **Namespaced ids**, opt-in: with :ref:`needs_namespaced_ids` on, a need id holding ``::`` names a namespace,
  ``nc::m2::REQ_1`` being the need ``REQ_1`` in the namespace ``nc::m2``, and a filter selects a namespace and
  everything below it with ``c.in_namespace("nc")`` (:ref:`namespaced_ids`, :pr:`2517`)

  Turn it on with ``needs_namespaced_ids = True`` (``[needs] namespaced_ids = true``). It is off by default in the
  9.x series and **on by default from 10.0**: set it either way to keep a project's reading through that release.
  With it on, an id is split at its last ``::``, each segment before it made of ASCII letters, digits, ``_`` and
  ``-``; the id itself is unchanged, the need's key, anchor and ``needs.json`` id, and a link names it whole. In a
  filter, ``c.id.ns`` is the namespace as text (``""`` for none), ``c.id.local`` the local id, and
  ``c.in_namespace()`` compares by segments, so ``nc`` does not select ``ncx::REQ_1`` (:ref:`filter_namespace`); in
  Python a need has ``id_ns``, ``id_ns_segments`` and ``id_local``. The three filter names are defined in every
  project; off, every need is in no namespace. The filter names and the attributes are experimental; the switch is
  not.

  A project that does not set the switch sees no change but one full re-read of its sources after upgrading (every
  need now stores its namespace). A project that turns it on sees, besides the new names:

  - :ref:`needs_id_regex` and a need type's ``id_regex`` accept an id whose local id matches, or which matches as a
    whole: with the default pattern ``nc::REQ_00001`` is accepted, and every id accepted before still is. As the
    local id is tried first, a pattern cannot refuse a namespace (``^(?!.*::)…`` accepts ``nc::REQ_1``);
  - an id the project writes or generates that holds ``::`` but does not split cleanly (``A::::B``,
    ``std::vector<int>::size``) is kept as a plain id and reported as ``needs.id_namespace``, which fails a ``-W``
    build until the id is corrected, the switch is turned off again, or the warning type is suppressed
    (``suppress_warnings = ["needs.id_namespace"]``); imported and external needs are not reported;
  - a dead link or a ``:need:`` role naming a bare id that no need has, and exactly one need has as its local id in a
    namespace, ends ``(did you mean 'nc::REQ_2'?)``;
  - an ``id_prefix`` ending in ``::`` on :ref:`needimport` or :ref:`needs_external_needs` puts the imported needs
    into that namespace.

- ✨ A filter that reads ``c.id.ns``, ``c.id.local`` or ``c.in_namespace()`` while :ref:`needs_namespaced_ids` is
  off is reported as ``needs.namespaced_ids_off``, naming the filter, once per place it is written (once per build
  where the place gives no location, such as a constraint): every id is plain then, so ``c.in_namespace("nc")``
  selects no need and ``not c.in_namespace("nc")`` every need. The answer is unchanged; turn the switch on, or
  suppress the warning type (``suppress_warnings = ["needs.namespaced_ids_off"]``). With it, a ``c.is_a`` naming
  no need type (``needs.filter_type``) is no longer lost in a ``calc_sum`` filter over a computed field, nor at a
  place with no location (a constraint, say) that shares its filter string with a ``copy`` filter (:pr:`2518`)

- ✨ :ref:`needs_import_restrict_content`, opt-in: the content of a need :ref:`needimport` creates, and the text its
  templates render, is parsed with docutils' file insertion and raw markup switched off: an ``include``,
  ``literalinclude``, ``csv-table :file:`` or ``raw`` in it does not run, a ``needimport`` in it reads no file, and
  MyST's raw HTML in it is removed (``needs.import_restrict``). Turn it on with
  ``needs_import_restrict_content = True`` (``[needs] import_restrict_content = true``); it is off by default in 9.x
  and planned to be on by default in a later release. It narrows what imported content can do and is no substitute
  for trusting the file: its entry lists what it does not cover, filter strings, which are evaluated as Python, among
  them (:issue:`2259`, :pr:`2542`)

- ✨ **Qualified need directives and** :ref:`needs_directive_name`: every need type is also written
  ``.. need:<type>::`` (a ``{need:<type>}`` fence in MyST), and a project chooses whether the bare ``.. <type>::`` is
  the need where another directive has the name too (:pr:`2507`)

  ``need`` is a Sphinx domain of sphinx-needs' own that serves each need type's directive under its qualified name,
  whatever else the project loads (:ref:`need_qualified`). :ref:`needs_directive_name`, and a ``directive_name`` in a
  :ref:`needs_types` entry for one type, say what the bare name is: ``"claim"``, the need, over the other directive (what
  a need type has always done); ``"yield"``, the other directive, so a project keeps both sphinx-design's ``step`` and a
  need type ``step``, written ``.. need:step::``; or ``"qualified"``, never the need. Both keys are read from
  ``ubproject.toml`` too (``[needs] directive_name``), where ubCode reads them.

  While neither is given, a need type taking another directive's name is one ``needs.directive_name_clash`` warning
  that names the fix, in place of Sphinx's ``directive 'step' is already registered and will not be overridden
  [app.add_directive]``, which said the opposite of what happened. It is silent where ``app.add_directive`` is
  suppressed, as Sphinx's was. A need type named as a ``std`` or primary-domain directive (``glossary``, ``data``),
  which a bare directive never reached, is now reported the same way, where nothing was said. A need type's
  ``directive`` with a ``:`` is a ``needs.config`` warning and its entry is ignored, and ``add_need_type`` refuses it.

- ✨ **needs.json format 2a1 (experimental draft)**: write it with :ref:`needs_json_format_version` ``= "2a1"``,
  off by default (:pr:`2484`)

  Each need in a 2a1 file carries its source: the lines of its directive in the file it is written in, each file it
  was included through, the needs.json it was imported from, and the docstring or the service it came from, innermost
  first, then the page it is placed on, with its sections. A record is ``{id, type, fields, links, content,
  source}``: every value of the fields its need type declares (a default and a typed empty too: the file carries no
  schema), but for a ``null``, which is left out and read as unset, links as a bare id or ``{id, part, condition}``,
  and nothing computed -- no back links, no ``is_*`` or
  ``type_*`` keys, none of format 1's location keys. The ``needs`` builder, :ref:`needs_build_json` and the per-id
  builder obey the option; :ref:`needs_json_exclude_fields`, :ref:`needs_builder_filter`,
  :ref:`needs_reproducible_json` and :ref:`needs_json_include_link_conditions` apply, while
  :ref:`needs_json_remove_defaults` and :ref:`needs_file` are ignored, each with a warning. The format is
  :ref:`needs_builder_format_draft`.

  :ref:`needimport` and :ref:`needs_external_needs` read a 2a1 file, and an imported or external need keeps the
  source its record carries before the hops of this build, so re-exporting it writes them all: the source travels
  with a need from project to project. Each such hop names the project it belongs to (``origin``). What the need
  answers about where it is from (``docname``, ``lineno``, ``sections``, ``section_name``, ``signature``,
  ``is_external``, ``external_url``, ``c.source``) is what it answers read from a format-1 file. A ``needimport``
  ``:filter:`` or a ``target_url`` template over the record itself sees less: its fields, links and content, and
  ``docname``, ``sections``, ``section_name`` and ``signature``, but no ``lineno``, ``is_*``, ``type_name``,
  ``external_url`` or other computed key.

  A 2a1 file is readable only by the release that wrote it, and each build that writes one says so in a
  ``needs.beta`` warning (a build that writes no ``needs.json`` is not warned). Sphinx-Needs 9.1.0 and 9.2.0 refuse
  it with one warning per reader that names its format version, 9.0.0 with one that its ``'versions' is missing``,
  and 8.5.0 aborts the build on it. At the default, ``1``, the ``needs.json`` is written exactly as before, but for
  one case that crashed: a :ref:`needs_file` with no ``versions`` (a 2a1 file, say) is one ``needs.json_load``
  warning and a new file, where the build stopped with a ``KeyError``.

- ⬆️ Templates render with minijinja 3: ``minijinja>=3.0.5,<4``, which was ``~=2.15`` **(changed output)** (:pr:`2475`)

  The data sphinx-needs hands a template prints as before: need fields, ``needs_render_context`` and the
  :ref:`needreport` variables are Python values, printed as Python prints them. What moves is a value a template
  builds itself, mostly towards Jinja2's behaviour:

  - a list or map a template writes, and every filter result, prints with Python's quoting (``{{ ['a'] }}`` is
    ``['a']``, was ``["a"]``), and ``items``, ``dictsort`` and ``groupby`` give tuples (``[('a', 1)]``);
  - ``tojson`` spaces its output as ``json.dumps`` does (``{"a": [1, 2]}``, was ``{"a":[1,2]}``);
  - ``round`` rounds half to even (``2.5|round`` is ``2.0``), and a negative precision rounds (``15|round(-1)``
    is ``20``);
  - ``//`` and ``%`` follow Python (``7 // -2`` is ``-4``); ``1 / 0`` is an error, where it printed ``inf``;
    ``2 ** -1`` is ``0.5``, where it was an error; ``-foo.bar`` negates the attribute, where it was an error;
  - ``title`` keeps an apostrophe's letter (``Don't``), ``min``, ``max`` and ``sort`` on several attributes ignore
    case, ``'%s'|format`` and ``'{}'.format`` print a float in full, ``find`` counts characters, and ``islower``
    and its siblings answer as Python's do;
  - ``int`` takes ``default=`` and ``base=``, and ``min``, ``max``, ``sum`` and ``join`` take ``attribute=``;
  - a macro whose name starts with ``_`` cannot be imported from another template.

  It also fixes three faults of 2.x: ``{{ 'abc'.count('') }}`` hung the build forever (it is ``4``), one panic in a
  template broke every later render on its environment, and a filter that rendered a template on its own environment
  deadlocked. The full list is minijinja's own
  `changelog <https://github.com/mitsuhiko/minijinja/blob/main/CHANGELOG.md>`__.

- ⬆️ Templates render with minijinja 3.1: ``minijinja>=3.1.0,<4``, which was ``>=3.0.5,<4`` **(changed output)**
  (:pr:`2500`)

  The data sphinx-needs hands a template prints as before. What moves is again a value a template builds or tests
  itself, mostly towards Jinja2's behaviour:

  - ``true`` and ``false`` compare and sort as ``1`` and ``0``: ``[true, 2, false, 1, 0]|sort`` is
    ``[False, 0, True, 1, 2]``, which was ``[False, True, 0, 1, 2]``, ``[true, 1]|unique|list`` is ``[True]``,
    ``{true: 'a', 1: 'b'}`` is the one-key map ``{True: 'b'}``, and ``[true, 0, false]|min`` is ``0``;
  - ``max`` and ``groupby`` keep the first of equal items: ``max(attribute='a')`` of two items with the same ``a``
    is the first, ``['B', 'b']|max`` is ``B``, and ``groupby('k', case_sensitive=false)`` names a group by its first
    spelling;
  - an undefined value is empty, as in Jinja2: ``|length`` and ``|count`` of it are ``0``, ``|first`` and ``|last``
    are empty, and ``|items`` is ``[]``, where each was an error; ``none|reverse`` is an error, where it was empty;
  - ``title`` and ``capitalize`` follow Unicode's case mappings (``'ΟΔΟΣ'|title`` is ``Οδος``, and
    ``'ǆemal'|capitalize`` is ``ǅemal``);
  - a map reverses: ``{'a': 1, 'b': 2}|reverse|list`` is ``['b', 'a']``, and ``|last`` of it is ``b``, where it was
    an error;
  - a negative repeat is empty (``'ab' * -1`` is ``''``, and ``[1] * -2`` is ``[]``), where it was an error;
  - ``replace`` takes a count (``'aaa'|replace('a', 'b', 2)`` is ``bba``).

  It also turns two panics into ordinary results: ``4 is divisibleby(0)`` is an error that says it cannot calculate
  ``4 % 0``, and a slice with a negative step works (``[1, 2, 3][5:0:-1]`` is ``[3, 2]``). The full list is
  minijinja's own `changelog <https://github.com/mitsuhiko/minijinja/blob/main/CHANGELOG.md>`__.

- 👌 :ref:`needs_from_toml` is read as `TOML 1.1 <https://toml.io/en/v1.1.0>`__, through ub-project 1.3.0, which
  this release requires: an inline table may span lines or end with a trailing comma, a string may use the ``\e``
  and ``\xHH`` escapes, and a time or a datetime may leave out its seconds; valid TOML 1.0 reads as before
  (:pr:`2476`)

Bug fixes
.........

- 🐛 :ref:`needs_json_format_version` can be set on the command line: ``-D needs_json_format_version=2a1`` writes a
  2a1 file

  Sphinx converted a ``-D`` value by the type of the option's default, the integer ``1``, so ``2a1`` was dropped as
  an invalid number and the file was written in format 1. The value is now passed through as the text it is, and the
  text ``"1"`` is format 1 wherever it is set (``-D needs_json_format_version=1``, ``conf.py``, ``ubproject.toml``);
  from ``conf.py`` and ``ubproject.toml`` it was reported as an unknown value. Unset, the option still reads the
  integer ``1``. A build whose value differs from the previous build's reads the project again, so that it writes the
  file in the format asked for on every supported Sphinx (on Sphinx 7.4 a build that read nothing wrote no file);
  ``-D needs_json_format_version=1`` after a build that left the option unset, or the reverse, is such a build: the
  text and the integer are both format 1 and differ as values (:issue:`2530`, :pr:`2539`)

- 🐛 A :ref:`needsequence` over need ids holding ``::`` (or another character PlantUML refuses in a name, such as
  ``-``) renders, and shows each participant by its title or its id (:pr:`2515`)

  It wrote each need id as it is as a PlantUML participant name. For a participant that sends a message, which is
  declared with its title, an id such as ``SUPPLIER::USER_A`` (which the default :ref:`needs_id_regex` accepts) or
  ``USER-A`` made the diagram a PlantUML syntax error, and so did a receiver that sends none, but for one whose id
  holds ``:``, which was drawn wrongly instead (``SUPPLIER::B`` as a participant ``SUPPLIER`` with the message
  ``:B: …``). A participant is now named as :ref:`needflow` names a need in a PlantUML diagram, over the
  participants of the one diagram: each character PlantUML refuses in a name becomes ``_``, and two ids that become
  the same name are told apart by a numeric suffix. What the reader sees keeps its text: a participant that sends a
  message shows its title, and a receiver that sends none shows its id, as before; in a diagram where such a
  receiver's name is not its id, every such receiver is declared, in the order the arrows reach them. The message
  labels are unchanged, and a diagram whose ids hold none of those characters is written as before. The first build
  after upgrading reads every document again.

- 🐛 The default item of a :ref:`variant <needs_variant_support>` may hold ``::``, as a need id such as
  ``SUPPLIER::REQ_2`` does (:pr:`2515`)

  ``<<[False]:X, SUPPLIER::REQ_2>>`` read its last item as the variant name ``SUPPLIER`` with the value ``:REQ_2``,
  so the field or link was left empty with a ``needs.dynamic_function`` warning that ``name 'SUPPLIER' is not
  defined``. What remains of a variant is now its default value when it holds no single ``:`` (one with no ``:``
  beside it), so the value is ``SUPPLIER::REQ_2``. While a single ``:`` remains, an item's name ends at its first
  ``:``, as before: a variant reads differently only where the colons left in it all stand in runs of two or more
  (``<<x:nc::A, nc::B>>``, ``<<a:::b>>``), and ``<<debug::need:`X`>>`` still names ``debug``. The first build
  after upgrading reads every document again.

- 🐛 :ref:`needs_build_json_per_id` and the :ref:`needs_id builder <needs_id_builder>` encode the characters of a need
  id that a file name cannot hold on every system, such as ``:``, in the name of the need's file **(changed output)**
  (:pr:`2515`)

  Each file was named ``<id>.json`` with the id as it is, so ``SUPPLIER::REQ_1``, which the default
  :ref:`needs_id_regex` accepts, gave ``SUPPLIER::REQ_1.json``, a name Windows refuses, and an id holding ``/`` could
  not be written (an error). ``<`` ``>`` ``:`` ``"`` ``/`` ``\`` ``|`` ``?`` ``*``, the control characters U+0000 to
  U+001F and ``%`` are now each written as ``%`` and two upper-case hex digits (``SUPPLIER%3A%3AREQ_1.json``), in both
  needs.json formats. The file of an id holding none of them keeps its name, and every file's content is unchanged;
  files an earlier release wrote under the old name are not removed. Not handled: an id too long for a file name,
  Windows' reserved device names (``NUL``, ``CON``, …), and names differing only by case.

- 🐛 An ``id_prefix`` of :ref:`needimport` or :ref:`needs_external_needs` leaves a longer ``::``-joined id in a
  need's content as it is **(changed output)** (:pr:`2515`)

  The prefix rewrites each id of the file written in a need's content, and it took ``:`` as a word boundary, so with
  the file id ``PLAIN_1`` and the prefix ``SUP::`` the text ``other::PLAIN_1`` became ``other::SUP::PLAIN_1`` and
  ``PLAIN_1::x`` became ``SUP::PLAIN_1::x``, although neither names the file's ``PLAIN_1``. A file id directly after a
  ``::`` that follows a letter, digit, ``_`` or ``-``, or directly before a ``::`` that one of those follows, is now
  left as it is, whatever the prefix; any other character beside the ``::`` (white space, punctuation, a third ``:``,
  the end of the text) joins nothing. So an id of the file that itself holds ``::`` (``nc::REQ_1``) is still rewritten
  as a whole, and so are an id beside a single ``:`` (``:need:`PLAIN_1```, ``PLAIN_1: text``) and one before a ``::``
  that ends the text or is followed by white space (``see PLAIN_1::`` before a literal block). Each id of the file is
  tested on its own, so where a longer file id is now left as it is, a shorter file id inside it may be rewritten:
  with the file ids ``REQ_1.SUB_2`` and ``SUB_2``, ``x::REQ_1.SUB_2`` becomes ``x::REQ_1.SUP::SUB_2``, where it was
  ``x::SUP::REQ_1.SUB_2``. The first build after upgrading reads every document again.

- 🐛 A one-word :ref:`needextend` argument holding ``(``, ``=``, ``'`` or ``"`` is a filter **(changed output)**
  (:pr:`2515`)

  ``needextend`` read every one-word argument as a need id, so ``c.this_doc()``, ``c.is_a('req')`` and
  ``status=="open"``, written without a space, were reported as ids that do not exist (and ended the build under
  :ref:`needs_needextend_strict`). A one-word argument holding any of ``(``, ``=``, ``'`` or ``"`` is now a filter;
  every other one-word argument is an id, as before, so a comparison without ``=`` such as ``priority>3`` is still
  read as an id (write it ``"priority>3"``). A one-word argument naming an existing need whose id holds ``(``,
  ``=``, ``'`` or ``"`` is now a filter too; write it ``<id>`` (``<REQ_001(A)>``), as ``<…>`` still forces an id.
  The first build after upgrading reads every document again.

- 🐛 A filter that is not a Python expression no longer aborts the build where a view's ``:filter:``, the
  ``needextract`` argument, a ``needpie`` or ``needbar`` ``:filter:`` or line, ``need_count``, needuml's ``filter()``,
  :ref:`needs_warnings` or :ref:`needs_builder_filter` takes it (:pr:`2515`)

  ``needextract:: nc::missing`` (an id the :ref:`needs_id_regex` refuses is read as a filter), or the same string as
  the ``:filter:`` of a ``needtable``, ``needlist``, ``needflow``, ``needgantt``, ``needextract``, ``needpie`` or
  ``needbar``, a line of a ``needpie`` or ``needbar``, a ``need_count``, needuml's ``filter()``, a
  :ref:`needs_warnings` entry or the :ref:`needs_builder_filter`, ended the build with ``invalid syntax``. It is now
  one ``needs.filter`` warning naming the string and the error, at the directive, where there is one, and it
  matches no need. ``needextend``'s filter form and ``copy(filter=...)``, which reported such a string already, keep
  their messages. needflow's ``:highlight:``, needgantt's ``:milestone_filter:``, :ref:`needs_constraints` and
  needsequence's ``:filter:`` report it too, as any filter that fails there (:issue:`2252`). Not changed: a filter too
  deep for Python's parser still ends the build, as before.

- 🐛 Every link condition reads back as it was written, one that ends in ``]`` or starts with ``[`` included, so a
  ``needs.json`` written with link conditions keeps them through :ref:`needimport` and :ref:`needs_external_needs`
  **(changed output)** (:issue:`2489`, :pr:`2494`)

  A condition runs to the closing brackets that end the link, as many ``]`` as it was opened with:
  ``REQ_001[status in ["open"]]`` and ``REQ_001[[x == a[0]]]`` are the conditions ``status in ["open"]`` and
  ``x == a[0]``. A need directive with such a link was refused (``needs.create_need``), and ``needimport`` and
  external needs dropped its condition without a warning, also from a needs.json sphinx-needs wrote itself. A
  condition that starts with ``[`` read back as another condition, or not at all: one that also ends with ``]`` is
  now written with one space after the opening brackets (``REQ_001[[ [x] == a[0]]]``), which the reader drops, and
  one that does not is read where the link closes with fewer brackets than it opened with (``REQ_001[[1] == y]``).
  Every link that was read without a warning is read as before; a link that was malformed may now read as a link
  with a condition.

- 🐛 A ``:need:`` reference to a part of an :ref:`external need <needs_external_needs>` names the part and links
  its anchor **(changed output)** (:issue:`2487`, :pr:`2493`)

  It rendered the external need's bare id and linked the need, so the part was lost, and so was a text given in the
  role. It is now written as a reference to a part of a need of the project: the part's text and the full
  ``ID.part`` (``first part text (UP_001.p1)``), or the role's text, keeping the external need's css class. The link
  goes to the part's anchor, ``#UP_001.p1``, when the fragment of the external need's URL is the need's id, alone or
  after the ``id_prefix`` of one of the project's external sources, as on the default ``…/<docname>.html#<id>``.
  A ``target_url`` of another shape is linked as it is.
  A reference to a whole external need still renders its id, also with a text given in the role.

- 🐛 A part id repeated in one need is reported once, as ``needs.duplicate_part_id``, and no longer also as a part
  "not associated with a need" (``needs.part``); the first part of the id is still the one kept (:issue:`2485`, :pr:`2492`)

- 🐛 ``add_need`` warns, once per need, of the ``parts`` it was given that a need on a page drops (:issue:`2486`, :pr:`2492`)

  A need on a page takes its parts from its content (its :ref:`need_part` roles), which replaced the given ones
  silently. The result is unchanged: a given part whose id the content marks takes the content's text, and an
  external or a hidden need keeps the parts as given. Now each other given part id is named in one ``needs.part``
  warning.

- 🐛 A ``full_title`` that is not a string no longer aborts the build: ``create_need`` refuses it with a warning,
  and a ``needservice`` need takes no full title from a link type or a value that is not a string (:issue:`2479`, :pr:`2491`)

  ``create_need``, ``add_need``, ``generate_need`` and ``generate_need_id`` raise ``InvalidNeedException``
  (``invalid_value``, "full_title must be a string, not list") for a ``full_title`` that is neither ``None`` nor a
  string, which a producer reports as it reports any refused need. That holds whether or not an ``id`` is given:
  without one they raised ``AttributeError: 'list' object has no attribute 'encode'``, which ended the build, and
  with one the value was ignored. A ``needservice`` datum's ``full_title`` is the full
  title a need without an id has its id hashed from only when it is a string and the project has no link type of
  that name, as for a sphinx-codelinks one-line marker; it is still the need's link or field. So a service need
  whose ``full_title`` is a list (a link type, or a field declared as an array) is created, with the id of its
  title, and one whose ``full_title`` is a link given as a string now has the id of its title, where it had the
  id of the link's value **(changed output)**.

- 🐛 A link type named ``full_title`` is kept on ``needimport``, external needs and codelinks multi-line needs
  (:issue:`2466`, :pr:`2477`)

  A needs.json written by sphinx-needs 5.0 or earlier carries a legacy ``full_title`` string on every need: in a
  project with such a link type it is now read as that need's link targets, one warning per unknown target
  (``link_outgoing``, or ``external_link_outgoing`` for an external need), where it was dropped silently; filter
  those needs out with the ``needimport``'s ``:filter:``, or rename the link type (the only way out for external
  needs).

- 🐛 ``needimport``'s own warnings name the file and line the directive is written on, not the parser's running
  line, under an ``rst_prolog`` or an include **(changed output)** (:issue:`2463`, :pr:`2478`)

  Inside an included file they named the including page; they now name the included file and the line the needs
  the directive imports record, also in an include sliced by ``:start-line:``. Every warning of one directive names
  that one place, those about its records (an empty id, a need that cannot be created, unknown keys) included. A
  ``needimport`` that another extension generates is written in no file, and is still reported at its page.

- 🐛 A field or link type named ``description`` is kept on ``needimport``, external needs and codelinks multi-line
  needs, also on a need without content, so a project's own needs.json reads back as written, unless it is written with
  ``content`` excluded **(changed output)** (:issue:`2465`, :pr:`2481`)

  sphinx-needs before 4.0 wrote a need's content as ``description``; that legacy ``description`` is now read as the
  content only when the record has no ``content`` key, after its schema defaults are merged -- the rule of
  ub-needs-exchange 1.2.0, which this release requires. A need without content, which sphinx-needs writes as
  ``"content": ""`` (or, with ``needs_json_remove_defaults``, as the schema's ``content`` default), lost its
  ``description`` field into the content, and a need with neither content nor a ``description`` (a nullable field
  written as ``null``) was refused. A link type of that name was refused on ``needimport`` and external needs and lost
  on a codelinks block. A body-less codelinks block without an id and with an empty title is given the id codelinks
  predicts for its duplicate check and ``[docs]`` link, and a body-less imported need no longer warns
  ``needs.import_doctype`` under ``:parse_by_doctype:``. A file written with ``content`` excluded
  (``needs_json_exclude_fields``) has no ``content`` key and reads as a pre-4.0 file, as before: its ``description``
  is taken as the content.

  A hand-written record with an empty ``content`` beside a ``description`` meant as its content now keeps the content
  empty, and, in a project that declares no ``description``, an imported need reports that key as unknown
  (``needs.unknown_import_keys``, or ``needs.unknown_external_keys`` for external needs); move the text into the
  ``content``. One whose ``content`` is not a string (``null``, ``0``, ``false``, ``[]``, ``{}``) beside a
  ``description`` is refused, as such a ``content`` already is without one.

- 🐛 A filter string with leading spaces or tabs selects what it selects without them in :ref:`needs_warnings`,
  :ref:`needs_builder_filter`, a ``needpie`` line, needuml's ``filter()``, the filter of the dynamic functions ``copy``,
  ``links_from_filter`` and ``links_from_match``, and a quoted :ref:`needextend` argument **(changed output)**
  (:issue:`2521`, :pr:`2537`)

  ``" status == 'open'"`` was refused there as ``not valid`` (``unexpected indent``) and matched no need: a
  ``needs_builder_filter`` written so exported none, a ``needextend`` extended none and the dynamic function failed,
  while a constraint or a link condition read the same string past its padding, as Python's ``eval`` does. These places
  now read past exactly what ``eval`` reads past, spaces and tabs (a newline or a form feed followed by a space is
  still refused, as ``eval`` refuses it); a ``c.is_a`` in such a string naming no need type is reported
  (``needs.filter_type``) as in the unpadded one; and a warning quoting the filter quotes it as written. A
  :ref:`derived field's <needs_derive>` ``where`` and ``test`` are the exception: a declared rule, which must parse as
  written, so a padded one is still refused (``needs.derive_invalid``). A directive option such as ``:filter:`` was
  never affected: docutils strips it.

- 🐛 A ``c.is_a`` naming no need type is reported once at each place it is written, with the place's file and line
  (an external need's link condition names the need), where a filter is tested need by need -- a :ref:`needflow`
  ``:highlight:``, a :ref:`needgantt` ``:milestone_filter:``, a :ref:`needsequence` ``:filter:``, a link condition --
  and at each of two :ref:`needextend`\ s of one document with the same quoted filter **(changed output)**
  (:issue:`2528`, :pr:`2537`)

  There, ``needs.filter_type`` was reported once per build for the string with no location, however many places wrote
  it, and a place with no location sharing the string (a constraint) took their report; a highlight, milestone filter
  or sequence filter that no need was tested on, and the second of two such ``needextend``\ s, were not reported. It is
  now reported together with ``needs.namespaced_ids_off``, at the same places and as often; a constraint, which has no
  location, is still reported once per build for its string.

- 🐛 A boolean is no longer accepted as an ``integer`` or a ``number``: ``true`` or ``false`` in such a field, or as
  an item of an array of either, is refused as any other value of the wrong type is **(changed output)**
  (:issue:`2533`, :pr:`2540`)

  Python counts a ``bool`` as an ``int``, so the type check let a boolean through: the need was created holding it,
  the schema validation then reported it (``sn_schema_violation.field_fail``), and a filter such as ``effort > 0``
  was true for it. A :ref:`needimport`, :ref:`external <needs_external_needs>` or ``needservice`` record holding such
  a value is now refused with that route's own warning (``needs.import_need``, ``needs.load_external_need``,
  ``needs.load_service_need``), and so is a record that takes a boolean default from the file's own
  ``needs_schema``. A project's own code calling the creation API (``create_need``, ``add_need``,
  ``add_external_need``, ``ingest_need_record``, ``generate_need``) with such a value gets the
  ``InvalidNeedException`` it gets for any other value of the wrong type, where the need was created before
  (silently, with ``needs_schema_validation_enabled = False``). A boolean ``default`` or ``predicates`` value of
  such a field is reported as ``needs.config`` and not used, and on a need type as ``needs.type_conflict`` (it was
  refused as ``needs.type_widening`` before). A dynamic function or variant data returning a boolean for such a
  field is reported as ``needs.dynamic_function``, and the value is dropped. An integer is still a ``number``.

- 🐛 A filter that fails where it is tested need by need -- a :ref:`needflow` ``:highlight:``, a :ref:`needgantt`
  ``:milestone_filter:``, a :ref:`needsequence` ``:filter:``, a :ref:`needs_constraints` check -- no longer aborts the
  build (:issue:`2252`, :pr:`2541`)

  A filter there that is not Python (``nc::MISSING``), names what a need does not have (``ab == 1``), raises while it
  is evaluated (``int('x') == 1``) or is a constant ended the build with a traceback (``NeedsInvalidFilter``). It is
  now reported as a view's ``:filter:`` reports it: one ``needs.filter`` warning naming the string and the error, at
  the directive, however many needs it fails on. It matches no need it fails on and answers every other need, so a
  filter that fails on every need highlights no need, makes no task a milestone and draws no message. A constraint
  check, which has no directive, is reported once, ending ``(from constraint 'c1', check 'check_0', first on need
  'REQ_1')``, and is not evaluated on a need it fails on: it neither passes nor fails there, runs no ``on_fail``
  action, and the need's ``constraints_results`` and ``constraints_passed`` are what they would be had the check not
  been declared. A filter that works selects what it selected.

- 🐛 A :ref:`needsequence` or :ref:`needgantt` over a link to a need part, or to a need that does not exist, or with
  a link type that does not exist, no longer aborts the build (:issue:`2336`, :pr:`2541`)

  Both looked a link up as a whole need id, so a link such as ``USER_B.p1``, and a dead link, ended the build with a
  ``KeyError``. A link to a part the need has is now a link to the need owning the part (a needsequence message to
  ``USER_B``, a needgantt constraint at ``[USER_B]``). A link to a part the need does not have (``USER_B.nopart``),
  like a link to a need that does not exist, is a dead link: it is left out of the diagram, as needflow draws no edge
  for it, and the dead-link check reports it, as it did (``needs.link_outgoing``). In a needsequence's
  ``:link_types:``, a link type written in another case (``LINKS``), which the directive accepts, ended the build; it
  is now walked as the link type it names (``links``). A back-link name (``links_back``) gets the directive's
  "Unknown link type" warning (``needs.needsequence``) and is walked, as before. A name that is neither a link type
  nor a back-link name ended the build right after that warning; it is now left out after it. A name in a
  needgantt's ``:starts_with_links:``, ``:starts_after_links:`` or ``:ends_with_links:`` that is no link type (a
  back-link type such as ``links_back`` included) ended the build (``SphinxNeedsLinkTypeException``); it is now one
  ``needs.needgantt`` warning with the same text, at the directive, and is left out.

.. _`release:9.2.0`:

9.2.0
-----

:Released: 04.11.2026
:Full Changelog: `sphinx-needs-v9.1.0...sphinx-needs-v9.2.0 <https://github.com/useblocks/sphinx-needs/compare/sphinx-needs-v9.1.0...sphinx-needs-v9.2.0>`__

Where a need comes from is the first story of this release. Each need records the places its text came through --
the file its directive is written in, an included fragment, the needs.json it was imported from, the test report it
was read from, the code entity a sphinx-codelinks marker is attached to -- and a filter reads them as
:ref:`c.source <filter_source>`: ``c.source.kind``, ``path``, ``line``, ``paths`` and ``symbol`` select the needs
traced from code under ``../src/``, the needs of one test report or those written in one fragment, answered without
``eval``. Extensions create needs through the new :func:`~sphinx_needs.api.need.create_need`, with the fields and
links as two mappings and one ``NeedItemSource``, and ask which option a need type's directive takes with
``resolve_need_option``; ``add_need`` is deprecated in its favour, and a new section of the API page says
:ref:`what is public <api_public>`. The second story carries on the per-type model of 9.1.0: a link type derives a
chain's far ends as links, a ``summary`` link type marks a shortcut across the trace, ``c.is_a('req')`` follows
``inherits``, a need type declares a ``severity``, the back links it must receive and the shape of its ids, an
extension declares a field on its own need types alone (``add_field(..., types=[...])``) and a project's
``needs_types`` entry narrows an extension's type, ``copy`` takes ``where`` and ``any`` / ``all`` take ``empty``.
Several fixes change output: a need from a ``needimport``, a ``needservice`` or a sliced include records the line it
is written on, a need inside a C, C++ or JavaScript domain object takes that object's name as its ``signature``, a
hidden need is located as a visible one in its place is, and an incremental build re-writes every page showing a
need that changed. A directive option now matches a field or link type ignoring case, and two names equal ignoring
case are a configuration error that stops the build. The first build after upgrading reads every document again.
This release requires ub-project 1.2.0.

Improvements
............

- ✨ ``c.source`` in a filter reads where a need comes from: the needs traced from code under ``../src/``, the needs
  from one test report, the needs written in an included fragment (:ref:`filter_source`)

  Beside ``c.this_doc()`` and ``c.is_a()``: ``c.source.kind`` is the producer (``import``, ``external``,
  ``report``, ``code``, ``generated``, ``page``), ``c.source.path`` and ``c.source.line`` the file the need is
  written in and its line there, ``c.source.paths`` every file it came through that the build records, innermost
  first (test membership: it may gain entries), and ``c.source.symbol`` the qualified name of the code entity a
  traced need is attached to; ``c.source.document`` and ``c.source.sections`` are aliases of the need's ``docname``
  and ``sections``. A path is relative to the source directory, with ``..`` for a file outside it. A facet the
  build does not know yet is ``None`` -- the path of an imported or an external need, or of a test case -- and
  later releases only fill it. The facets are in the portable filter language, answered without ``eval``, and
  computed only where a filter reads them. They are not available in a field predicate, a :ref:`needimport`
  ``:filter:`` or a variant condition, where the error says so. ``docname``, ``sections``, ``lineno``,
  ``is_import``, ``is_external`` and ``signature`` are unchanged.

- ✨ A link type derives a chain's far ends as links: ``copy`` of ``id`` and ``collect`` of a link type, over a
  link type, declared on a link type (:ref:`needs_derive_link_chain`, :issue:`2370`)

  ``{ kind = "copy", field = "id", over = "satisfies" }`` on a specification and
  ``{ kind = "collect", field = "chain", over = "implements" }`` on the rungs below give every need of the chain the
  requirements it traces to as links, and each requirement the needs that reach it as back links. Each link is kept
  once by its target and part, its condition dropped; a dead link is carried, and reported where it is written.
  Such a link type is a summary (``summary = false`` beside the rule is refused), counts toward
  ``needs.derive_dense``, and is computed with the link types: an ``over`` naming back links, and a ``field`` naming
  a value field or back links, are refused at load (``needs.derive_invalid``), and needs reading one another's chain
  around a ring are ``needs.derive_cycle``. ``over`` may name a union, read through its members, so a chain climbs
  several link types at once (``over = "trace_up"``); a ``collect`` of its own link type over a link type another
  kind of rule computes is refused. A dead link carried is flagged (``has_dead_links``) and drawn forbidden only as
  the link type it is written in says. A ``collect``, or a ``copy`` over a link type another rule computes, links needs
  its need does not name, so in a project with one every change of a need re-writes every need-relevant page on an incremental build (:ref:`incremental_builds`).
  On a field, ``copy`` and ``collect`` are unchanged.

- ✨ **Summary link types**: ``summary = true`` on a :ref:`needs_links` entry, or on a need type's entry of a link
  type declared on need types alone, marks a link type whose links are shortcuts across the trace rather than steps
  in it, such as a test result linked straight to the requirements it covers (:ref:`needs_derive_summary`,
  :issue:`2370`)

  It works as any link type wherever it is named (a filter, a needtable column, a rule's ``over``, a needflow's
  ``:link_types:``, a schema rule), and a need holds its links and back links as usual; but a :ref:`needflow`
  without ``:link_types:`` neither draws it nor walks it from ``:root_id:``, so a diagram does not show every path twice.
  The schema of the ``needs.json`` marks it, and its back links, ``"summary": true``, and a ``union`` cannot name it as
  a member (``needs.derive_invalid``). It is set on the link type for every need type: on a link type declared on
  need types alone, by the first need type's entry declaring it, which the others may repeat or leave out (another
  value is ``needs.type_conflict``, that entry ignored); on one declared in ``needs_links``, a need type's entry giving
  it is a ``needs.config`` warning. In a rule it is no key (``needs.derive_invalid``); ``copy = true`` beside it is a
  ``needs.config`` warning, and nothing is copied into ``links``. Without it nothing changes.

- ✨ ``c.is_a('req')`` is true for a need whose type is ``req`` or inherits from it (:issue:`2322`, :issue:`2402`)

  ``type == 'req'`` compares the type's name alone; ``c.is_a('req')`` follows :ref:`inherits <needs_types_fields>`,
  directly or through other types, as the project's need types declare it: with ``sys_req`` inheriting ``req`` and
  ``hw_req`` inheriting ``sys_req``, it selects the needs of all three, as ``type in ['req', 'sys_req', 'hw_req']``
  does. It reads the need's type and the need type declarations, and no field: a need carries no list of its types.
  A name that is no need type selects nothing; a string literal naming one is reported as ``needs.filter_type``, with
  the type it is the title of or is close to: once per filter and place it is written, once per filter string where
  it has no place (such as a derived field's ``where``), and once per :ref:`needs_warnings` entry, naming it.
  Silence a deliberate one with ``suppress_warnings = ["needs.filter_type"]``. It is a check beside
  ``c.this_doc()``, in the portable filter language with a string literal as its argument, answered without
  ``eval``, and in the ``eval`` tier for any other argument. It reads the need alone, so it is available in a
  filter configured in ``conf.py`` and in a
  derived field's ``where``, where ``c.this_doc()`` is not; like ``c.this_doc()``, it is not available in a
  :ref:`needimport` ``:filter:`` nor in the ``predicates`` of a :ref:`needs_fields` entry. ``c.is_a`` tests the
  need's type: to follow a link type named ``is_a``, use the link. See :ref:`filter_is_a`.

- ✨ A :ref:`needs_types` entry naming a need type an extension adds narrows that type, where it was ignored
  (:issue:`2371`)

  An entry for sphinx-test-reports' ``testcase``, or any type an extension adds with ``add_need_type``, is a
  narrowing of it, as an entry naming a default type is: the keys it gives win, the ``title``, ``prefix``,
  ``color`` and ``style`` it leaves out are the extension's, and its ``inherits``, ``fields`` and ``links`` (with
  ``derive``, ``target_types``, ``minItems`` / ``maxItems``, a narrower ``schema``) apply to the type's needs, as on
  a type the project declares, whenever the extension adds the type. So
  ``[needs.types.testcase.links.evidence_for] derive = {...}`` gives test cases a derived link type of their own
  (joining on the ``case_name`` of ``test`` needs takes ``[needs.types.test.fields.case_name]`` too, once
  sphinx-test-reports declares its fields on its own types, below). The entry takes every key of a need type's,
  ``back_links``, ``id_regex`` and a field's ``severity`` (below) included, and only narrows: its declaration of a
  field the extension declares starts from the extension's, so one widening it is a ``needs.type_widening`` warning
  (one re-typing it a ``needs.type_conflict``), and is ignored. A
  bare entry still declares no type (the default types are kept beside it). A bare entry naming no default type and
  no type an extension adds is ignored as before, but reported once the schema is built, naming
  ``derive_by_type`` as the spelling that attaches a rule to a type the project does not declare -- the
  documentation now says that is what ``derive_by_type`` is for, rather than only that it is older. The GitHub
  services' types are not narrowed: an entry with a ``title`` and a ``prefix`` replaces one, and a bare entry for one
  is ignored, with a warning naming the service's type. See :ref:`narrowing an extension's type <needs_types_extension>`.

- ✨ An extension declares a field on its own need types alone: ``add_field(name, description, types=[...])``
  (:issue:`2372`)

  The field is the extension's declaration -- its schema, ``nullable`` and default -- on the need types named (and
  the types inheriting from them), and absent on every other type, exactly as a field a project's need type entries
  declare alone: ``None`` there, and a value set there is one ``needs.undeclared_for_type`` warning. A project need
  type that carries the field names it in its entry (``[needs.types.test.fields.case_name]``, an empty entry
  included), which declares it there too; a ``needs_fields`` entry of the same name is the field, on every type, as
  before. A type named that nothing declares when the schema is built is one ``needs.config`` warning, the field
  declared on the others. ``FieldsSchema.declaring_types(name)`` names the types declaring a field declared on need
  types alone, either way, and the needs.json schema writes such a field nullable where the extension's declaration
  is not, with a ``null`` default where it gives no literal one (so ``needs_json_remove_defaults`` leaves the key
  out). sphinx-test-reports declares its eighteen fields this way from 4.0.0. See
  :ref:`fields an extension declares on need types alone <needs_types_extension_fields>`.

- ✨ Each need now records where its text came from, as a list of hops on ``need.source`` (provisional; see
  :ref:`api`, :pr:`2399`)

  ``need.source.hops`` starts at the innermost place sphinx-needs knows the need came through -- the file a
  directive is written in (an included file's own, in an include), the ``needs.json`` an imported need was read
  from, the service that made a need, an external need's page, with its sections there -- and ends at the page the need is placed on, with
  its sections and the domain objects it is written in (an external need has no such page). In a nested
  reStructuredText include, each file the need's file was included through is a hop between the two, innermost
  first and with no line (a MyST ``{include}`` is never recorded, so a chain through one records its
  reStructuredText links alone). A need an extension creates
  on its page (``NeedItemSource.on_page``, ``add_need``) records the page's file, with no line. A need in a docstring
  autodoc reads starts at a ``code`` hop of its Python file, with the language ``python`` and, where the definition
  autodoc names holds the need in its docstring, that definition's file (for a member inherited from another module,
  that module's) and its name in the file in sphinx-codelinks' Python kinds (``class Shape > method area``), with
  its qualified name rendered as sphinx-codelinks renders it (``Shape.area``, ``make.<locals>.Made``), so it
  compares with the code hop of a sphinx-codelinks marker in the same docstring. A sphinx-codelinks marker's code
  hop carries the qualified name its analysis renders (``ns::Widget::draw``, ``<Widget as Shape>::area``). A hop records a line range only where the file, read from disk, holds the need's text there: under
  reStructuredText every line of the directive equals the file's line (whole lines), under MyST the line opens the
  directive's fence with its name and title; elsewhere it records no line (it can still be wrong only where the
  file holds an identical copy of the need's text at the line the parser claims). It is provisional until it
  reaches ``needs.json``: through 9.x a minor release only adds to the shape, and a rename or a removal waits for
  10.0 (:ref:`api_public`). Nothing a filter, a table or ``needs.json``
  shows changes; the first build after upgrading reads every document again. The five concrete ``NeedItemSource*``
  classes this release started with are one class now, ``NeedItemSource`` (below); ``NeedItemSourceProtocol`` is
  unchanged.

- ✨ A derive rule of kind ``copy`` takes ``where`` beside ``over`` or ``join`` (:ref:`needs_derive_kind_copy`,
  :issue:`2246`)

  ``where`` narrows the targets before ``select`` reads them, as it does for the other kinds and for ``links`` with
  ``join``: ``select = "first"`` takes the lowest-id target that passes ``where`` and sets the field, ``"unique"``
  counts only those, and ``"list"`` keeps their values. A target the filter cannot be evaluated on is dropped, without
  a warning. A ``copy`` of the need's own field, or of the need ``from`` names, still takes no ``where``
  (``needs.derive_invalid``).

- ✨ A derive rule of kind ``any`` or ``all`` takes ``empty``, the value it gives over no candidate
  (:ref:`needs_derive_kind_any_all`, :issue:`2377`)

  Over no candidate ``all`` is ``true``, which on a requirement nothing tests reads as "every test passed";
  ``all_passed = { kind = "all", test = "status == 'passed'", over = "tests_back", empty = false }`` gives ``false``
  there instead. No candidate is what is left once ``where`` has dropped the needs it does not hold on. Unset,
  ``empty`` is the kind's own value (``all`` ``true``, ``any`` ``false``), so no existing rule changes; on any other
  kind, or with a value that is not a boolean, the rule is refused (``needs.derive_invalid``).

- ✨ A need type's declaration of a field or link type carries a ``severity``: a constraint reported, not failed
  (:issue:`2374`)

  ``severity = "warning"`` (or ``"info"``) on a ``[needs.types.<t>.fields.<f>]`` or ``.links.<l>`` entry is the
  severity of every constraint of the type's declaration -- its ``schema`` keywords, its links' ``minItems`` and
  ``maxItems``, and ``nullable = false`` -- where each was a ``violation``. The failures are reported as
  ``sn_schema_warning.field_fail`` (``sn_schema_info.*``), a warning rather than an error. A field not nullable below
  ``violation`` is asked for, not enforced: a need without it is created, the field ``None``, and reported at that
  severity (schema path ``fields > nullable``), so switching the schema validation off
  (:ref:`needs_schema_validation_enabled`) silences it; the needs.json writes such a field nullable. A type
  inheriting the declaration keeps its severity and may raise it; one lowering a severity an ancestor gives is a
  ``needs.type_widening`` warning, and is ignored. A ``severity`` on a :ref:`needs_fields` or :ref:`needs_links`
  entry, which takes none, is a ``needs.config`` warning. Without a ``severity`` nothing changes. The fields-per-type
  conformance corpus may now pin a finding's severity. See :ref:`need_types_severity`.

- ✨ A need type declares how many links it must receive: ``[needs.types.<t>.back_links.<l>]`` takes a count
  (:issue:`2375`)

  ``schema = { minItems = 1 }`` on a ``back_links`` entry named after a link type ``l`` says that every need of the
  type is the target of at least one ``l`` link, its back links ``<l>_back`` (``maxItems``: of at most so many), so a
  ``coverage-*-back`` schema rule that only counts folds into the type's declaration.
  The count is every link of ``l`` to the need, as
  ``minItems`` counts the outgoing ones (a link to a part of the need included); it is inherited, and narrowed, by
  the types inheriting from the type; it is
  checked by the schema validation once every link is final, a ``link_fail`` of the field ``<l>_back`` at the
  entry's ``severity``; a need from :ref:`needs_external_needs` is not counted, an imported need is. The entry takes a
  ``description``, ``minItems`` and ``maxItems``, and a ``severity``; any other key is a ``needs.type_conflict``, and
  so is an entry naming no link type ("did you mean" the link type it is close to). A ``links`` or ``fields`` entry
  named ``<l>_back`` is still refused, and now names the ``back_links`` entry. ``back_links`` is a key of a
  :ref:`needs_types` entry. This supersedes the proposal of :issue:`2323`. See :ref:`need_types_incoming`.

- ✨ A need type declares the shape of its ids: ``id_regex`` on a ``[needs.types.<t>]`` entry (:issue:`2373`)

  The id of a need of the type matches the pattern, beside :ref:`needs_id_regex` and the ``id_regex`` of every type
  it inherits from, checked where and as ``needs_id_regex`` is (``re.match``, an authored or a generated id, never
  an imported or external need's): a need whose id does not match is not created (``needs.create_need``, naming the
  pattern and the type that gives it). So an ``id-prefix-<type>`` schema rule folds into the type's declaration when a
  wrong id should refuse the need; one that should only be reported stays a rule. A pattern that is not a regular
  expression is a ``needs.type_conflict`` warning, and is ignored. See :ref:`need_types_id_regex`.

- ✨ ``create_need``: an extension creates a need with its fields and links as two mappings, and gets the need back
  with its nodes (:issue:`2137`)

  ``sphinx_needs.api.create_need(app, state, source, need_type, title, *, id, fields, links, content, ...)`` takes
  the need's field values as ``fields`` (the core fields such as ``status`` and ``tags``, and the project's fields)
  and its links as ``links``, kept apart from its own parameters, so any name a project gives a field can be used.
  It returns ``(need, nodes)``: the need as recorded, which an extension no longer has to look up or re-derive the
  id of, and the nodes to insert. Its location is a ``NeedItemSource`` (below), and only one: any other object,
  one with the ``NeedItemSourceProtocol`` interface alone included, is refused with a ``TypeError`` naming
  ``NeedItemSource.from_directive(self)`` and ``NeedItemSource.on_page(docname, lineno=...)``. A name
  in the wrong mapping, or one of its own arguments given in a mapping (``title``, ``content``, ...), is refused,
  naming where it belongs. This package's need directives, ``list2need`` and ``needservice``, sphinx-codelinks'
  one-line needs and sphinx-test-reports' needs are created through it; ``needimport``, ``needs_external_needs``
  and sphinx-codelinks' multi-line needs through the same path, as records. ``add_need`` is deprecated in its
  favour (see Deprecations). See :func:`~sphinx_needs.api.need.create_need`.

- ✨ Extensions that wrap or preset need directives can ask which option a need type's directive takes for a name:
  ``sphinx_needs.api.resolve_need_option(app, need_type, name)``

  It answers as the need directive matches an option it is given, against the same names -- the directive's own
  options (``id``, ``status``, ``hide``, ...) and every field and link type the project declares (one another need
  type declares alone is matched too, and the directive then reports it as not declared for this type) -- a name
  equal to one first, else one equal ignoring case, returned as declared (``"owner"`` and ``"OWNER"`` give a
  field declared ``Owner``), and ``None`` for no such option; a need type the project does not have is a
  ``ValueError``. It is available once sphinx-needs has built the build's schema, in its own ``env-before-read-docs``
  handler: from a handler at a priority above 500, or any later event. Called earlier, it raises ``RuntimeError``,
  also on an incremental build, where the previous build's schema is still in the environment. So an extension no
  longer keeps its own copy of the directive's options. See :func:`~sphinx_needs.api.configuration.resolve_need_option`.

- ✨ ``NeedItemSource``: one class for where a need comes from, public from ``sphinx_needs.api``, with
  ``NeedItemSource.from_directive(self)`` as the source of a need an extension's directive creates and
  ``NeedItemSource.on_page(docname, lineno=lineno)`` for a need at a line the caller gives (:issue:`2137`)

  The source :func:`~sphinx_needs.api.need.create_need` takes is one frozen class,
  :class:`~sphinx_needs.need_item.NeedItemSource`: the hops the need's text came through, and the location facts
  the hops cannot give yet (``lineno``, ``lineno_content``, ``parser_lineno``, ``is_import``). Every need
  sphinx-needs creates has one, and so does every need sphinx-codelinks and sphinx-test-reports create. In a
  directive, ``NeedItemSource.from_directive(self)`` records what a need directive records: the line the directive
  is written on (resolved through ``rst_prolog`` and includes), its parser line and content offset, and the file and
  page it is written in, after any hops given as ``first``; it takes any docutils ``Directive``, not only a
  ``SphinxDirective``. ``NeedItemSource.on_page(docname, lineno=lineno)`` gives a need its page and the line the
  caller passes, the source ``add_need`` built: for a need at its directive's parser line, as ``add_need`` took it
  (sphinx-codelinks' needs sit there), or at a line the directive's data names. The class's name, ``from_directive`` and ``on_page`` are
  stable, and so is reading a source through ``NeedItemSourceProtocol``; the general constructor and its keywords
  (``hops``, ``lineno``, ``lineno_content``, ``parser_lineno``, ``is_import``) are provisional, for sphinx-needs' own
  producers and advanced use, as ``hops`` and the hop types, ``NeedSourceHop``, ``NeedSourcePhysical`` and
  ``NeedSourceSemantic``, now also importable from ``sphinx_needs.api``, are, until ``needs.json`` carries them:
  through 9.x a minor release may add an optional field, a hop kind or a keyword, and a rename, a removal, or a
  change to an existing one's meaning or type waits for 10.0, because published sibling extensions construct them
  (:ref:`api_public`). A need's ``docname``, ``lineno`` and the other location keys are unchanged, and so is
  ``NeedItemSourceProtocol``, which is how a need's source is read; the first build after upgrading reads every
  document again. See :ref:`api_migrating_add_need`.

- 👌 A :ref:`needs_fields` entry naming a core field a need computes (``type_name``, ``docname`` and the other core
  fields that take no declaration) is reported as ignored, with a ``needs.config`` warning, where it was ignored
  silently. Nothing read such an entry, so no output changes, but a build run with ``-W`` (warnings as errors) that
  has one now fails until the entry is removed

- 👌 The ``needs.derive_scope`` warning at a :ref:`needextend` whose filter names a computed field says what
  computes it: "a derive rule" for a field a :ref:`derive <needs_derive>` rule computes, "a dynamic function or
  variant" for a ``[[…]]``, ``<<…>>`` or ``<{…}>``, and "a derive rule, a dynamic function or a variant" when the
  filter names fields of both, as ubCode words it (:issue:`2207`)

  It said "a dynamic function or variant" for a derived field too, where the project wrote neither. The warning's
  code and severity are unchanged.

- 👌 ``-D needs_variant_data_file`` swaps the data file, never the table it is read from (:issue:`2378`)

  The rule is now ub-project's reading contract (section 6.8), shared by every tool that reads
  :file:`ubproject.toml`, and sphinx-needs passes the value to it rather than removing keys from the toml itself.
  For a project that builds without warnings, nothing changes in the output (a project on the legacy location gains
  one ``-v`` line naming it, as it has without ``-D``): the value replaces the data file of the location
  read, ``[variants]`` or ``[needs]``, without opening the toml's own file, and that location's inline table still
  applies; ``-D needs_variant_data_file=`` (no file) replaces it by none, so the location's inline table is used
  alone. The location, the refusals and the warnings are now always those of the toml as written, so two
  projects that already warned or failed without ``-D`` now do so with it too: a ``[variants]`` declared by its
  ``data_file`` alone stays the location read, with the ``needs.variant_data_location`` warning for the
  ``[needs]`` keys beside it, where ``[needs]`` used to be read silently; and an empty or non-string
  ``data_file`` is refused. See :ref:`needs_from_toml_variants`.

- 👌 An unknown key in a field's or a link type's entry, and an unknown keyword in its ``schema``, is reported
  and ignored (:issue:`2206`)

  A key a :ref:`needs_fields`, :ref:`needs_links`, :ref:`needs_extra_options` or :ref:`needs_extra_links` entry
  does not have, such as a misspelt ``derive`` or ``target_types``, was ignored in silence, so a field meant to be
  derived stayed authorable and a link type meant to be restricted was not. Each is now one ``needs.config``
  warning, naming the entry, the key and the keys the entry has; the key is ignored and the entry kept. A
  ``severity`` in a ``needs_fields`` or ``needs_links`` entry is the one exception to the wording: its warning names
  the need type's entry that takes it (see above). A ``name`` in a ``needs_fields`` entry,
  or an ``option`` in a ``needs_links`` entry, left from the list spelling,
  is accepted in silence where it repeats the entry's name, as a migrated entry does, and reported where it
  gives another (it was always ignored: the entry is named by its key). A
  ``needs_extra_options`` entry is read for ``name``, ``description``, ``schema``, ``derive`` and
  ``derive_by_type`` alone, as before, and its other keys, such as ``nullable``, are now reported. A keyword the
  ``schema`` of such an entry does not have (``enmu``, ``minimum`` on a ``string``, ``uniqueItems`` on a link
  type), at its top or in its ``items`` or ``contains``, is one ``needs.config`` warning too, and dropped, the
  rest of the schema kept, where it stopped the build (``Invalid schema: Additional properties are not
  allowed``); so is one in the schema of a field an extension registers with ``add_field``. The keys known are
  those of the configuration's ``NeedFields``, ``NeedField``, ``NeedLinksConfig`` and ``LinkOptionsType``
  types, whose ``NeedField`` now lists the keys a ``needs_extra_options`` entry is read for, and the keywords
  those of the schema types the schema is validated against.

- 👌 A field or link type declared on need types alone whose name is close to a declared one is reported, "did
  you mean" (:issue:`2299`)

  A ``fields`` or ``links`` entry of a :ref:`needs_types` entry naming nothing declared elsewhere declares a field
  (or link type) of the need types that declare it alone, so a misspelt name, ``asl`` meant to narrow ``asil``,
  constrained nothing and was not reported. When the name is within ``difflib.get_close_matches(name, known, n=1,
  cutoff=0.8)`` of a core field an author sets, a registered field (a :ref:`needs_fields` entry, an extension's,
  a service's) or a global link type, it is now one ``needs.type_near_name`` warning, ``needs_types['req'].fields['asl']
  declares a field of need types 'req' alone; did you mean 'asil'?``; the field is declared all the same. A deliberate
  near name, such as a ``tag`` of one type beside ``tags``, is reported too: ``suppress_warnings =
  ["needs.type_near_name"]`` silences these alone. See :ref:`need_types_misspelt`.

Deprecations
............

- ⚠️ ``add_need`` is deprecated, and is removed in 10.0: ``create_need`` replaces it (:issue:`2137`)

  Each call of :func:`~sphinx_needs.api.need.add_need` is one Python ``DeprecationWarning``, at the line that
  calls it, naming ``create_need`` and :ref:`api_migrating_add_need`; it creates the need as before. It is not a
  Sphinx warning, so a build run with ``-W`` (warnings as errors) is not failed by an extension that still calls
  it, such as sphinx-codelinks 2.0 and sphinx-test-reports 3.0. An extension whose own test suite turns warnings
  into errors (``filterwarnings = error``) does fail there, on its first call of ``add_need``, until it moves to
  ``create_need``. ``create_need`` takes the need's location as one
  ``NeedItemSource`` (``NeedItemSource.from_directive(self)`` in a directive), its fields and links as two
  mappings, and returns the need with its nodes; the migration section maps each of ``add_need``'s arguments.
  ``generate_need``, ``add_external_need`` and ``ingest_need_record`` are not deprecated.

- ⚠️ A ``need_source`` that is not a ``NeedItemSource`` is deprecated on ``generate_need``, ``add_external_need``
  and ``ingest_need_record``, and is refused from 10.0, as ``create_need`` refuses it now

  An object with the ``NeedItemSourceProtocol`` interface alone, given to one of them, is one Python
  ``DeprecationWarning`` at the line that calls it, naming ``NeedItemSource.from_directive(self)`` and
  ``NeedItemSource.on_page(docname, lineno=...)``; the need is created as before. Like ``add_need``'s, it is not a
  Sphinx warning, so a ``-W`` build is not failed by it, and ``add_need`` gives no second warning for it. Only a
  ``NeedItemSource`` carries the hops a need's origin is read from, the ``c.source`` facets among them: a source
  with the protocol alone gives a need none. Reading a need's source through the protocol (``need.source``) is
  unchanged. See :ref:`api_public`.

- ⚠️ The five source classes ``NeedItemSourceUnknown``, ``NeedItemSourceDirective``, ``NeedItemSourceService``,
  ``NeedItemSourceExternal`` and ``NeedItemSourceImport`` are deprecated names of ``sphinx_needs.need_item``, and
  are removed in 10.0: ``NeedItemSource`` replaces them

  Each is a function now, taking its class's keywords and returning the ``NeedItemSource`` with the location keys
  that class gave, and reading the name (``from sphinx_needs.need_item import NeedItemSourceUnknown``) is a
  ``DeprecationWarning`` at that line. They were not documented API, and what they did beyond their keywords is
  gone: a source is a ``NeedItemSource``, so ``isinstance``, a ``match`` class pattern or a subclass naming an old
  name raises ``TypeError`` (a function is no class: test ``isinstance(source, NeedItemSource)``), ``type(source)``
  is never one of them, and an annotation ``NeedItemSourceUnknown | None`` evaluated at run time raises too;
  ``dataclasses.replace`` raises ``TypeError`` (build a new source) and ``dataclasses.asdict`` gives the one class's
  fields; the attributes ``url`` (``NeedItemSourceExternal``), ``path`` (``NeedItemSourceImport``),
  ``external_url`` and ``is_external`` (``NeedItemSourceUnknown``) are gone (read ``source.dict_repr``);
  ``dir(sphinx_needs.need_item)`` and, at run time, ``from sphinx_needs.need_item import *`` no longer include
  them (a type checker sees each as a deprecated function of its keywords); and no combination of keywords is
  refused: given ``hops``, the hops decide ``docname``, ``external_url``, ``is_external`` (but
  ``NeedItemSourceUnknown(is_external=True)`` still puts an external hop first) and, without a ``lineno``, the
  line, while a ``lineno`` given is the need's, and an ``external_url`` without ``is_external`` is dropped.

Bug fixes
.........

- ‼️ A directive option matches a field, link type or core field ignoring case, in reStructuredText and MyST alike,
  and its value is stored under the declared name (:ref:`option names and case <needs_option_name_case>`)

  docutils lowercases every reStructuredText option name, so a field or link type declared with capitals
  (``needs_fields = {"Owner": {}}``, ``needs_links = {"Satisfies": {}}``) could not be set from reStructuredText at
  all -- ``:Owner:`` and ``:owner:`` were both ``Unknown option 'owner'`` and the value was lost -- while MyST took
  ``:Owner:`` alone, and MyST's ``:Status:`` was an unknown option where reStructuredText's set ``status``. Now any
  case of the name sets it, on a need directive, a ``needextend`` (``+`` and ``-`` keys too) and a ``needservice``
  (whose service reads the declared name), and ``needs.json``, filters and tables keep the declared spelling. An
  option written exactly as a name matches it first, so no value set before changes: only an option that was an
  unknown one now lands. Where MyST writes one name twice in two cases, that option, or else the first written, keeps
  its value and the other is ignored with a warning (``needs.directive``; ``needs.needextend`` on a ``needextend``).
  **Two names equal ignoring case are now a configuration error** that stops the build: two fields, a field and a
  core field (``Status``), a field and a link type, two link types, a link type's back links and another name
  (``Tests_Back`` beside ``tests``), or a name and an option a directive reads itself (``Strict``, needextend's
  ``strict``). Names spelt alike are handled as before. The options of ``list2need``'s items, ``((name="value"))``,
  are matched exactly, as before.

- 🐛 A need a :ref:`needimport` or :ref:`needservice` creates records the line its directive is written on
  **(changed output)**

  ``rst_prolog``, an ``.. include::`` above the directive, and the include it is written in each shifted its
  ``lineno`` by the lines they insert, as they did for need directives before 8.4.0 (:issue:`1349`): a needimport on
  line 14 of a page below an include was recorded at line 33. Filters, tables, ``needs.json`` and the warnings placed
  at a need's line now give the directive's line in the file it is written in, the included file's inside an
  include. The warnings about the needs' content and rendered templates do not move.

- 🐛 A need in a sliced include records the line it is written on in the file, where it recorded its line in the
  slice **(changed output)** (:issue:`2428`)

  docutils numbers an include's slice (``:start-line:``, ``:start-after:``) from the slice's first line, so a need
  written on line 22 of a fragment included with ``:start-line: 3`` had ``lineno`` 19 in filters, tables and
  needs.json, and its file hop had no line. sphinx-needs now recovers the slice's start from the include's options, on
  docutils 0.21 to 0.23, and takes the line it gives where the file holds the directive there: the ``lineno`` of a
  need directive's need, a ``list2need`` item and a test need written in the slice (sphinx-test-reports) is the file's
  line, and so is the file hop of those and of the needs a ``needimport`` or a ``needservice`` creates. The warnings
  placed at a need's recorded line, such as a failed constraint or the "defined at" of a duplicate id, now name the
  file's line too; docutils' and Sphinx's own messages about the same text, and the warnings a directive locates
  through docutils (most of a directive's option errors), still name the slice's line. Where the slice cannot be
  matched with the file -- an ``include-read`` handler that rewrote it, a file decoded otherwise than with the
  project's ``source_encoding``, a ``:parser:`` include -- and for a need in a table cell, in ``list2need`` item
  content, in content parsed in a declared markup, or generated by a ``test-report``, the line stays the slice's.
  ``:end-line:`` and ``:end-before:`` move nothing, except on docutils 0.22 and later where a form feed above the need
  had shifted it by a line, which is now the file's line too. MyST includes are unchanged.

- 🐛 A :ref:`needs_external_needs` source whose ``target_url`` renders an absolute URL (``scheme://…`` or ``//…``)
  links to that URL, where ``base_url/`` was put in front of it (:issue:`2389`)

  With ``target_url: "{{need['remote_url']}}"``, a ``base_url: ""`` linked every need to ``/https://github.com/…``,
  and a ``base_url`` such as ``https://site`` to ``https://site/https://github.com/…``; both now link to
  ``https://github.com/…``, and the need's ``external_url`` is that URL. Every other render, ``req:REQ_1`` included,
  is still appended to ``base_url``. Two configurations change. A ``base_url`` that is itself a URL-prefix service,
  such as ``https://proxy`` in front of an absolute ``target_url``, is no longer put in front: put the prefix in the
  template instead, ``target_url: "https://proxy/{{need['remote_url']}}"``. And a template whose render starts with
  ``//`` because a leading field is empty (``"/{{need['x']}}/{{need['id']}}"`` rendering ``//REQ_1``) is now a
  scheme-relative URL, where it was ``base_url//REQ_1``: fill the field, or write the template without the leading
  ``/``.

- 🐛 A field named like a parameter of ``add_need`` -- ``state``, ``app``, ``need_type``, ``full_title``,
  ``need_source`` or ``allow_type_coercion`` -- is an ordinary field in a need directive, ``list2need``,
  ``needservice``, ``needimport`` and ``needs_external_needs`` (:issue:`2392`)

  The first need setting one ended the build with ``TypeError: add_need() got multiple values for keyword argument
  'state'``, and a need setting ``allow_type_coercion`` lost the value without a word; an external needs.json record
  carrying ``app``, ``need_source`` or ``allow_type_coercion`` ended the build the same way. A needimport or
  external record's field named ``need_type`` was overwritten by the record's type, and one named ``full_title``
  dropped as the legacy key; both are read now. Every producer now creates its needs with the fields as a mapping.
  ``add_need`` itself still takes them as keyword arguments, so an extension calling it keeps the collision of its
  own parameters' names; ``create_need`` has none. Two more names of the same kind: a field named like one of
  ``generate_need``'s own keywords (``needs_config``, ``needs_schema``, ``template_root``) no longer stops
  ``add_need`` with the same ``TypeError``, and a field the project declares under one of ``add_need``'s deprecated
  keys (``delete``, ``hide_status``, ``hide_tags``, ``links_string``) is a field through the producers, where
  ``add_need`` dropped it with a ``DeprecationWarning``.

- 🐛 An external need keeps a field named ``state`` the project declares (:issue:`2403`)

  ``add_external_need`` dropped a record's ``state`` as if it were ``add_need``'s parser state, so the field was
  ``None`` on every external need. A ``state`` that names no field of the project is reported as an unknown key of
  the source and dropped, as before.

- 🐛 A schema rule's property on an array field may give ``contains`` without ``items``
  (``"tags": {"contains": {"const": "a"}}``): the build stopped with a schema error, where the rule now applies,
  the field's item type standing for ``items``. A link type's property is unchanged.

- 🐛 A :ref:`needs_types` entry with a ``title`` and a ``prefix`` naming a need type an extension adds no longer
  stops the build with ``NeedsApiConfigException: testcase already exists as need type`` from the extension's
  ``add_need_type``: the entry narrows the type (:issue:`2371`). ``add_need_type`` still refuses a directive
  another extension added, and a default type no entry of the project names.

- 🐛 The ``needs_schema`` of a :ref:`needs.json <needs_builder_format>` writes a link type's literal default
  **(changed output)** (:issue:`2208`)

  It wrote ``"default": []`` for every link type but one derived by type alone, also for one with a literal
  ``default``, such as ``[needs.links.rel] default = ["REQ_1"]``: a reader of the schema took the wrong value for
  an absent ``rel``. It now writes that default as a need holding it writes its links, sorted and deduplicated,
  with each link's condition under :ref:`needs_json_include_link_conditions` (the default) and without it
  otherwise. A default a dynamic function or a variant computes, and a derived link type, still write
  ``[]``; a need type's own default is not written. Under :ref:`needs_json_remove_defaults` a need holding the
  link type's default now leaves it out, and a reader restores it from the file's own schema, as
  ``ub-needs-exchange`` (:ref:`needimport`, :ref:`needs_external_needs`) does; a reader that does not restore
  defaults from the schema reads such a need as having no links of that type.

- 🐛 A build that fails with :ref:`needs_build_json`, :ref:`needs_build_json_per_id` or :ref:`needs_build_needumls`
  set stops with its own error. Each of these writers ran after the failure as well and raised in turn, so a
  configuration error was reported as ``Handler <function build_needs_json ...> for event 'build-finished' threw an
  exception (exception: Needs schema has not been initialized yet.)``, with the real cause only in the chained
  traceback

- 🐛 A need takes the name of its nearest enclosing domain object as its ``signature`` however the domain writes
  that name **(changed output)** (:issue:`2394`)

  Only a name written as plain text was read, as the Python, reST and standard domains write it. The C, C++ and
  JavaScript domains usually wrap it in further nodes, so a need inside a ``c:function`` named ``cfunc`` had no
  ``signature``, and one inside a ``cpp:function`` inside a ``py:class`` took the class's name; both now take the
  function's name, which filters and needs.json show. A need whose nearest enclosing object writes its name as plain
  text keeps its value, and a need inside a ``cpp:alias`` still has none. An empty name counts as no name, where an
  empty ``desc_name`` with no content failed the build.

- 🐛 An incremental build re-writes every page showing a need that changed: a page whose needtable,
  needflow or other view lists it, whose ``:need:`` role names it, whose needs link to it or are linked
  from it, or whose need computes a value from it, kept its old values until a full build, and so did
  the needs a ``needextend`` changed or no longer changes (:issue:`2376`, :issue:`346`)

  The needs of every document re-read are compared, as read, with what that document gave before; on a
  change, the pages showing it are re-written, never re-read. An edit that changes no need, such as prose
  below the needs, re-writes nothing more, and one that only moves needs (lines added above them) re-writes
  the views and the pages whose roles name them, unless anything else in the project may read a line number. A dynamic function is read by
  its arguments, so ``copy`` of a need's own field does not make its need depend on others (a back-link
  field does: other needs write it, as they decide ``has_dead_links`` and the other values computed when the
  needs are resolved); a value of any other shape, a variant say, is taken to read every need. A changed ``needextend`` with a filter re-writes every need-relevant page,
  as does every change in a project whose needs or extends link to needs they do not name before the needs
  are resolved, or with a ``needextend`` with a filter whose dynamic function reads needs it does not name,
  and so does every change of a need that a ``needextend`` with a filter links to or copies. A view without
  a sort, such as a ``needlist`` or a ``needflow``, now lists the needs in document order on every build,
  where an incremental build listed those of the re-read documents last and a parallel one in the order
  its readers finished. Needs from
  ``needs_external_needs`` are not compared (:issue:`353`). See :ref:`incremental_builds`.

- 🔧 ``ENV_DATA_VERSION`` is 25: the first build after upgrading re-reads every document, which records
  the views and need roles each document holds and where each hidden need is (:issue:`2398`), stores each need's
  source as one class, with the hops above, computes again the selections and derived values of a filter using
  ``c.is_a``, which 9.1.0 refused, computes the
  links a ``copy`` or ``collect`` on a link type, refused until now, computes, leaves the summary link types
  out of a needflow without ``:link_types:``, records the file's line for a need in a sliced include
  (:issue:`2428`) and the directive's line for a need a ``needimport`` or a ``needservice`` creates, and locates
  each need in one walk of the doctree

- 🐛 A need with ``:hide:`` is located as a visible need in the same place is **(changed output)** (:issue:`2398`)

  A hidden need that was the first child of its container -- a ``.. only::``, a ``.. note::``, a parent need's
  content, a ``py:function`` body -- had empty ``sections``, no ``signature`` and no parent need, and a hidden need
  following another need, hidden or not, took that need as its ``parent_need`` (so the other need listed it in
  ``parent_needs_back``): the needs a :ref:`needimport` with ``:hide:`` imports were each the child of the one before.
  Both now get the ``sections``, ``signature`` and ``parent_needs`` a visible need in the same place gets, which
  filters, tables, :ref:`needflow` diagrams and needs.json show. A visible need keeps its own location; its
  ``parent_needs_back`` now lists every hidden need inside it -- it lacked a hidden first child, and any hidden need
  that followed another need inside it -- and no longer lists the hidden needs that merely followed it. A hidden need
  after a title or a paragraph keeps its values. :ref:`list2need` places the children of a hidden item outside it, as
  before, so such a child is located there: its parent is the hidden item's own parent need, or none at the top level,
  which can differ from the same list written without ``:hide:``. An existing build directory is read again in full
  once.

Documentation
.............

- 📚 Reading the configuration through ``NeedsSphinxConfig`` is documented, and stable: an extension reads
  ``NeedsSphinxConfig(app.config).<name>`` for the configuration value ``needs_<name>`` as resolved, ``ubproject.toml``
  included, and for ``types``, ``layouts``, ``functions`` and ``warnings`` what extensions and services add, as the
  9.1.0 notes recommended for ``types`` and ``layouts``. Reading only; ``variant_data_proxy`` is documented beside
  them, and the class's other members are internal. See :ref:`api_reading_configuration`.

- 📚 :ref:`needs_derive` shows how to start a list roll-up one rung up (:ref:`needs_derive_rollup_rung_up`):
  a ``copy`` of ``id`` over ``satisfies`` with ``select = "list"`` on the specification, then a ``collect`` on each
  rung below, and why a plain ``copy`` of the requirement's own ``id`` cannot start it; and the same chain read upwards,
  which gives each need the tests that reach it (:issue:`2379`)

Internal changes
................

- 🔧 Each need is located by one walk of the doctree: its ``sections``, ``signature`` and ``parent_needs`` are
  written from the semantic location recorded on its placement in ``need.source``, which a second, older walk
  duplicated until now. Every value a doctree of Sphinx's or docutils' own gives is as before. Where an extension
  builds the doctree by hand, the one walk reads the need's real place: a ``desc_signature`` outside any ``desc``,
  or one the need is placed in, gives no ``signature``, a ``desc_name`` holding an empty text node is no name, and
  a need whose target an extension dropped keeps its ``sections`` and takes its nearest enclosing need as its
  parent, rather than none or the need before it. The undocumented helpers ``get_sections_and_signature_and_needs``
  and ``previous_sibling`` of ``sphinx_needs.directives.need`` are removed without a deprecation. An existing build
  directory is read again in full once.

- 🔧 The ``var`` proxy over the variant data and the need types ``c.is_a`` reads are kept by sphinx-needs rather
  than on Sphinx's configuration, which holds the declared options alone (:issue:`1840`, :issue:`2402`):
  ``app.config.needs_variant_data_proxy``, undocumented since 8.2.0, is removed without a deprecation, and is read
  as ``NeedsSphinxConfig(app.config).variant_data_proxy``

- 🔧 The benchmark workflow measures sphinx-needs rather than the runner: a build time is the fastest of several
  fresh builds with no PlantUML diagram rendered (about three quarters of the old documentation figure was Java),
  the peak memory of the documentation build is tracked, and a regression is judged against the median of recent
  results on the same CPU model instead of the single result before it, which failed about one push in ten in
  2026-10 on runners of different speeds

- 🧪 A test fails when the shape of the data sphinx-needs stores in the environment changes without a bump of
  ``ENV_DATA_VERSION``, and when the version is bumped without re-pinning that shape (:issue:`2420`). It builds a
  project with every producer of needs, collects every class of sphinx-needs the pickled environment and doctrees
  hold, with the ``TypedDict`` classes their annotations name, and compares their fields with the pinned ones

.. _`release:9.1.0`:

9.1.0
-----

:Released: 22.10.2026
:Full Changelog: `sphinx-needs-v9.0.0...sphinx-needs-v9.1.0 <https://github.com/useblocks/sphinx-needs/compare/sphinx-needs-v9.0.0...sphinx-needs-v9.1.0>`__

Fields and link types declared per need type are the heart of this release. A :ref:`needs_types` entry may
``inherits`` another and declare ``fields`` and ``links`` of its own, each with its description, schema, default,
predicates and ``derive`` rule; a field or link type may be declared on the need types that have it alone, under one
rule, "one name, one shape"; ``needs_types`` may be a table keyed by directive; a link type's ``target_types`` says
which need types its links may point to; a derived ``union`` of link types replaces ``copy = true``, and the
:ref:`join <needs_derive_join>` role and :ref:`links_from_match` link needs whose field values match. A dynamic
function of your own can declare what it reads and is then computed in order, like a built-in one, and every read
of a value not yet computed is reported where it was silent. A filter
string in the portable filter language is evaluated without Python's ``eval``, five to six times faster, with a
conformance corpus that defines the language and a :ref:`needs_debug_filters` record naming the tier that answered
each filter; every tier reads a filter for its truth, and a filter that is a constant is refused instead of selecting
every need or none. A needs.json is read through the new ``ub-needs-exchange`` library and may carry a ``format_version``,
and a file written without its defaults restores them from its own schema. The package ships ``py.typed``. Two
changes are breaking, each with its migration under *Breaking changes* below: the built-in GitHub services are
registered only when :ref:`needs_services` names them, and ``app.config.needs_types`` and ``needs_layouts`` no
longer hold the types and layouts that extensions add. The documentation gains a page mapping Sphinx-Needs,
Sphinx-CodeLinks and Sphinx-Test-Reports across the V-model's five steps.

Improvements
............

- ✨ A function of your own can declare what it reads, and is then computed in order, like a built-in function
  (:issue:`2354`, :pr:`2366`)

  ``@sphinx_needs.api.reads(own="test_option", every="target_option")`` names the parameters whose argument is a
  field the function reads on its own need or on every need, and ``add_dynamic_function(app, func,
  reads=reads(...))`` declares a function you do not own. Such a call is computed after what it declares and
  before what reads it, where a function of your own is computed after every built-in function of its step: a
  ``links_from_filter``, a ``links`` or ``union`` derive rule, or any other built-in function reading the links it
  computes holds them. A read of its own field is a ``needs.derive_cycle`` and a read of a later step is not run
  (``needs.derive_scope``). A name that is not a parameter of the function is one ``needs.config`` warning when it
  is registered, and a call whose declared argument is not a field name written out (a ``need.<field>``, a
  number) is computed last, with one ``needs.config`` warning per function. A field the function reads by a name
  written in its code cannot be declared yet. A ``functools.wraps`` wrapper carries the declaration;
  sphinx-test-reports' ``tr_link`` declares its reads. A function that declares nothing is computed as before.
  See :ref:`dynamic_functions_reads`.

- 👌 A read of a value the pass has not computed yet is reported as it happens, where several were silent
  (:issue:`2354`, :pr:`2366`)

  A built-in function or derive rule whose filter or ``where`` reads a value your own function (one that declares
  nothing) or a call whose filter cannot be read computes -- the filter of ``links_from_filter``,
  ``links_from_content``, ``links_from_match``, ``copy``, ``calc_sum`` and ``check_linked_values``, the ``where``
  of a ``links`` or ``content_links`` rule -- read it empty and said nothing, as did your own function reading a
  value computed after it (by another of your functions, a call whose filter cannot be read, a union computed after
  them, or a later step). Each is now one ``needs.derive_scope`` per reader and cause, naming the needs read: your
  own function once for all its calls computing a field, a built-in call or rule once for every need it computes
  the field on. A function that declares its reads is reported for every read of a value computed in its own step
  that it does not declare. No value changes: the reader still computes what it read. Only the reads that touched
  such a value are reported, so a filter whose ``and`` stops before it is not; a whole-need read such as
  ``dict(need)`` reads every field. A built-in function's filter is watched only in a step with a call computed
  after the built-in functions, and your own functions' calls as they run, so a project without functions of its
  own and without a filter that cannot be read runs as before; a project that declares nothing computes the values it
  did.
  See :ref:`needs_derive_scope`.

  Upgrading: a project whose built-in functions or rules read what its own functions compute, or what a call whose
  filter cannot be read computes, may see new ``needs.derive_scope`` warnings where its values were silently wrong,
  and a build with ``-W`` fails on them. Declare such a function's reads (:ref:`dynamic_functions_reads`) to have it
  computed in order and its readers hold its values; for ``tr_link``, upgrade sphinx-test-reports to its release
  that declares them. A reader then holds every value it selects, which can make a build slower and, for a ``links``
  rule selecting many needs, report ``needs.derive_dense``. ``suppress_warnings = ["needs.derive_scope"]`` silences
  the new warnings meanwhile, with every other scope finding.

- ⚡️ A filter string in the portable filter language is evaluated without Python's ``eval``, five to six times
  faster, for the whole language; a conformance corpus defines it and pins its answers (:issue:`2346`, :pr:`2350`)

  A :ref:`filter string <filter_string>` that the index path does not answer is compiled once and evaluated
  need by need without ``eval`` when it is written in the :ref:`portable filter language
  <filter_string_performance>`, which now holds
  ``x is None`` / ``x is not None``; ``len(x)``, ``x.lower()`` and ``x.upper()`` as operands, on either side of a
  comparison, of ``in``, of ``search()`` and alone; ``x.startswith('...')`` / ``x.endswith('...')``, after any of
  those (``id.lower().startswith('req')``); a field against a field in every comparison (``variant ==
  current_variant``); ``c.this_doc()``; a negative number; ``True`` / ``False``; and a ``var.`` chain alone. What
  ``eval`` costs is its context, a copy of every field of the need per evaluation, so the forms that used to reach
  it are five to six times faster now (over 14 000 needs, ``len(tags) > 0``: 29 ms to 5 ms), and a form the fast
  path already took costs what it cost. Its
  answers are ``eval``'s, an error included, but for the three smaller cases :ref:`filter_string_performance`
  lists. A string newly in the language whose value is not a boolean -- ``len(tags)`` alone, ``title.lower()``,
  ``True and owner``, a ``var.`` chain alone holding a string -- selects the needs it is true for, where it was
  refused with ``Filter did not evaluate to a boolean`` and selected nothing; ``eval`` now reads every filter for
  its truth too (below). A string the language does not hold -- a field ``in`` a field, a list beside ``==``, a subscript, a
  comprehension, arithmetic, another call -- is evaluated by ``eval`` as before. Of the strings this repository's documentation and tests wrote, eleven of
  the sixteen that reached ``eval`` no longer do. ``tests/fixtures/filter_conformance.toml`` defines the
  language and pins every rule's answers, so the three tiers are held to the same results; see
  :ref:`filter_string_performance`.

- 👌 :ref:`needs_debug_filters` says which tier answered each filter: every record of ``debug_filters.jsonl``
  holds ``tier``, ``"index"``, ``"fast"``, ``"eval"`` or ``"refused"`` (a constant, below), and for ``"eval"``
  ``fallback_reason``, the construct that
  kept the string out of the portable filter language (``subscript``, ``call:any``,
  ``compare:name-in-name``, ...), or ``filter-code`` / ``filter-func`` for a directive's filter code
  (:issue:`2346`, :pr:`2350`)

- 👌 A filter string selects the needs its value is true for on every tier, and a filter that is a constant is
  reported instead of selecting every need or none (:issue:`1773`, :issue:`2355`, :pr:`2364`)

  A :ref:`filter string <filter_string>` selects the needs its value is true for, whatever the value's type and
  whichever tier answers it: ``eval`` refused a value that is not a boolean (``Filter did not evaluate to a
  boolean``) where the index path and the portable filter language read its truth, so ``tags`` and
  ``[t for t in tags]`` answered differently. A filter that is a constant alone -- a literal such as ``'x'``,
  ``-5``, ``10.5`` or ``None``, a display such as ``[1]`` or ``{}``, the trailing-comma typo
  ``status == 'open',``, a generator expression, which is true whatever it would yield, an f-string with no
  placeholder, parenthesised or not, after any leading spaces and tabs -- says nothing about a need. The views, :ref:`need_count`, the content lines of :ref:`needpie` and :ref:`needbar`,
  :ref:`needextend`, :ref:`needs_warnings`, :ref:`needs_builder_filter`, the ``filter()`` of :ref:`needuml` and
  ``copy(filter=...)`` refuse it before any tier runs, with one ``needs.filter`` warning, and select nothing, so
  ``:filter: 'x'`` no longer selects every need without a word; :ref:`needimport`, a predicate of
  :ref:`needs_fields`, ``links_from_filter`` and ``links_from_match`` refuse it with the warning they give a
  filter that fails, where the two functions linked nothing silently. Anywhere else a constant fails as a filter
  that cannot be evaluated fails there. ``True`` and ``False`` alone still select every need and none. A
  content line or cell that is a number such as ``10.5`` or ``-5`` still counts zero with a ``needs.filter``
  warning; one that is a string such as ``'x'`` counted every need and now counts zero with that warning.
  :ref:`needs_debug_filters` records a constant's tier as ``"refused"``.

- ✨ A derived union of link types: a link type deriving ``union`` holds the links of the link types it names
  (:issue:`2279`, :pr:`2343`, :pr:`2353`)

  ``derive = { kind = "union", fields = ["links", "blocks", "tests"] }`` on a :ref:`needs_links` entry (or
  ``[needs.links.<l>]``, a need type's ``links`` entry, ``derive_by_type``) gives each need the links of
  ``links``, ``blocks`` and ``tests``, in that order, each link once by its target, part and condition -- parts and
  conditions carried as written -- with back links of its own (``<l>_back``). Its members are link types the need
  has, derived ones and other unions included (computed first); a field, a ``<l>_back``, ``parent_needs``, a name
  declared nowhere, no member, one named twice, and a union naming itself or two naming each other are each one
  ``needs.derive_invalid``, the union holding no links. It is computed after every :ref:`needextend`, so a link a
  needextend adds to a member is in it, closed to authors, left out of fingerprints and not computed on imported
  or external needs, as every derived link type. Dead links and link conditions are its members' where its rule
  computed it: a union reports neither, a dead link of a member that allows dead links makes no dead link forbidden
  (and is drawn as allowed), and an ``allow_dead_links`` on a link type all of whose rules are unions is refused
  (beside a union that cannot be read, for a member or on a cycle, which is no union, it is kept; beside one cycling
  on some need types only, still a union on the others, it is refused, as the cycle's finding says); on
  an imported need, which keeps its file's union, it is checked as any link type. ``needs.derive_dense`` does not
  count its list. A member filled by one of the project's own functions (``needs_functions``), or by a call whose
  filter cannot be read (a ``links_from_filter`` whose filter names ``needs``), is computed before the union: those run
  after the built-in functions, in need-id order, and the union right after the last such member (a union of that
  union after that). Those computed after the union read it complete, those before it empty -- such a call whose
  filter names the union is one ``needs.derive_scope``, as is a ``copy`` reading it, when it runs, and the project's
  own functions, a read through ``needs`` and one of ``current_need`` by a key that is not written out, as they run
  (above) -- and a built-in function or rule of that step reading such a union cannot wait for it, and is one
  ``needs.derive_scope`` (a ``links`` rule on every need computing it). It is what
  ``copy = true`` gave, declared (see *Deprecations*); see :ref:`needs_derive_union` for how to read it in place of
  ``links``. The derive conformance corpus pins it (``union-*``), as does the field-declaration corpus for a union
  declared on need types.

- ✨ A link type's ``target_types`` lists the need types its links may point to (:issue:`2300`, :pr:`2319`, :pr:`2342`)

  ``target_types = ["req"]`` on a :ref:`needs_links` entry (or a ``needs_extra_links`` one, or
  ``[needs.links.<l>]``) accepts a link to a ``req``, or to a need of any type inheriting from ``req``,
  and reports every other link, once per distinct link, at the need it is set in, as
  ``needs.link_target_type``; the link is kept. A need type's ``links`` entry may narrow it for its needs
  and the types inheriting from it (within the types it inherits, the subtypes of a listed type included;
  anything else is a ``needs.type_widening``), and each root of a link type declared on need types alone
  gives its own. It is checked once every link is final, whether or not the schema validation runs, and
  unlike a filter or a schema rule's ``const`` it follows ``inherits``. Dead links are left to the dead-link
  warning, a part link is checked by its need's type, the links of a need from
  :ref:`needs_external_needs` are reported as ``needs.external_link_target_type``. While a link type
  copies into ``links`` (``copy``), ``links`` is part written, part copied, so a ``target_types`` on
  ``links`` is refused, one ``needs.config`` warning per declaration, and ignored until ``copy`` is
  replaced.
  The link type's ``schema`` count (``minItems``, ``maxItems``) is checked apart, by the schema
  validation: it counts every link, a refused or dead one included. A derived link type takes none in
  this release. The names that are no need type are one ``needs.config`` warning per declaration, and
  ignored; a ``target_types`` naming none keeps the target types of the declaration before it. The
  field-declaration conformance corpus pins it
  (``link-target-types-*``), with two new shared codes, ``link_target_type`` and
  ``external_link_target_type``.

- 👌 A :ref:`needservice` naming a service that is not registered is one
  ``needs.load_service_need`` warning, checked before the directive's options: for a
  built-in GitHub service that is not configured it says so and gives the configuration to
  add (see *Breaking changes*), and with no service registered at all it says
  ``could not be found: no service is registered`` where it listed none (:pr:`2321`)

- ✨ :func:`~sphinx_needs.api.configuration.add_need_layout` adds a need layout from an
  extension, beside :ref:`needs_layouts`, as ``add_need_type`` adds a need type (:issue:`2265`, :pr:`2307`)

- 🏷️ sphinx-needs ships a ``py.typed`` marker (:pep:`561`) and the ``Typing :: Typed``
  classifier, so a type checker (mypy, pyright, ty) reads its annotations instead of
  treating the package as untyped. A project that type-checks code calling sphinx-needs'
  API may see new diagnostics where those calls disagree with the annotations (:pr:`2241`).

- ✨ The :ref:`join <needs_derive_join>` role of a derive rule, reserved in 9.0.0, and its inline
  spelling, the dynamic function :ref:`links_from_match` (:issue:`2224`, :pr:`2228`)

  ``join = { field = "case_name", equals = "test_case" }`` on a ``links`` or ``copy`` rule makes its
  candidates the needs whose ``case_name`` equals one of the need's own ``test_case`` values: both are
  text fields, a string split on ``,`` and stripped, or an array of strings, compared value by value. Each
  need that matches is a candidate once, in need-id order; the need itself only with
  ``include_self = true``; needs only, never their parts. ``links`` links them (``where`` narrows them,
  and ``links`` requires ``where`` or ``join``), and ``copy`` reads them as over a link type, ``select``
  included. The needs are indexed by the field once for the link fields and once for the other fields
  (and once more for the rules computed last), shared by every rule and call on it.
  ``[[links_from_match("case_name", "test_case")]]`` links the same needs from one need; the nearest
  spelling of sphinx-test-reports' ``tr_link(test_option, target_option)`` is
  ``links_from_match(target_option, test_option, include_self=True)`` -- the arguments swapped, and it
  differs where ``tr_link`` links once per matching value, follows the project's order, compares the
  candidate whole and fails when the need's own value is an array or number. A rule
  that cannot be read is reported as ``needs.derive_invalid``, as every rule is; three refusals of an
  existing rule changed their words with it (``links`` "requires the role 'where' or 'join'", and
  ``copy``'s ``from`` / ``over`` / ``join`` and ``select`` texts).

- 👌 A link type that computes more links than :ref:`needs_derive_max_links_per_need` (default ``100``)
  per need of the project is reported once, as the warning ``needs.derive_dense`` (:issue:`2202`, :pr:`2258`)

  The links a ``links`` or ``content_links`` rule computes are counted, or, on a link type without
  one, those its ``links_from_filter``, ``links_from_content`` and ``links_from_match`` calls compute;
  written links, those a needextend adds and back links are not, and the needs of the project are every
  need but need parts. It counts rather than times, so every build of a project warns alike, and the
  warning names the links, the needs computing them, the longest list, and what to do instead
  (:ref:`needs_derive_cost`). It is on by default: a build with ``-W`` and such a rule fails until the
  warning is silenced with ``suppress_warnings = ["needs.derive_dense"]``, or the threshold is raised
  or set to ``0`` (or less), which never warns.

- ♻️ ``FieldsSchema.for_type`` and ``FieldsSchema.add_type_overlay``, the first slice of per-type
  fields (`discussion #1646 <https://github.com/useblocks/sphinx-needs/discussions/1646>`__): a need
  type may declare a field anew, and need creation, needextend's per-need ``allow_extend``, dynamic
  and derived values and the field validation read a need's fields as its type declares them;
  nothing changes for a project -- the configuration surface follows (:pr:`2266`)

- ♻️ The fields schema has two tiers: the union answers a field's shape and ``for_type`` its full
  declaration, the schema freezes once it is first read (the first need, or the first validation),
  and a per-type declaration is a narrowing (``needs_schema.narrowing_problems``); the second slice
  of per-type fields
  (`discussion #1646 <https://github.com/useblocks/sphinx-needs/discussions/1646>`__) -- nothing
  changes for a project; the configuration surface follows; an extension that changes the schema
  after the schema is first read now gets a ``TypeError``, and ``FieldsSchema``'s getters are typed
  as shapes (read a full declaration through ``for_type``) (:pr:`2275`)

- ✨ :ref:`needs_types` can be a dictionary from directive name to the other items of a type,
  beside the list, in :file:`conf.py` and as ``[needs.types.<directive>]`` tables in a
  :ref:`needs_from_toml` file; both shapes keep the order the types are given in. The value is
  validated when the configuration is read, and what cannot be used is a ``needs.config`` warning
  instead of a traceback or silence: an entry that is not a dictionary, names no directive, or
  lacks a string ``title`` or ``prefix`` is ignored (a missing ``title`` used to end the build with
  a ``KeyError``), but for one naming a default type with neither ``title`` nor ``prefix``, which is
  that type, narrowed: it takes the ``title``, ``prefix``, ``color`` and ``style`` it leaves out, and a
  ``needs_types`` none of whose entries gives a ``title`` or a ``prefix`` keeps the default types, each
  narrowed by its entry (an entry naming no default type declares nothing); a ``color`` or
  ``style`` that is not a string, and an unknown key, are ignored and the type kept -- the unknown
  key an old project most likely still carries is ``content``, which sphinx-needs 1.0 read and
  :pr:`610` stopped reading; a value of neither shape stops the
  build with an error. A directive declared twice in the list is now its last entry on every
  path -- a need of :ref:`list2need` took the first entry's prefix -- and is listed once in the
  legends and in :ref:`needreport`, and, when it was the first type, a :ref:`needservice` datum
  without a type takes the type that now comes first; the duplicate is reported, where Sphinx
  used to warn that the directive was already registered (:issue:`2262`, :pr:`2276`, :pr:`2353`)

- ✨ A need type declares its fields: an entry of :ref:`needs_types` may carry ``fields`` and ``links``,
  each a dictionary from a field or link type to the type's declaration of it (``description``,
  ``schema``, ``nullable``, ``default``, ``predicates``; a link type is not nullable), and ``inherits``,
  one parent whose declarations the type starts from (:ref:`needs_types_fields`); a default type
  declares its own in an entry naming it with neither ``title`` nor ``prefix``, which keeps the other
  default types (``[needs.types.req.fields.x]`` alone). A declaration narrows
  the one before it -- the field's own, then each ancestor's -- and what cannot be used is reported and
  ignored as a whole, the build going on: ``needs.type_inherits`` for an ``inherits`` naming no need type
  or on a cycle (every type on it), ``needs.type_conflict`` for a declaration naming no field of its
  table or setting what the field does not take (a default of a derived field among them), and
  ``needs.type_widening``, one warning per reason, for a declaration that widens. A :ref:`needextend`
  deleting a field now empties it as the need's type declares it (``None`` where nullable on that type,
  else the empty value of its type). The per-type declarations of :issue:`2269`, after the schema's
  two tiers (:pr:`2275`) and the ``needs_types`` table (:pr:`2276`)
  (`discussion #1646 <https://github.com/useblocks/sphinx-needs/discussions/1646>`__; :pr:`2278`, :pr:`2353`)

- ✨ A field may be declared on the need types that have it alone: a ``fields`` entry of
  :ref:`needs_types` naming no field :ref:`needs_fields`, an extension or a service declares, and no
  core field or link type, declares a field of the types that declare it -- in their own entries or an
  ancestor's, an empty entry included -- absent on every other type (:ref:`needs_types_fields`). Every
  type that declares it agrees on its type and items' type, which the first need type without an
  ancestor declaring it that gives a ``schema`` ``type`` sets; such a declaration of another type is a
  ``needs.type_conflict`` warning, and does not declare the field (a child of a declaring type still
  declares it, through its parent). On a need of another type the field holds ``None``, a value set for it
  in a need is ignored as a ``needs.undeclared_for_type`` warning naming the need, and a need imported
  or external drops it with the same warning (silently when it holds ``None`` anyway, as a needs.json
  writes it on every need); the needs.json describes it as ``Declared by need types ...``, naming the
  declarations without a declaring ancestor that are not refused. A ``derive`` in a need type's ``fields`` or ``links`` entry
  is the field's (or link type's) ``derive_by_type`` entry for the type and the types inheriting from
  it, read and checked with the others (a rule that cannot be read is reported for each type that reads
  it); beside a ``derive_by_type`` entry for the same type it is a ``needs.config`` warning, and the
  ``derive_by_type`` entry used for that type (the types inheriting from it still read the entry's rule). A field declared on need types alone is derived on every type
  that declares it, or on none, and a ``links`` entry naming no link type declares a link type of the
  types that declare it, its labels, styles, ``copy`` and dead links set by its first root (``[]`` on
  the needs of every other type; :issue:`2285`). A :ref:`needextend` refused on the needs of a type is one
  ``needs.needextend`` warning for each need type, naming its needs, instead of one for each need. The fields schema is
  frozen once built, before any document is read: an extension that changes it from an
  ``env-before-read-docs`` handler now gets a ``TypeError``. A per-type ``minItems`` on a link type or
  ``tags`` needs no ``default``: the empty value of a field's type kept from its global declaration
  (``[]``, ``""``, ``0``, ``0.0``, ``false``) is no default for a per-type narrowing (:issue:`2277`).
  The per-type fields of
  :issue:`2269`
  (`discussion #1646 <https://github.com/useblocks/sphinx-needs/discussions/1646>`__; :pr:`2281`, :pr:`2284`, :pr:`2292`)

- 👌 A derived field cannot be set on a need: ``need[name] = value`` for a field with a
  :ref:`derive <needs_derive>` rule raises ``KeyError``, where it used to set a value the rule
  then overwrote (``needs-before-post-processing``) or kept (``needs-before-sealing``, a
  :ref:`filter function <filter_func>`, a :ref:`dynamic function <dynamic_functions>` writing
  another need's field). An extension, a
  filter function or a dynamic function writing a derived field now meets the refusal: from an
  event or a filter function the build fails, with the field named (a filter function at
  ``doctree-resolved``, whatever :ref:`needs_allow_unsafe_filters` says); from a dynamic
  function the call is reported, for example ``Error while resolving dynamic values for field
  'plain', of need 'R_001': Error while executing function 'meddle': "Cannot set derived field
  'copied' in NeedItem: its value is computed by its derive rule." [needs.dynamic_function]``,
  and the field the call was computing does not get its value (:pr:`2289`)

Breaking changes
................

- ‼️ The built-in GitHub services ``github-issues``, ``github-prs`` and ``github-commits`` are
  registered only when :ref:`needs_services` names them

  They were registered in every build, so every project carried their twelve fields
  (``url``, ``user``, ``avatar``, ``service``, ``created_at``, ``updated_at``, ``closed_at``,
  ``query``, ``specific``, ``max_amount``, ``max_content_lines``, ``id_prefix``), null on
  every need of its :ref:`needs.json <needs_builder_format>`, their three need types
  ``issue``, ``pr`` and ``commit`` in every legend and :ref:`needreport`, and the ``github``
  layout, whether or not it used GitHub. Now a built-in is registered only when
  :ref:`needs_services` names it with a mapping of options -- ``{}`` will do -- in
  :file:`conf.py` or as a ``[needs.services.<name>]`` table of the :ref:`needs_from_toml`
  file. A configured service brings the twelve fields, the ``github`` layout and its own need
  type alone (``github-issues`` brings ``issue``); a project that names none has none of
  them. What to do:

  - A :ref:`needservice` naming a built-in service now needs its entry; without it the
    directive creates nothing and warns, for example ``Service 'github-issues' is a
    built-in service that is not configured, so it is not registered: name it in
    needs_services to use it, ... [needs.load_service_need]``:

    .. code-block:: python

       needs_services = {"github-issues": {}}

    .. code-block:: toml

       [needs.services.github-issues]

  - A hand-written ``.. issue::``, ``.. pr::`` or ``.. commit::`` (or a type that
    ``inherits`` one, or ``:layout: github``) needs the service configured, or the type
    declared in :ref:`needs_types` (and a ``github`` entry in :ref:`needs_layouts`).
  - ``:url:``, ``:user:`` and the other ten set on needs of your own types are now
    ``Unknown option`` warnings and dropped, and a filter, :ref:`needs_warnings` check or
    needtable ``:columns:`` naming one finds no such field: declare them in
    :ref:`needs_fields` (or configure a service).
  - The needs.json of a project that configures no service no longer carries the twelve
    keys, nor their ``needs_schema`` entries, nor the three types; a consumer indexing them
    reads them with a default. A needs.json written by an earlier version still imports
    (:ref:`needimport`, :ref:`needs_external_needs`) without a warning for its empty
    service keys: a project with no service drops the twelve keys silently where they are
    null or ``""``, and reports one holding a value as an unknown key, as before. Needs that
    a GitHub service made (of the ``issue``, ``pr`` or ``commit`` type, with the ``github``
    layout) need that service configured, or their type declared (and, for
    :ref:`needimport`, a ``github`` layout); without it each is refused
    (``needs.import_need`` / ``needs.load_external_need``), and a :ref:`needimport`'ed need
    of a declared type with the layout ``github`` stops the build, as any unknown layout
    does (:ref:`needs_external_needs` drops the layout). Since 9.4.0 an unknown layout is
    a ``needs.layout_unknown`` warning instead, and the default layout is used in its
    place (:issue:`2324`).
  - A built-in named in :ref:`needs_services` only by an extension's ``config-inited``
    handler above priority 12 (or at 12, connected after sphinx-needs) is no longer
    registered: the built-in services are decided by sphinx-needs' own handler at priority
    12. Name it in :file:`conf.py`, the :ref:`needs_from_toml` file, or a handler at
    priority 11 or below; a :ref:`needservice` naming it says so.
  - An incremental build after a built-in service is configured or removed re-reads every
    document, as one after a change to :ref:`needs_types` does, also where the project
    declares the service's type itself; the first incremental build after upgrading
    re-reads every document once.
  - A service of your own built on ``GithubService``, such as the
    :ref:`GitHub Enterprise example <service_github_custom>`, gets no need type and no
    layout from its class: configure the built-in service it imitates too (as that example
    does), or declare the type in :ref:`needs_types`. Its ``Service need could not be
    created: Unknown need type 'issue'.`` warning now says so, naming the built-in to
    configure.

  An extension reading :func:`~sphinx_needs.api.configuration.get_need_types` finds
  ``issue``, ``pr`` and ``commit`` only for the configured services, listed from
  sphinx-needs' own ``config-inited`` handler at priority 12 on, so from a handler above 12
  (:pr:`2321`).

- ‼️ ``app.config.needs_types`` and ``app.config.needs_layouts`` no longer hold the need
  types and layouts added by extensions or by the configured GitHub services, and the types and
  layouts sphinx-needs reads cannot be changed through ``NeedsSphinxConfig`` (:issue:`2265`, :pr:`2307`)

  The two values hold what the project configures -- ``needs_layouts`` also sphinx-needs'
  own layouts and the compiled :ref:`needs_card_layouts`, as before -- so Sphinx compares
  the same values on both sides of an incremental build. A type added with
  :func:`~sphinx_needs.api.configuration.add_need_type`, the configured GitHub services'
  ``issue``, ``pr`` and ``commit``, and their ``github`` layout are kept in sphinx-needs'
  own registry instead.

  An extension that looks a need's type up in ``app.config.needs_types`` (or a layout
  in ``app.config.needs_layouts``) no longer finds the added and the GitHub services'
  ones there, and nothing warns about it. Read them through ``NeedsSphinxConfig``, which
  returns every type and layout on this version and on every one from 2.0 (where the
  GitHub services' types are in it once sphinx-needs' own ``env-before-read-docs``
  handler has run):

  .. code-block:: python

     from sphinx_needs.config import NeedsSphinxConfig

     need_types = {t["directive"]: t for t in NeedsSphinxConfig(app.config).types}
     layouts = NeedsSphinxConfig(app.config).layouts

  :func:`~sphinx_needs.api.configuration.get_need_types` gives the directive names
  alone. The two ``NeedsSphinxConfig`` reads are read-only: a change through them, or
  assigning either attribute, raises ``NeedsApiConfigException``, where it used to
  change the configuration value. Add a type with ``add_need_type``, and a layout with
  the new :func:`~sphinx_needs.api.configuration.add_need_layout`, from an extension's
  ``config-inited`` handler.

  ``add_need_type`` cannot carry an ``inherits``, ``fields`` or ``links``: an extension
  whose type needs one appends the whole entry to ``app.config.needs_types`` from a
  ``config-inited`` handler at a priority above 12 and below 500 -- after sphinx-needs
  has resolved the configured types to their list, and before it registers their
  directives. Such an entry is part of the configuration, as a project's own is.

  The configured GitHub services' types are read from sphinx-needs' own ``config-inited``
  handler at priority 12 on, so a handler at a priority above 12 now sees each configured one of
  ``issue``, ``pr`` and ``commit`` too, after the types added by then; they used to appear
  only from ``env-before-read-docs``.

Deprecations
............

- ⚠️ ``copy = true`` on a link type is deprecated, and is removed in 10.0: a link type deriving the
  :ref:`union <needs_derive_union>` of ``links`` and the copying link types replaces it
  (:issue:`2279`, :pr:`2343`, :pr:`2353`)

  The links are still copied into ``links``. Each declaration writing ``copy = true`` -- a :ref:`needs_links` or
  :ref:`needs_extra_links` entry, a ``[needs.links.<l>]`` table, a need type's entry of a link type need types alone
  declare -- is one ``needs.deprecated`` warning naming it and the replacement; none for ``copy = false``, and none
  where the key is already refused (beside a derive rule, in a need type's entry of a link type declared outright).
  A union differs from the copies in three ways: a link a needextend adds to a member is in it, a need from
  :ref:`needimport` or :ref:`needs_external_needs` keeps the union its needs.json carries rather than copying, and a
  dead link is reported once, at the member. One case keeps ``copy`` until 10.0, with the warning
  (``suppress_warnings = ["needs.deprecated"]`` silences it, and every other deprecation): a project relying on
  :ref:`check_linked_values <check_linked_values>`, :ref:`calc_sum <calc_sum>` with ``links_only`` or the
  ``need_outgoing`` and ``need_incoming`` roles written in a need, which read only ``links``. Where ``links`` is
  derived the copy copies nothing, and the warning says to remove it. The documentation's own configuration no
  longer sets ``copy``.

- ♻️ :ref:`needimport` and :ref:`needs_external_needs` read a needs.json through the new
  ``ub-needs-exchange`` library, a new dependency of sphinx-needs
  (``ub-needs-exchange>=1.1.0,<2``); nothing they read or report changes, but for one
  addition: a top-level ``format_version`` is now read

  ``ub-needs-exchange`` is the record of the needs.json format: its reader, which 9.0.0
  shipped as ``sphinx_needs.exchange``, moved there with that one addition, beside a
  contract document and a conformance corpus that ubCode is to vendor, so that every tool
  reads the file the same way. ``sphinx_needs.exchange`` is kept through 9.x as a deprecated alias of
  ``ub_needs_exchange``: importing it gives a ``DeprecationWarning``, and it is removed in
  10.0. The addition: a needs.json may carry a top-level ``format_version`` -- nothing
  writes one yet. Absent or ``1``, the file is read as before; one that names a later
  format -- an integer above 1, or a pre-release such as ``"2a1"`` -- refuses that source,
  in one warning saying which format the file is of, and so does any other value.

Bug fixes
.........

- 🐛 A filter in the portable filter language that fails on a need is reported once and the need left out, as in
  ``eval``, whatever the error: an error of the kind a failed filter raises, from a value's own method, ended the
  build there (:issue:`2360`, :pr:`2364`)

- 🐛 The filter fast path answers as ``eval`` does where it did not: a list or a tuple of literals after ``in``
  compares a list field item by item (``tags not in ['a']`` raised there and was true in ``eval``), and a name no
  field defines that is a Python builtin is the builtin (``filter != 'x'`` was refused there as undefined, and is
  true in ``eval``) (:issue:`2346`, :pr:`2350`)

- 🐛 The console message of a schema finding names the need the rule selected, under which
  ``schema_violations.json`` files it. A finding of a ``network`` or ``network_back`` rule that failed
  on a linked need named that linked need: a rule selecting the tests, with
  ``T_001 > verifies > S_001`` as its need path, reported ``Need 'S_001' has schema violations``, as
  if the spec broke it. It now reads ``Need 'T_001' has schema violations``; the ``Need path`` line
  still gives the chain, and the finding's code, severity and ``schema_violations.json`` do not
  change (:issue:`2297`, :pr:`2340`)

- 🐛 The ``needs_schema`` of a :ref:`needs.json <needs_builder_format>` writes a core field as the
  project declares it, as it writes an extra field: a :ref:`needs_fields` entry narrowing ``status``
  to a non-nullable field with the default ``"open"`` is written ``"type": "string"``,
  ``"default": "open"``, where it was written with the built-in ``["string", "null"]`` and ``null``,
  and a default given to a core field in :ref:`needs_fields` or :ref:`needs_global_options` is
  written as its ``default``. The file's content changes only for such projects, and its format does
  not change. Under :ref:`needs_json_remove_defaults` a value equal to that default is now left out,
  and a reader restores it from the file, as :ref:`needimport` does. Its other constraints, such as
  an ``enum``, are still not written, as for an extra field, see :issue:`2316` (:issue:`2263`, :pr:`2318`)

- 🐛 A field's ``default`` or ``predicates`` set both in its :ref:`needs_fields` entry and in the
  deprecated :ref:`needs_global_options` is taken from :ref:`needs_fields`, and the
  ``needs_global_options`` value is reported as ignored, in one ``needs.config`` warning per field
  naming both values. The legacy value replaced the ``needs_fields`` one silently, so every need that
  did not set the field held it. A field :ref:`needs_fields` declares without the key still takes the
  ``needs_global_options`` value, a core field narrowed in :ref:`needs_fields` follows the same rule,
  and a need type's own declaration still wins over both (:issue:`2264`, :pr:`2318`)

- 🐛 A link type's ``default`` or ``predicates`` set both in its :ref:`needs_links` (or deprecated
  :ref:`needs_extra_links`) entry and in the deprecated :ref:`needs_global_options` is taken from that
  entry, and the ``needs_global_options`` value is reported as ignored, in one ``needs.config``
  warning per link type naming both values, as for a field. The legacy value replaced the entry's
  silently, so every need that did not set the link type linked to the legacy targets. A link type
  declared without the key still takes the ``needs_global_options`` value, and a need type's own
  declaration still wins over both (:issue:`2317`, :pr:`2328`)

- 🐛 An incremental build after a change to :ref:`needs_types` re-reads every document, as one
  after a change to :ref:`needs_fields` does. The option only rebuilt the HTML, so the needs of the
  documents that were not re-read kept what the previous entries gave them: a ``derive`` rule added
  to or removed from a type entry, a field or link type it declares, its default, an ``inherits``,
  or the type's ``title`` and ``prefix``. A field whose rule was removed held ``None`` where a fresh
  build held its authored value. The complete list of need types is compared with the one the
  documents were read with, so a change to a type added with
  :func:`~sphinx_needs.api.configuration.add_need_type`, which the option does not hold, re-reads
  every document too. An unchanged list re-reads nothing more, and the first incremental build
  after upgrading re-reads every document once (:issue:`2287`)

- 🐛 A layout's ``{{field}}`` placeholder (:ref:`layouts`) no longer stops the build with
  ``TypeError: replace() argument 2 must be str`` when the need's value is unset or not a string. A
  value is written as its text, a list as its values joined with ``", "`` (as ``meta`` shows them),
  and when the field is unset or empty -- as on every need of a type that does not declare a field
  declared on need types alone -- the layout function's element is left out, as
  ``image("field:...")`` leaves out its image, rather than built from an empty value
  (``_images/.png``) (:issue:`2303`)

- 🐛 A :ref:`needtable`'s :ref:`sort <needtable_sort>` no longer stops the build when some needs
  leave the field unset, as every need of a type that does not declare a field declared on need types
  alone does: ``None`` beside a number or a string raised ``TypeError``. An unset value now comes
  first, whatever the field's type, as an empty string already did; values of different types are
  ordered booleans, numbers, then text, so they never meet in a comparison, and needs with equal
  values are ordered by id (they kept the needs' own order, which could differ between a fresh and an
  incremental build). A sort key that is not a field of the needs is a ``needs.filter`` warning, the
  rows left in the filter's order, rather than a ``KeyError``. The :ref:`sort_by <option_sort_by>`
  option of the filter directives crashed the same way beside a number (it compared an unset value,
  and ``0``, as ``""``) and now orders by the same rule, comparing text as it is.
  **A table sorted by a list field may change order**: a list is now compared as its values joined
  with ``", "`` (by ``:sort:`` without regard to case), where it was compared value by value, with
  regard to case (:issue:`2253`)

- 🐛 A :ref:`needextend` no longer stops the HTML build with ``NotImplementedError: ...
  departing unknown node type: Needextend`` in a project with no needs, or with
  :ref:`needs_include_needs` set to ``False``: its node is now removed on those paths too.
  In a project with no needs it matches nothing and says so, as it does in one with needs
  (:issue:`2296`)

- 🐛 An incremental build no longer reports
  ``The configuration has changed (… options: 'needs_layouts', 'needs_types')`` -- one
  of the two, or both -- on every build after the first (Sphinx 8.1 and later print the
  line; Sphinx 7.4 and 8.0 compare only the options that rebuild the environment, so
  they did not report it). The GitHub services' need types (``issue``, ``pr``,
  ``commit``) and their ``github`` layout were appended to :ref:`needs_types` and
  :ref:`needs_layouts` when the services were registered, after Sphinx had compared the
  configuration with the one pickled by the previous build. They, and every need type
  added with :func:`~sphinx_needs.api.configuration.add_need_type`, are now kept in
  sphinx-needs' own registry and read beside the configured ones, in the same order as
  before: the configured types, then the added ones, then the configured GitHub services' ones,
  which give way to a type or layout of their name, configured or added at any time (see
  *Breaking changes* for what this changes for an extension). A change to a layout added
  with ``add_need_layout`` is not a configuration change: as for any change to an
  extension's code, build with ``-E`` to see it; a change to a type added with
  ``add_need_type`` re-reads every document, as one to :ref:`needs_types` does. After
  upgrading, the line is
  still reported until a build re-reads a document, as the environment Sphinx loads was
  pickled with the old values: edit any page, or build once with ``-E`` (:issue:`2265`,
  :pr:`2307`)

- 🐛 Configuring your own ``issue`` or ``pr`` need type -- or adding one with
  ``add_need_type`` from another extension -- no longer stops the configured GitHub
  services from adding their other need types: a configured ``issue`` dropped ``pr`` and
  ``commit``, and a configured ``pr`` dropped ``commit``. Each of the three now gives way
  on its own (:pr:`2307`)

- 🐛 A built-in GitHub service named in :ref:`needs_services` with a value that is not a
  mapping of options -- ``-D needs_services.github-issues=1`` sets the string ``'1'`` --
  no longer ends the build with ``AttributeError: 'str' object has no attribute 'get'``:
  it is a ``needs.config`` warning, and the service is not registered (:pr:`2321`)

- 🐛 Under :ref:`needs_json_remove_defaults`, a value equal to its field's default but of
  another JSON type (``1.0`` against a default of ``1``, ``[1.0]`` against ``[1]``) is now
  written, so a reader gets it back as written. The writer compared with Python's ``==``,
  so a ``number`` field authored ``1`` (held as ``1.0``) with an integer default of ``1``
  was left out and read back as ``1``. Nothing else is written that was left out before
  (:pr:`2306`)

- 🐛 A ``fields`` entry of a need type named as a link type's back links (``links_back``,
  ``parent_needs_back``, or ``rel_back`` beside a ``rel`` link type) is refused, one
  ``needs.type_conflict`` warning, as a ``links`` entry of that name already was, and a
  ``links`` entry of that name now says so too ("which is a link type's back links"). It
  used to declare a field the computed back links replaced on every need, its authored
  value lost and its schema checked against the back links of every need, those of the
  types that do not declare it included; beside a :ref:`needs_extra_links` link type the
  build stopped instead (:issue:`2301`, :pr:`2305`)

- 🐛 One rule for a link type whose back links, ``<name>_back``, have the name of a field
  or of another link type, applied when the schema is built (:issue:`2293`, :pr:`2305`)

  Between global declarations, a name declared outright wins: the link type is refused,
  one ``needs.config`` warning naming both and where the field comes from, and does not
  exist (no directive option, no back links, no needs.json entry), while the field or link
  type of that name keeps its values in needs.json, in filters and in the validation alike.
  A link type that is itself refused claims no name: of the link types ``x``, ``x_back``
  and ``x_back_back``, ``x_back`` is refused and ``x`` kept, its back links named
  ``x_back``. A feature that names a refused link type (a :ref:`needgantt`'s
  ``:starts_with_links:``, a network rule of the schema) stops the build, as it does for a
  link type that was never declared.
  Through :ref:`needs_links`, an extension's ``add_field``, a service's field, or a second
  link type, the back links used to overwrite the field silently (or the link type
  ``x_back`` hid the back links of ``x``); through :ref:`needs_extra_links`, the build
  stopped with "Same name for automatically created link and field". ``links`` and
  ``parent_needs``, which every project has, never yield: a field or link type named
  ``links_back`` or ``parent_needs_back`` is ignored instead, one ``needs.config`` warning.

- 🐛 The ``needs.config`` finding for a :ref:`needs_global_options` value with unknown
  keys lists them sorted, so its text is the same on every run. The keys came from a
  ``set``, whose order follows the hash seed, so the message changed from run to run and
  could not be pinned by a test; it now reads as the import and external-need unknown-key
  findings do (:issue:`2288`)

- 🐛 With :ref:`needs_debug_measurement` on, a measured callable that has no ``__name__``
  or whose source cannot be read is measured rather than failing. A ``functools.partial``
  named by ``:filter-func:`` ended the build with ``AttributeError``, one registered with
  ``add_dynamic_function`` failed its call with a warning and lost the field's value, and a
  function whose file is gone raised ``OSError``. A partial is now recorded as
  ``partial(<name>)``, a callable instance by its type's name, with no file or line where
  inspect cannot give one.
  ``debug.START_TIME`` and ``EXECUTE_TIME_MEASUREMENTS`` are annotated, so ty now checks
  the measuring wrapper, and two ``# ty: ignore`` comments go (:issue:`1835`)

- 🐛 :ref:`need <role_need>`, :ref:`need_outgoing <role_need_outgoing>` and
  :ref:`need_incoming <role_need_incoming>` -- and so a need's links and backlinks rows --
  and :ref:`needtable`'s id and link columns no longer end the build on a need that has no
  document and is not external (one added through the API with ``docname=None``); they
  show its text without a link (:issue:`2244`)

- 🐛 A need with no document and no external url -- one added through the API with
  ``docname=None`` -- no longer ends the build with an ``UnboundLocalError`` when a
  :ref:`needflow` or :ref:`needuml` draws it; it is drawn without a link. A need the
  builder can make no URL for is drawn without one too, where the PlantUML source used to
  carry an empty ``[[]]`` that PlantUML refuses as a syntax error, and needuml's ``ref()``
  then gives its label as plain text

- 🐛 Listing ``sphinx_test_reports`` before ``sphinx_needs`` in ``extensions`` no longer warns that
  the directives ``testfile``, ``testsuite`` and ``testcase`` are already registered: a need type
  registers its directive once, whether ``add_need_type`` or sphinx-needs' own configuration step
  comes first. A directive of another kind under a need type's name is handled as before, with
  Sphinx's warning (:issue:`2271`, :pr:`2276`)

- 🐛 A filter ``id == None`` selects nothing wherever it is used. On a view already narrowed --
  a :ref:`needtable` or :ref:`needlist` with ``:status:``, ``:tags:`` or ``:types:``, or a filter
  such as ``type == "spec" and id == None`` -- it selected every need of the view, as its fast path
  matched ``None`` against the empty part id each need carries; an id is a string, so a constant of
  any other type now matches no need and no part, as the same filter evaluated in Python does
  (:issue:`1835`)

- 🐛 A filter ``status in [...]`` whose list holds ``None`` selects the needs without a status too,
  as ``status == None`` already did and as the same filter evaluated in Python does: its fast path
  kept only the strings of the list, so ``status in ["open", None]`` selected the open needs alone
  and ``status in [None]`` none at all (:issue:`1835`)

Documentation
.............

- 📚 The :ref:`need_count` example counting the needs whose title is longer than ten characters is written in
  the portable filter language, and counts them (:issue:`2359`, :pr:`2364`)

  It wrote a raw string, ``search(r"[\w\s]{10,}", title)``, which the portable language has not, and the role
  removed its backslashes, so the pattern it ran was ``[ws]{10,}`` and the example counted no need. It now writes
  each backslash twice for the role and twice for the string literal, and the note under it says so: in a role a
  backslash of a pattern is written four times, or avoided with a character class.

- 📚 A need type's own entry is documented as the place for most rules about its needs,
  beside schema rules for the rest (:pr:`2295`)

  The schema validation page gains :ref:`schema_per_type_or_rules`: what a type's ``fields``,
  ``links`` and ``inherits`` can declare, what still takes a schema rule, and how each is reported
  -- a constraint keyword by the schema validation, the need kept; a field required on the type
  when the need is created, the need not created. The new how-to :ref:`need_types_howto` walks
  through fields, status values, tags, links and defaults per type, moving ``needs_global_options``
  predicates into a type's entry, and filters over a field some types lack. Both examples are
  projects in the test suite, which checks the warnings the pages quote.

  :ref:`needs_links` lists its ``schema`` key, the :ref:`tutorial` points to ``needs_fields``
  schemas instead of the deprecated ``needs_statuses`` and ``needs_tags``, and the schema page's
  link counts are corrected: ``maxItems`` is a maximum, and a schema rule reports a need with no
  links only through ``required``, as a local ``minItems`` alone does not

- 📚 This documentation's own configuration declares its need types as ``[needs.types.<directive>]``
  tables, and its ``hours``, ``amount``, ``value`` and ``unit`` fields on the need types that use
  them, a live example of :ref:`needs_types_fields` that its build checks (:pr:`2302`)

- 📚 The need-type pages are split into a walkthrough and a reference, with Mermaid diagrams (:pr:`2309`)

  :ref:`need_types_howto` gains a "How it works" section before its recipes: the mental model, and two
  diagrams on its example project -- where the fields of each type's needs come from (a field narrowed by a type and inherited by
  the type inheriting from it, and fields one type declares alone), and how far a field or link type
  declared on need types alone reaches: the type declaring it and the types inheriting from it. :ref:`needs_types_fields` stays the reference, every rule kept, and
  points to the walkthrough instead of repeating its worked example. :ref:`needs_processing_order` gains
  a diagram of the whole path of a need's values, from what it sets, its defaults and copied links when
  it is created, through ``needextend``, the link fields, the back links and every other field, to the
  checks and the schema validation. The :ref:`tutorial` gains a short step on a need type that
  ``inherits`` another. The documentation's ``docs`` extra gains ``sphinxcontrib-mermaid``

- 📚 Derived fields have a page of their own, :ref:`needs_derive`, under
  :doc:`Delayed field evaluation <dynamic_functions>` (:pr:`2344`)

  The "Derived fields" section of :ref:`needs_fields` moves there, reordered for a reader, every label with its text,
  and the kinds, the roles, what a derived field holds, how a rule is computed and detecting a changed need
  gain labels of their own; the built-in calls each kind spells (:ref:`dynamic_functions_derived`) move with it.
  The docstrings of :ref:`links_from_content <links_content>`, :ref:`links_from_filter` and :ref:`links_from_match`
  name their declared forms and say that a link type they fill may be a member of a union,
  which the derive conformance corpus now pins for an inline ``links_from_content`` (``union-over-links-from-content``;
  from the review of :pr:`2343`).
  Said once now, and linked from the other places: :ref:`need-id order <needs_id_order>`,
  the nearest declared form of ``tr_link``, the default values of a field and a link type (:ref:`needs_fields_defaults`),
  and how to register a function (:ref:`dynamic_functions_registration`, whose ``add_dynamic_function`` example
  now runs as written). The derived-fields page tells the three meanings of ``copy`` apart,
  and the ``[variants]`` note says that ubCode reads the table from 0.37.0

Internal changes
................

- 🏷️ ty's ``possibly-unresolved-reference``, ``disjoint-cast`` and ``missing-type-argument``
  rules are on: the bug above is what the first found, and the rest of its findings are
  rewritten so the checker can follow them

- 🏷️ ``list2need`` parses each list item into a typed record (a ``TypedDict``), and
  ``_get_title`` takes its content as lines (``Iterable[str]``), as both callers pass it;
  fifteen ``# ty: ignore`` comments go (:issue:`1835`)

- 🏷️ The ``needs``, ``needumls`` and ``schema`` builders' do-nothing overrides of
  ``get_target_uri``, ``prepare_writing`` and ``write_doc_serialized`` take Sphinx's own
  parameter names (and ``prepare_writing`` an abstract ``Set``, as Sphinx 8.1 and later
  declare it), and the needumls files written beside another builder's output join their
  directory onto the builder's ``outdir`` as a path rather than a string; ten
  ``# ty: ignore`` comments go (:issue:`1835`)

- 🏷️ The ``needextract``, ``needtable``, ``needbar``, ``needpie``, ``needlist``,
  ``needsequence`` and ``needgantt`` nodes declare their attributes' ``TypedDict`` (as the
  ``needflow`` nodes already did), and each node handler narrows the node it is handed, so
  the checker follows a directive's options from the directive to its handler.
  ``needextract``'s ``layout`` and ``style`` are ``str | None``, as an absent option leaves
  them; ``build_need_repr`` takes any element. Fourteen ``# ty: ignore`` comments go
  (:issue:`1835`)

- 🏷️ The filter and ``needbar`` attributes declare what the directives store: an absent
  option is ``None`` (``filter`` and ``sort_by`` of every filtering directive, needbar's axis
  titles, label rotations, ``text_color``, and its ``xlabels``, ``ylabels`` and ``colors``,
  split once into lists), and a directive's content is a ``StringList`` (``filter_code``,
  needbar's ``content``). ``filter_needs_and_parts`` returns items of the kind it is given, a
  filter code's namespace is typed as the user's, ``NeedsView.filter_statuses`` and its parts
  twin take any iterable of statuses, ``None`` among them, and the ``id``, ``type``, ``status``
  and ``is_external`` fast paths of a filter pass only a constant their index can hold, with the
  same results but the ``id == None`` fix above. Nineteen ``# ty: ignore`` comments go
  (:issue:`1835`)

- 🏷️ A ``FieldSchema`` constructed with predicate defaults no longer raises ``TypeError``:
  its value check read ``isinstance(v, A) | B``. No build reached it, as predicates are
  attached after construction. That fix, and two in ``filter_common.py`` and ``views.py``,
  remove three ``# ty: ignore`` comments (:issue:`1835`)

- 🏷️ ``NeedsList`` declares the ``needs.json`` it holds as a ``TypedDict``, the envelope and
  each version (every key of a version optional, as a ``needs_file`` of an older shape can leave
  any of them out), rather than letting the checker infer it from the first literal; the
  written file is unchanged. Eleven ``# ty: ignore`` comments go (:issue:`1835`)

- 🏷️ A ``needextend`` append that joins a computed value with another value of the same
  field or link type reads the computed value as the ``FieldFunctionArray`` or
  ``LinksFunctionArray`` it is, and ``FieldFunctionArray`` declares one tuple whose items
  are computed parts, text or numbers, rather than one tuple per item type, which no join
  could be proved to keep. The values a build gives are unchanged. Eight ``# ty: ignore``
  comments go, seven in ``needextend.py`` and one in ``needs_schema.py`` (:issue:`1835`)

- 🏷️ Every function in the shipped code is annotated, and ruff's ``ANN`` rules keep it so
  across the workspace; ``sphinx_needs.setup`` now declares its types, and the internal
  ``profile`` decorator preserves the signature of what it wraps

- 🧪 A conformance corpus for :ref:`fields per need type <needs_types_fields>`,
  ``tests/fixtures/field_declaration_conformance.toml``: 38 cases, one project each, the rules of the
  section as cases, with the values their needs hold and the findings they give; this repository is its
  repository of record and ubCode is to vendor it. Its runner and the derived-field corpus's share their
  corpus-independent half, ``sphinx_needs_testkit.conformance`` (:issue:`2269`, :pr:`2291`)

- 🔧 ``ENV_DATA_VERSION`` is 13: the first build after upgrading re-reads every document, so a
  ``join`` rule that 9.0.0 refused, and a ``links_from_match`` it did not know, are shown on the
  pages whose sources did not change too (:pr:`2228`), and every stored need carries the names of
  its derived fields (:pr:`2289`)

.. _`release:9.0.0`:

9.0.0
-----

:Released: 14.10.2026
:Full Changelog: `8.5.0...sphinx-needs-v9.0.0 <https://github.com/useblocks/sphinx-needs/compare/8.5.0...sphinx-needs-v9.0.0>`__

This release is about **computed values**. A field or link type can be **derived** by a rule
in its configuration, per need type with ``derive_by_type`` (:pr:`2178`, :pr:`2191`,
:pr:`2204`, :pr:`2205`), and every dynamic function, variant and rule is computed in
dependency order (:pr:`2134`). It is a major release because computed values,
``needextend`` filters (:pr:`2127`) and the needs.json readers (:pr:`2189`) can change need
data in certain corner cases -- a value that reads another computed value, a ``needextend``
filter that relied on an earlier ``needextend``'s change, an external source's lowercase
``id_prefix``, or a record whose ``id`` differs from its key -- and their new warnings can
turn a ``-W`` build red until the cause is fixed or suppressed; Python 3.11 is the minimum
(:pr:`1844`), and ``[[…]]`` in need content and the ``need_func`` role are gone
(:pr:`1919`). Also new: ``[variants]`` in ``ubproject.toml`` (:pr:`1996`), ``choose`` /
``when`` / ``otherwise`` (:pr:`2020`), ``:extend_priority:`` (:pr:`2083`) and content
parsed in its declared markup (:pr:`2135`).

Improvements
............

- ✨ New :ref:`choose <choose>`, ``when`` and ``otherwise`` directives include one of
  several branches of content, chosen by variant data (:pr:`2020`)

  A ``choose`` runs its ``when`` tests in order, and the first ``when`` whose condition
  is true is included; an ``otherwise``, the optional default, comes last; when no test
  holds and there is no ``otherwise``, nothing is rendered. The other branches are never
  parsed, so the needs inside them are never created:

  .. code-block:: rst

     .. choose::

        .. when:: var.arch == "arm"

           ARM content.

        .. when:: var.arch == "x86"

           x86 content.

        .. otherwise::

           Content for every other architecture.

  Conditions are exactly those of the :ref:`if <if>` directive, evaluated by the same
  code, and the conditions after the branch that is taken are not evaluated. A
  ``choose`` may contain only ``when`` and ``otherwise`` directives and comments, and
  nothing outside a branch is ever parsed. Every mistake warns once under the new
  ``needs.choose`` type and skips the whole ``choose``: content outside a branch
  (refused before the body is parsed, so nothing in it runs), a branch inside another
  directive or supplied through an include, a branch written with one colon, no branch
  at all, a ``when`` without a condition, an ``otherwise`` with one, a misplaced or
  second ``otherwise``, an argument on ``choose``, variant data that is not configured,
  and a condition that cannot be evaluated — so a mistake that makes a condition
  unevaluable, such as a misspelt key or a syntax error, never renders a later branch
  or the ``otherwise`` in its place. Works in reStructuredText and in MyST Markdown.
  The undocumented warning ``if`` gives for a condition whose result is not a bool is
  now listed in its documentation.

- ✨ Dynamic functions and variants are computed in dependency order,
  and a value that cannot be computed is reported **(changed output)**
  (:issue:`2064`, :pr:`2080`, :pr:`2081`, :pr:`2134`, :pr:`2136`, :pr:`2143`)

  A ``[[…]]``, ``<<…>>`` or ``<{…}>`` is now computed after every value it reads,
  so a chain of :ref:`copy <copy>` calls, a :ref:`calc_sum <calc_sum>` over computed summands,
  a :ref:`check_linked_values <check_linked_values>` over computed values
  and a variant condition naming a computed field give the chained value in every build,
  whatever the document names, the documents an incremental build re-read, ``-j``,
  the order of the options in a directive, or the order the fields are declared in.
  The link fields are computed first, then the back links are built, then every other field,
  so ``[[copy("links_back")]]`` reads the need's back links, in need-id order,
  and a ``calc_sum`` with ``links_only`` reads the links a ``[[…]]`` computes.
  Your own :ref:`functions <needs_functions>` run after the built-in ones of the same step.
  Link conditions are checked once every value is computed, against the complete back links.
  The new :ref:`needs_processing_order` section documents the whole order,
  from the ``needextend`` directives to the constraints.

  A value that reads itself, directly or through other computed values, is not computed
  and is reported as ``needs.derive_cycle`` (:ref:`needs_derive_cycle`):
  a link or array field keeps the items written in it, any other field is left empty;
  this includes ``:hours: [[calc_sum("hours")]]``, whose sum includes its own need,
  and a variant whose condition reads the field it sets.
  A read that cannot be ordered is reported as ``needs.derive_scope`` (:ref:`needs_derive_scope`):
  a link field's ``[[…]]`` or ``<<…>>`` reading a computed field that is not a link field,
  a back link or a dead-link flag
  (a ``check_linked_values`` or ``links_only`` sum whose need computes its ``links`` too
  reads the field on every need, as the needs those links name are known only once the links are computed),
  and a ``need.<field>`` argument that selects what its call reads while the field is computed in the same step,
  neither of which is run (the field keeps what a cycle member keeps);
  a ``needextend`` filter naming a computed field;
  and a built-in function reading a field your own function computes.
  `ubCode`_'s phase 1 computes the same values and reports the same findings, but for three kinds of difference.
  Registered in ubCode's divergence register: a boolean result in an integer field,
  an unparsable variant condition,
  and the dead-link flags ``has_dead_links`` and ``has_forbidden_dead_links``,
  which are not in ubCode's vocabulary (a condition naming one is reported there).
  Removed on ubCode's side by its own phase 1: a copy of an empty back link list (``[]`` here),
  and an authored array field that is not computed (on a cycle, or whose result the field cannot hold),
  which keeps its written items here.
  Not evaluated by ubCode's phase 1: the ``filter`` arguments of the built-in functions,
  which it evaluates from its phase-2 release, but for a ``filter`` naming ``needs``,
  or reading ``current_need`` by a key that is not written out, which ubCode reports instead.
  The notice warning ``needs.derive_unresolved`` of the unreleased :pr:`2080`, which reported such reads,
  is gone, and a ``suppress_warnings`` entry naming it is a no-op.

  A ``need.<field>`` argument is accepted in field and link values, a ``needextend``'s included
  (:ref:`argument <dynamic_functions_need_arguments>`);
  a need that used one in its own field was not created,
  and a ``needextend`` value that used one was dropped with a ``needs.needextend`` warning.
  One that selects what its call reads fails the call when its field is unset or empty.
  A ``None`` result, such as a ``copy`` of an unset field or a failed ``check_linked_values``,
  adds nothing to a field: alone in a nullable string or array field it leaves the field unset,
  where it was stored as the text ``"None"``, or as ``[None]``, which schema validation then refused.

- ✨ A field or link type can be :ref:`derived <needs_derive>` by a rule declared in its configuration
  (:issue:`2030`, :pr:`2178`, :pr:`2191`, :pr:`2204`, :pr:`2205`)

  A ``derive`` table on its :ref:`needs_fields` or :ref:`needs_links` entry, in :file:`conf.py` or the TOML file
  (or passed to :py:func:`~sphinx_needs.api.configuration.add_field`),
  names a kind and the kind's roles, and the rule computes the value for every need from the project's sources;
  a ``derive_by_type`` table gives a rule per need type instead, overriding ``derive`` for the types it lists,
  and a need of a type without a rule holds the field's default (else ``None``, or the empty value of its type),
  the field closed on every type (:ref:`needs_derive_by_type`).
  The kinds are ``copy`` (a lookup: the need's own field, a named need's, or over a link type),
  ``sum``, ``count``, ``min``, ``max``, ``any``, ``all`` and ``collect`` (roll-ups over a link type
  or its back links, narrowed by a ``where`` filter), ``max`` / ``min`` closed over a link type (``transitive``),
  ``hash`` (computed after every other field) and ``fingerprint`` on a field;
  ``links`` (every need passing a filter) and ``content_links`` (the needs a need's content references)
  on a link type. A rule is computed with the ``[[…]]`` of its step, in dependency order, and its findings are
  those of a call (``needs.derive_cycle``, ``needs.derive_scope``, ``needs.dynamic_function``), with
  ``needs.derive_unique`` for a ``copy`` with ``select = "unique"`` that finds several values.
  The built-in functions are their per-need spellings (:ref:`dynamic_functions_derived`).
  A derived field is closed to authors: a value written for it in a need, or set by a ``needextend``,
  is ignored and reported as ``needs.derive_authored``, and it takes no default.
  A rule is checked when the configuration is read: one that cannot be read is one ``needs.derive_invalid``
  warning, naming the kind and the role, and the field holds its empty value;
  a ``default`` or ``predicates`` beside a rule is reported the same way, and ignored,
  as is a link type's ``copy = true`` into a derived ``links``, or on a derived link type.
  The empty value a derived field holds is not checked against the field's ``schema``, as ``None`` is not;
  a computed value the schema refuses is reported as ``needs.dynamic_function``, and the field holds its empty value.
  The schema in :ref:`needs.json <needs_builder_format>` marks a derived field or link type ``"readOnly": true``,
  and a need created by ``needimport`` keeps the derived values it carries.
  A rule on a core field, or on the ``parent_needs`` link type, is not available in this release, and is reported.
  A ``fingerprint`` digests the whole need -- its id, type, title, status, tags, content and every field and link
  type the project declares that is not derived, ``links`` among them, each where it differs from its default,
  a link's condition dropped -- so that a link condition naming it (``:links: REQ_1[fp == "…"]``) reports
  ``needs.link_condition_failed`` once ``REQ_1`` changes; its one role, ``exclude``, leaves names out
  (:ref:`needs_derive`). No later release changes which names a fingerprint includes, when a name enters, or how
  the text is written: a fingerprint written down stays current until the need, or the configuration of the
  fields it reads, changes.
  `ubCode`_ reads the same configuration, and computes the same values and findings, from
  its phase-2 release.

- ✨ New dynamic function :ref:`links_from_filter`, which links to every need that passes
  a :ref:`filter string <filter_string>` (:pr:`1984`, :pr:`2191`)

  ``:links: [[links_from_filter("type == 'req' and status == 'open'")]]`` links a need to
  every open requirement, in need-id order. The need that contains the call, and its own
  parts, are left out unless ``include_self=True``; parts are tested only with
  ``include_parts=True``. No match is no link, and no warning; an empty filter is an error.
  A need the filter cannot be evaluated on, such as ``hours > 1`` on a need without
  ``hours``, is not linked, without a warning, as for the ``links`` kind.
  It is the per-need spelling of the ``links`` kind of a derived link type.

- ✨ ``needextend`` gains ``:extend_priority:`` (default 500, lower applied first)
  (:issue:`1658`, :issue:`2064`, :pr:`2083`)

  The ``needextend`` directives are applied sorted by
  :ref:`extend_priority <needextend_extend_priority>`, then by document name and line,
  so a project that never sets the option keeps its order,
  and where two set the same option the higher priority is applied last and wins.
  The priority is set on each ``needextend``; there is no project-wide setting for it.

- ✨ :func:`~sphinx_needs.api.need.generate_need_id` returns the id
  :func:`~sphinx_needs.api.need.add_need` assigns to a need that is given none
  (:issue:`2084`, :pr:`2111`)

  An extension that creates needs can now find out, before it calls ``add_need``,
  whether that id is already taken -- a second definition of the same generated id --
  without importing the private ``_make_hashed_id``. ``add_need`` derives the id with
  the same code, so the two cannot drift: it takes the same arguments, ``content`` as a
  ``str`` or a ``StringList``, and an unknown need type raises the same ``invalid_type``
  exception.

- ✨ :func:`~sphinx_needs.api.need.add_need` takes a
  :class:`~sphinx_needs.api.MarkupContent` as ``content``, and the new
  :func:`~sphinx_needs.api.need.ingest_need_record` creates a need from a needs.json-style
  record (:issue:`1885`, :pr:`2135`)

  A need's content can be parsed as reStructuredText or MyST Markdown whatever the
  page's parser, with its warnings at the source file and line it came from
  (:ref:`api_content_markup`); this is what the multi-line needs in source comments of
  sphinx-codelinks (:issue:`1885`, to follow) build on. ``needimport`` now creates each
  of its needs through ``ingest_need_record``. Nothing changes for existing callers. The
  content is not yet restricted: file-reading directives, ``raw``, relative image paths
  and nested need directives in it are not refused.

- ✨ :ref:`needimport` can parse each imported need's content in the markup its
  ``doctype`` names: :ref:`needs_import_parse_by_doctype`, and the directive's
  ``:parse_by_doctype:`` option (:issue:`1898`, :pr:`2153`)

  Markdown exported from a MyST page then renders as Markdown in a reStructuredText page,
  and reStructuredText as reStructuredText in a MyST page, where both were parsed in the
  importing page's markup, and still are by default: the option is off in 9.x, and turning
  it on by default is a question for a later major, after feedback. A ``doctype`` the
  project cannot parse falls back to the page's markup with one ``needs.import_doctype``
  warning per directive per ``doctype``; a need rendered through a ``template`` is parsed
  in the page's markup.

- ✨ An interactive :ref:`needtable` is Sphinx-Needs' own script, ``needstable.js``, instead
  of the vendored DataTables, and loads only on the pages that hold one (:pr:`1920`)

  A table with the default ``:style: datatables`` still sorts, searches, pages, and
  switches columns off, in place: every row and cell Sphinx-Needs rendered stays the same
  element, so ``:style_row:`` classes and the links inside cells survive sorting and
  searching. Two new options set its paging: :ref:`needs_table_page_size` (default
  ``10``) and :ref:`needs_table_page_sizes` (default ``[10, 25, 50, 0]``, where ``0``
  means all rows); a table can override the first with its own
  :ref:`page_size <needtable_page_size>`. **Removed:** the Excel and PDF export buttons
  and the column reordering of 8.5.0's DataTables; a table exports through **Copy** and
  **CSV** only (a CSV file opens in a spreadsheet, and a browser prints). The script and
  its own stylesheet are added only to the pages with an interactive table, so
  ``search.html``, ``genindex.html`` and every page without one load neither; the small
  common ``needstable.css`` that styles every needtable is still on every page, as in
  8.5.0.

- ✨ The variant data can be declared in the ``[variants]`` table of the
  :ref:`needs_from_toml` file, which other tools reading the same file share
  (:pr:`1996`, :pr:`1998`)

  ``[variants] data`` and ``data_file`` (or ``[<prefix>.variants]`` under
  ``needs_from_toml_table``) are read through ``ub-project``, the shared reader of
  ``ubproject.toml``, which becomes a dependency (``ub-project>=1.1.0,<2``). The legacy
  ``[needs] variant_data`` and ``variant_data_file`` keys keep working; when both
  locations are set, ``[variants]`` wins, whole (:ref:`needs_from_toml_variants`). Two new
  warning types, each of which fails a ``-W`` build until it is fixed or suppressed:
  ``needs.variant_data_location``, once per ignored ``[needs]`` key when both locations
  are set, and ``needs.variants_unknown_key``, for any other key in ``[variants]``. A
  mistake in the variant data, whether declared in the TOML file or set in ``conf.py``, is
  now reported in ``ub-project``'s words.

- 👌 The common CSS files are registered in a sorted, deterministic order, so the HTML
  and the CSS cascade no longer vary between otherwise identical builds
  (:issue:`1913`, :pr:`1914`)

- ⬆️ ``jsonschema-rs`` is allowed up to 0.58 (``>=0.37.1,<0.59``; 8.5.0 capped it below
  0.53) **(changed output)** (:pr:`1851`, :pr:`1980`)

  An invalid regex ``pattern`` in a schema now names its location in the error
  (``On instance["properties"]["id"]["pattern"]:``) rather than ``On instance:``.

Breaking changes
................

- ‼️ Python 3.10 is no longer supported: the minimum is 3.11 (:pr:`1844`)

  ``requires-python`` is now ``>=3.11``; 8.5.0 accepted 3.10.

- ⬆️ docutils 0.21 or newer is now required (:pr:`1977`)

  8.5.0 declared none, so it accepted whatever Sphinx did, which is 0.20 for Sphinx 7.4
  through 9.0. Sphinx-Needs imports docutils directly, and 0.21 is the oldest series it is
  type-checked and tested against. The requirement has no upper bound: Sphinx caps
  docutils per series itself.

- ‼️ ``[[…]]`` in a need's content is plain text, and the ``need_func`` role is removed
  (:pr:`1919`)

  Both were deprecated in 4.0.0, with the :ref:`ndf` role as their replacement. A
  ``[[…]]`` in a need's **content** is no longer executed: it renders as written, as in
  any other Sphinx document. A document that still writes ``:need_func:`` gets docutils'
  own ``Unknown interpreted text role "need_func"`` error. Write
  ``:ndf:`copy("id")``` instead (see :ref:`dynamic_functions`). ``[[…]]`` in a need's
  **options** -- ``:status:``, ``:tags:``, ``:links:``, extra fields, the
  :ref:`needs_global_options` defaults -- is unchanged.

- ‼️ Computed values are computed in dependency order **(changed output)**
  (:issue:`2064`, :pr:`2134`)

  Where a ``[[…]]``, ``<<…>>`` or ``<{…}>`` read a value another one computes,
  its result depended on the order the needs were read in,
  and was often the unresolved ``None`` (stored as the text ``"None"`` in a string field),
  an empty value, or a summand silently dropped.
  **It is now the chained value, in every build, so a project that relied on the old value gets another one:**
  a chain gives its last value; a sum includes its computed summands;
  a variant condition sees the computed fields of its need, whatever their declaration order;
  ``[[copy("links_back")]]`` reads the back links instead of ``[]``;
  your own functions run after the built-in ones, so they see computed values;
  and a need that used a ``need.<field>`` argument is created.
  **A cycle and a read that cannot be ordered are new warnings, so a** ``-W`` **build with one fails:**
  a cycle (``needs.derive_cycle``), including a ``calc_sum`` over every need written into the summed field itself
  and a variant whose condition reads the field it sets, is not computed;
  a link field's call reading a later value (``needs.derive_scope``) is not run;
  such a field, and a field whose call fails or returns a result the field cannot hold
  (``needs.dynamic_function``, as before), keeps the items written in it if it is a link or array field,
  and loses the computed ones, and any other such field is left empty.
  A ``needextend`` filter naming a computed field (``needs.derive_scope``),
  which never matched the computed value anyway, reads the value from before it is computed.
  The warnings of the pass come in the order the values are computed
  (the link fields first; each value after those it reads, otherwise by need id and field),
  not in document order.
  To keep such a build green while you fix them,
  add ``"needs.derive_cycle"`` and ``"needs.derive_scope"`` to ``suppress_warnings``.

- ‼️ ``needextend`` filters are evaluated against the needs as written **(changed output)**
  (:issue:`1658`, :issue:`2064`, :pr:`2083`, :pr:`2127`)

  Every :ref:`needextend` filter is evaluated against the needs as written,
  before any ``needextend`` is applied (:ref:`needextend_as_written`);
  it used to see the changes of the ``needextend`` directives applied before it.
  So no ``needextend`` changes which needs another one's filter matches,
  whatever their priorities and the names of their files.

  **A project whose filter relies on a change made by an earlier** ``needextend``
  (a filter on ``status == "closed"`` after the ``needextend`` that closes the needs it means)
  **now modifies the needs written with that value instead, and no warning says so.**
  To keep what such a filter modified, name those needs by ID,
  or write the condition on the values as written.

  A filter is evaluated once in each document it is written in,
  so a ``needs.filter`` warning it gives there is reported once,
  at the first ``needextend`` applied that carries it.
  The notice warning ``needs.needextend_match_order`` of the unreleased :pr:`2083` is gone,
  and a ``suppress_warnings`` entry naming it is a no-op.

- ‼️ ``needimport`` and ``needs_external_needs`` read a needs.json alike **(changed output)**
  (:issue:`2003`, :issue:`1414`, :pr:`2189`)

  The two readers now read the file, and create each need, through one path, so a project
  that read a needs.json one way through one of them can notice:

  - an external source's ``id_prefix`` is added as written: it is no longer upper-cased,
    so the ids of a lowercase prefix change (``ext_`` gives ``ext_REQ_1``, not
    ``EXT_REQ_1``), and every reference to them has to follow;
  - :ref:`needs_id_regex` is no longer applied to imported needs (it never was to
    external ones): the regex is for the ids this project authors, not for the ids it
    reads -- an imported or external need's id is the data of the project that wrote it,
    and an ``id_prefix`` may not match any pattern of this project;
  - a record without a ``title`` is refused by ``needimport`` (``needs.import_need``), as
    it already was for external needs; a ``content`` that is not a string is refused for
    external needs (``needs.load_external_need``), as it already was on import;
  - a need's id is the **key** of its record in the version's ``needs`` object, not the
    record's ``id`` field. A record whose ``id`` field differs from its key is imported
    under the key and reported (``needs.needimport`` / ``needs.external_needs``); the
    ``id`` field used to win, silently. A record whose key is empty is refused by both
    readers, where the key used to be ignored and the record imported under its ``id``
    field (an external source whose ``id`` field was empty too created a need with an
    empty id, or with the bare, upper-cased ``id_prefix``);
  - when two external sources define the same id, the first source listed keeps it and
    the second is refused with a ``needs.load_external_need`` warning (the first among
    the records that were added: a first source whose record is refused leaves the id to
    the next). This used to depend on the sources' ``base_url``: with different values the
    second was already refused (the first won), but with the *same* ``base_url`` the
    second source silently deleted and replaced the first (the last won);
  - a need of this project with the id of an external need replaces the external need,
    with a ``needs.create_need`` warning, where it used to be refused and not rendered;
  - a needs.json that cannot be obtained or read -- missing, a failed download, not valid
    JSON, without the version asked for, or without ``versions`` or ``needs`` -- is one
    warning and adds no need, where the build used to abort (or, for an external source with
    missing or empty ``versions``, stayed silent; a missing ``needimport`` file was already a
    warning);
  - with an ``id_prefix``, a link field or an id written in the ``content`` that names a
    need of the file gets the prefix **even when** ``:ids:`` or ``:filter:`` leaves that
    need out of the import. It used to be prefixed only when the target was imported, so
    such a reference could resolve to a need of the importing project, or to the same id
    imported unprefixed by another ``needimport``. It is now rewritten to the prefixed id,
    which exists only if that need is imported with the same prefix; otherwise a link field
    or a ``:need:`` role naming it is a dead link, reported as ``needs.link_outgoing`` or
    ``needs.link_ref`` (a plain-text id is rewritten and nothing resolves it) -- not as a reader
    warning, so ``suppress_warnings`` has to name those. A reference to an id the file does
    **not** contain is still left unprefixed and may resolve in the importing project: the
    file's ids are its namespace, and the prefix is the only way to say so;
  - an external source's ``target_url`` template sees the need with the file's schema
    defaults merged, its ``id`` the key, and a legacy ``description`` as ``content``.

  **The new warnings (** ``needs.needimport`` **and the new** ``needs.external_needs``
  **) fail a** ``-W`` **build that used to abort or stay silent**; to keep such a build
  green while you fix the file, add ``"needs.needimport"`` or ``"needs.external_needs"``
  to ``suppress_warnings``. A reference the prefix rewrites to a need that is not imported
  is reported as ``needs.link_outgoing`` (a link field) or ``needs.link_ref`` (a ``:need:``
  role in the content), not as a reader warning, so suppressing the two reader codes does
  not keep such a build green: ``suppress_warnings`` has to name those two as well.

Internal changes
................

- 🔧 The repository is a uv workspace, and Sphinx-Needs lives in ``packages/sphinx-needs``
  (:pr:`1839`, :pr:`1846`)

  The published package is unchanged; two things that name the repository change. An
  install from git of a commit after the move needs the subdirectory --
  ``pip install "sphinx-needs @ git+https://github.com/useblocks/sphinx-needs@<ref>#subdirectory=packages/sphinx-needs"``
  -- because the repository root is not a package. And release tags are
  ``sphinx-needs-v<version>``, the shape every package in the repository shares; the bare
  ``<version>`` tag is still pushed beside it, so ``git+…@<version>`` pins and the
  documentation's ``stable`` version keep working.

- 🔧 The sdist no longer ships ``tests/`` or ``performance/`` (:pr:`1905`)

  The suite loads its fixtures from a workspace member that is never published, so a
  shipped suite could not run; ``docs/`` is still included. Run the suite from a
  repository snapshot.

Bug fixes
.........

- 🐛 needimport and needs_external_needs read needs.json through one reader and one record
  path (:issue:`2003`, :issue:`1414`, :issue:`2158`, :issue:`2165`, :issue:`1472`,
  :pr:`2189`)

  Both readers take the file's envelope, the version and the need records from one reader,
  and create each need through one record path, which keeps the ten fields each reader
  reads differently (how an imported need is rendered; where an external need was) as
  the one stated difference. A file no need can be read from is one warning, at the
  directive for ``needimport`` and as ``needs.external_needs`` for an external source, and
  the build goes on. The key of each record is its id, so a record with a missing or
  non-string ``id`` is read under its key instead of crashing the build, and an ``id``
  that differs from the key is warned about. A record whose ``parts`` is not a mapping is
  refused with a warning instead of crashing the build. A file written without its
  defaults and without the schema to restore them is warned about. A record whose key is
  empty is refused. With an ``id_prefix``, a link or a reference in the content to a
  need of the file is prefixed also when ``:ids:`` or ``:filter:`` leaves that need out, a
  link given as a string is prefixed too (unless it holds a dynamic function or a variant,
  which is left as written), a ``null`` link no longer crashes the build,
  and an id inside a longer word of the content is no longer rewritten. An ``:ids:``
  naming an id the file does not have is warned about, and a ``:filter:`` that fails is
  warned about once per directive rather than once per need.
  An external need left from a previous build is replaced on an incremental build (or
  removed, when the source now refuses its record), a need of this project that holds an
  external need's id is reported with a ``needs.create_need`` warning on every build, and
  a duplicate across this build's sources is warned about. A download that fails, also
  with an HTTP error status, is reported with its reason; ``needimport``
  reads a ``file://`` URL as a URL, and a local file it misses is read on the next
  incremental build once it exists. An external source's ``target_url`` template sees the
  need with its schema defaults merged, its ``id`` the key, and a legacy ``description``
  as ``content``.

- 🐛 :ref:`check_linked_values <check_linked_values>` and :ref:`calc_sum <calc_sum>` with
  ``links_only`` read the need of a link to a need part, and skip a link to no need
  **(changed output)** (:issue:`2173`, :pr:`2177`, :pr:`2194`)

  A link may name a need part (``:links: REQ_1.a``), and both functions looked such a link
  up by its whole text, which names no need: the call failed with a
  ``needs.dynamic_function`` warning and the field was left empty. A part link now reads
  its need's fields, as the back links already count it on that need, so two parts of one
  need read that need twice, as a need linked twice is read. A link whose text has a dot
  is read as ``<need>.<part>``, as every other reader of a link reads it, so one naming a
  part the need does not have reads the need, and one whose text before the dot names no
  need is a link to no need. A link to no need is now skipped, as the derived-field kinds
  skip it; it failed the call, a second report of the dead link, which is reported as
  before, and the field was left empty. `ubCode`_ reads a part link the same way, and
  skips a link to no need as it does from its phase-2 release.

- 🐛 A :ref:`needs_fields` entry named after a link type (``links``, ``parent_needs``, or one
  of :ref:`needs_links` or ``needs_extra_links``) is reported and ignored, instead of
  stopping the build ("Field 'tests' already exists", or "Same name for link and field")
  (:pr:`2194`)

  It is a ``needs.config`` warning; a ``parent_needs`` entry carrying a ``derive`` rule is
  reported as a rule on a core field, ``needs.derive_invalid``. The link type works as before.

- 🐛 An integer a dynamic function or a variant gives is a float in a ``number`` field
  **(changed output)** (:pr:`2194`)

  ``:hours: [[copy("points")]]``, ``points`` being an ``integer`` field, stored ``3`` in the
  ``number`` field ``hours``, where an authored ``3`` is ``3.0``: ``needs.json`` wrote ``3``,
  and a ``hash`` rule over the field read ``[3]``; so did ``<{ var.n }>`` with ``n`` an
  integer in the variant data. A value computed into a field takes the field's type, as a
  derived field's does and as `ubCode`_ stores it: a float in a ``number`` field (and in
  an array of numbers), an integer in an ``integer`` field. A float returned into an
  ``integer`` field is still reported, and a boolean is not a number.

- 🐛 :ref:`copy` with ``upper=True`` or ``lower=True`` changes the case of each item of a
  list **(changed output)** (:pr:`1984`, :pr:`2194`)

  The whole list used to be converted to its printed form first, so
  ``:tags: [[copy("tags", "SRC_1", upper=True)]]`` on a need tagged ``alpha, beta`` gave
  one tag, ``['ALPHA', 'BETA']``, brackets and quotes included. It now gives the two
  tags ``ALPHA`` and ``BETA``. A value that is not a list is unaffected.

- 🐛 ``c.this_doc()`` works in the ``filter`` of :ref:`copy` **(changed output)**
  (:pr:`1984`, :pr:`2194`)

  The filter was evaluated without the document of the need, so ``c.this_doc()`` ended
  in a ``this_doc can not be used in this context`` warning, nothing passed the filter,
  and ``copy`` read the current need instead.

- 🐛 :ref:`ndf` shows a link a dynamic function returns as its need id **(changed output)**
  (:pr:`1984`, :pr:`2194`)

  A function returning links, such as :ref:`links_from_content <links_content>`, was
  shown as ``NeedLink(id='REQ_1', part=None, condition=None)``; it is now ``REQ_1``, or
  ``REQ_1.p1`` for a part.

- 🐛 The ``filter`` of :ref:`calc_sum` can name ``needs`` **(changed output)**
  (:issue:`1452`, :pr:`1453`, :pr:`2194`)

  The filter was evaluated without the list of all needs, although a
  :ref:`filter_string` documents it, so a filter such as
  ``any(id in s["links"] for s in needs if s["type"] == "story")`` ended in a
  ``name 'needs' is not defined`` warning for every need, and the value was summed as if
  there were no filter. Such a filter is evaluated after the other built-in functions;
  a flag declared on each need, and a filter naming it, is the portable and faster
  spelling (:ref:`needs_derive`).

- 🐛 Link ids that sort alike are listed in one order in every build
  **(changed output)** (:pr:`2193`)

  ``needs.json`` and the HTML list a need's links and back links in natural order
  (``REQ_2`` < ``REQ_9`` < ``REQ_10``, letters case-folded), and ids that order alike
  in it, such as ``R_02``, ``R_2`` and ``r_2``, came in the order of the build's set of
  links, which could change from one build to the next. They now follow the id itself,
  compared character by character: ``R_02``, ``R_2``, ``r_2``, and links to one target
  under several conditions follow the link with its condition (``R_2``, then
  ``R_2[status == 'closed']``, then ``R_2[status == 'open']``). A ``hash`` rule writes ids
  with one natural key in the same order, and a target under several conditions once,
  as it drops the conditions. `ubCode`_ sorts them the same way from its phase-2 release.

- 🐛 A change to :ref:`needs_fields` or :ref:`needs_links` (and the deprecated
  ``needs_extra_options``, ``needs_extra_links`` and ``needs_global_options``) re-reads
  every document (:pr:`2192`)

  The needs of the documents an incremental build did not re-read kept what they were
  created with: a ``default`` or ``predicates`` added to a field (or to
  ``needs_global_options``) was not applied to them, and a field made derived kept its
  authored value there. A changed field or link configuration now re-reads every document.

- 🐛 ``needextend``'s ``:+field:`` on a nullable field the need never set sets the field,
  instead of crashing the build (:issue:`2038`, :pr:`2102`)

  A field of :ref:`needs_fields` is nullable unless it says otherwise, so a need that does
  not set it holds no value. Appending a value to such an unset array field ended the
  build with ``Value after * must be an iterable, not NoneType``, and appending a dynamic
  function to an unset array or string field ended it with
  ``Cannot append non-string/array value``; appending a value to an unset string field
  already set it. Appending to an unset field now sets it to the appended value in every
  case, as ``:+tags:`` does on a need without tags. The two events an extension can
  connect to around the ``needextend`` directives, ``needs-before-post-processing`` and
  ``needs-before-sealing``, are now documented in the :ref:`api`.

- 🐛 An :ref:`if <if>` condition whose result has no truth value is reported, instead of
  ending the build **(changed output)** (:issue:`2025`, :pr:`2029`)

  Taking the truth value of a result runs the result's own ``__bool__``, which may raise,
  as it may for a value of :ref:`needs_variant_data` of a user-defined type.
  That ended the build with a traceback, after the warning for a result that is not a bool.
  It is now the one ``directive expression failed`` warning of the ``if`` or ``when``,
  and the condition cannot be evaluated: the body is skipped, and a ``when`` skips its
  whole ``choose``, as for any other condition that fails.
  A result whose truth value can be taken but whose repr raises, which ended the build too,
  is now reported with a placeholder in the warning for a result that is not a bool,
  and its truth value is used.

- 🐛 An :ref:`if <if>` warning in an included file names that file by its absolute path
  **(changed output)** (:issue:`2027`, :pr:`2029`)

  It named the file as docutils records it, relative to the working directory
  (``docs/inc.txt`` for a build run from the project's parent directory),
  where a ``when`` in the same file names it absolutely, as Sphinx names the file of a
  node's location.

- 🐛 :ref:`calc_sum <calc_sum>` and :ref:`copy(filter=) <copy>` read needs in need-id order
  **(changed output)** (:issue:`2064`, :pr:`2078`)

  A whole-project ``calc_sum`` adds the needs' values in ascending need-id order,
  and ``copy`` with a ``filter`` copies from the match with the lowest id,
  comparing ids as strings (``REQ_10`` comes before ``REQ_9``).
  Both used to read the needs in the order they reached the build environment,
  so the last digits of a sum of non-integer values, and which need ``copy(filter=…)``
  copied from, depended on which documents the last build re-read and on ``-j``;
  they no longer do, and for a sum of literal values over every need,
  the total is the one `ubCode`_ computes.
  A ``calc_sum`` with ``links_only`` keeps adding in the order the links are written.
  The error for a ``calc_sum`` outside a need now names ``calc_sum``.

- 🐛 A ``functions`` key under ``[needs]`` in the TOML file is ignored with a warning
  instead of crashing the build **(changed output)** (:issue:`2064`, :pr:`2079`)

  :ref:`needs_functions` holds Python callables, which a :ref:`needs_from_toml` file
  cannot hold, and the key ended the build with
  ``'str' object has no attribute '__name__'``, whether it was an array, a string or a
  table. It is now one ``needs.config`` warning and the key is ignored, whatever its
  value: an empty ``functions = []`` is reported as well, and no longer clears the
  ``needs_functions`` of :file:`conf.py`.
  The same crash came from :file:`conf.py` for a ``needs_functions`` entry that is not
  callable, which is now skipped with a ``needs.config`` warning instead.

- 🐛 A :ref:`needs_functions` value that is not a list, and an entry without a
  ``__name__``, are reported with a warning instead of crashing the build
  **(changed output)** (:issue:`2073`, :pr:`2112`)

  ``needs_functions = None``, or a bare function where a list of functions belongs, ended
  the build with ``TypeError: ... is not iterable``, and an entry without a ``__name__``,
  such as a ``functools.partial`` or an instance with ``__call__``, ended it with an
  ``AttributeError``, because a dynamic function is registered, and called, by its name.
  A value that is not a list or tuple is now one ``needs.config`` warning naming its type,
  and nothing is registered from it; a string, which was read one character at a time
  with a warning for each, is reported the same way. A set of functions, or another
  iterable of functions that is neither a list nor a tuple (a frozenset, a generator),
  used to register them beside Sphinx's own type warning, and is now ignored with the
  same ``needs.config`` warning.
  An entry without a ``__name__`` is skipped with a ``needs.config`` warning, and the
  rest of the list is still registered.
  Such a callable is registered with
  :py:func:`~sphinx_needs.api.configuration.add_dynamic_function` and its ``name``
  argument, which now raises ``NeedsApiConfigException`` asking for that name when it is
  not given, instead of an ``AttributeError``.

- 🐛 Under ``-j N``, a need id defined in two documents renders its card once,
  on the document that kept the need **(changed output)** (:issue:`2087`, :pr:`2106`)

  Serially, the second definition is refused with a ``needs.create_need`` warning.
  In a parallel build, two documents read by different processes each created the need;
  the merge kept one and warned ``needs.duplicate_id`` about the other, but the other
  document's page still rendered a card: the kept need's title and fields over the
  dropped directive's content. A :ref:`needextract` of the id could copy the dropped
  directive's content as well. A need's card is now rendered only on the document the
  need is recorded on, in every builder, and ``needextract`` copies the kept need's
  content.

- 🐛 On Sphinx 7.4 with ``show_warning_types = True`` the ``[needs.*]`` type of a warning
  is shown once, not twice (:issue:`2091`, :pr:`2108`)

  Before Sphinx 8, Sphinx-Needs appends the type to its warnings itself, as Sphinx 8 does
  by default; it also did so when ``show_warning_types`` had Sphinx 7.4 append it, so the
  line ended in ``[needs.link_outgoing] [needs.link_outgoing]``. It is now appended only
  where Sphinx does not append it.

- 🐛 A service whose ``class`` cannot be registered is skipped with a warning instead
  of crashing the build **(changed output)** (:issue:`2067`, :pr:`2113`)

  A :ref:`needs_services` entry with both ``class`` and ``class_init`` is registered from
  them, and a ``class`` that is not callable or has no ``options`` ended the build with
  ``'str' object has no attribute 'options'`` -- which every ``class`` set in a
  :ref:`needs_from_toml` file did, since that file can only give it a string.
  A ``class_init`` that is not a mapping ended it the same way.
  Such a service is now one ``needs.config`` warning, naming the key and what is wrong
  with its value, and is not registered; the build goes on. A service whose ``class`` is
  callable with ``options`` and whose ``class_init`` is a mapping registers as before,
  whether or not the class derives from ``BaseService``, and a table that holds a
  service's options only is read as before, without a warning.

- 🐛 A :ref:`needservice` naming a service that is not registered is a warning instead of
  a traceback **(changed output)** (:issue:`2101`, :pr:`2113`)

  It ended the build with a raw ``NeedsServiceException`` traceback, which, deriving from
  ``BaseException``, escaped Sphinx's own error handler, so no log file was written either.
  It is now one ``needs.load_service_need`` warning located at the directive, with the
  same text, which names the service and the registered ones; the directive adds nothing
  and the build goes on. This is also the path of a service skipped for its
  configuration, above. ``NeedsServiceException`` now derives from ``Exception``.

- 🐛 A :ref:`needextend` option whose dynamic or variant function cannot be parsed is a
  warning instead of crashing the build **(changed output)** (:issue:`2109`, :pr:`2116`)

  A value such as ``:status: [[copy(need.id)]]`` ended the build with an uncaught
  ``FunctionParsingException``, because a ``need.<attr>`` argument is not admitted where
  the directive parses its options; any other dynamic function that cannot be parsed, and a
  variant function that cannot be parsed (``VariantParsingException``), ended it the same
  way. Each is now one ``needs.needextend`` warning at the directive, naming the option and
  the parse error, and that option is skipped while the directive's other options still
  apply, as for a value that cannot be converted. Whether a ``need.<attr>`` argument should
  be admitted in a ``needextend`` value is a separate question, unchanged here.

- 🐛 :ref:`needimport` imports a need without ``tags`` under ``:tags:``, and reports a need
  whose ``content`` is not a string instead of crashing the build **(changed output)**
  (:issue:`2132`, :issue:`2147`, :pr:`2163`)

  A ``:tags:`` option ended the build with ``KeyError: 'tags'`` on a needs.json record
  that has no ``tags`` key, as a hand-written file or another producer may omit it, and
  with a ``TypeError`` on one whose ``tags`` is ``null``, a string or another value that
  is not a list. The option's tags are now added to the record's own for a missing,
  ``null``, list or string ``tags``: a missing or ``null`` ``tags`` gets the option's
  tags, a list is extended, and a string, an empty one included, is extended with the
  option's tags and converted as ``add_need`` converts a string ``tags`` without the
  option (with ``:allow_type_coercion: false`` the record's string is refused as it is
  without the option); any other value is refused by ``add_need`` as a ``tags`` value
  that is invalid. A record whose ``content`` -- or, when that is empty, the legacy
  ``description`` -- is not a string, such as ``5`` or ``null``, ended the build with an
  ``AttributeError``, whether or not its content was parsed by its ``doctype``; one whose
  ``type`` is a list or an object ended it with a ``TypeError``. Each is now the
  ``needs.import_need`` warning naming the need and the key (``content must be a string,
  not int``), and the need is skipped; a record whose ``type`` is another value that is
  not a string, such as ``5`` or ``null``, is reported with the same text instead of
  ``Unknown need type 5.``. A record with no ``content`` key, or an empty one, still
  imports with empty content.

- 🐛 :ref:`needgantt` rounds a completion given as a float to a whole percentage
  (:pr:`1870`)

  PlantUML's gantt grammar takes an integer percentage, and PlantUML 1.2026.8 rejects a
  statement such as ``is 90.0% completed``, losing the whole chart; a completion field
  typed ``number`` is how such a float arrives.

.. _`release:8.5.0`:

8.5.0
-----

:Released: 03.09.2026
:Full Changelog: `v8.4.0...v8.5.0 <https://github.com/useblocks/sphinx-needs/compare/8.4.0...8.5.0>`__

This release is about **charts**, and about the tooling behind the project. :ref:`needpie`
and :ref:`needbar` gain a scope — the same ``:filter:``, ``:status:``, ``:tags:`` and
``:types:`` options a view directive takes — and accept the ``cypher`` option a chart
authored for `ubCode`_ carries, so one document builds in both tools. Schema validation
errors now name the keyword that failed and report a ``$ref`` at its definition, which
changes their text. The bug fixes continue the previous release's theme: a :ref:`needuml`,
:ref:`needarch` or :ref:`needextract` input that used to end the build with a traceback,
and a malformed :ref:`needs_warnings` filter, are now located warnings — and, for a project
that builds with ``-W``, can turn a green build red until the reported mistake is fixed or
suppressed. Under the hood the development toolchain moves to a committed ``uv.lock``,
``poe`` tasks and ``ty``; none of that touches the published package.

Improvements
............

- ✨ :ref:`needpie` and :ref:`needbar` now accept the ``:filter:``, ``:status:``,
  ``:tags:`` and ``:types:`` options, as the scope a chart is counted over (:pr:`1831`)

  The four options were rejected on both chart directives with an ``unknown option``
  error. They now select the needs and parts a chart counts over, once for the whole
  chart: every content line or grid cell is counted as its own result restricted to
  that scope, a static value such as ``10`` is left alone, and a chart that carries
  none of the four counts over the whole project exactly as it did before.

  A scope holds what the same four options select on a view directive such as
  :ref:`needlist`, so a chart and a list written with the same options select the same
  needs. On :ref:`needpie` a ``:filter-func:`` is handed the needs of the scope, as the
  same view an unscoped chart hands it, so a scope restricts what such a function counts
  from, not what it returns. The view gains one public method for that,
  ``NeedsAndPartsListView.filter_id_complete``, which selects exactly the given needs and
  parts by ``id_complete``.

  Neither directive gains an empty state it did not have: a pie of only filter lines
  whose scope selects nothing shows its ``:filter_warning:`` text, exactly as it does
  for filters that match nothing, while a bar chart, which has no such text, draws all
  zeros.

  This is also the Sphinx-Needs half of a chart authored for `ubCode`_: the ``cypher``
  query ubCode reads as a chart's scope is ignored by a Sphinx build, so writing the
  same scope with these options beside the query makes both tools count over the same
  needs. See :ref:`needpie_scope` and :ref:`needbar_scope`.

- 👌 :ref:`Schema validation <schema_validation>` errors now name the failing keyword, and
  report ``$ref`` targets at their definition **(changed output)** (:pr:`1819`)

  The ``jsonschema-rs`` requirement moves from ``~=0.37.1`` to ``>=0.37.1,<0.53.0``,
  which brings a rewritten error renderer with it. Which schemas validate, which needs
  are reported, and the warning subtypes (``sn_schema_violation.*``) are all unchanged —
  only the message text is different.

  The failing keyword is now named, and the instance path is given relative to the
  sub-schema that failed rather than from the root:

  .. code-block:: text

     - Failed validating in schema
     + Failed validating "pattern" in schema["properties"]["efforts"]
     - On instance["properties"]["efforts"]:
     + On instance:

  A ``$ref`` is reported where it is defined, instead of through the reference:

  .. code-block:: text

     - Failed validating "const" in schema["properties"]["contains"]["$ref"]["properties"]["type"]
     + Failed validating "const" in schema["$defs"]["LinkItemSchemaType"]["properties"]["type"]

  And the names listed by ``Unevaluated properties are not allowed (...)`` are no longer
  sorted alphabetically. The set of names reported is unchanged, and the order is stable.

  If you match on this text — in a test, a log filter, or a ``suppress_warnings`` entry
  keyed to a message body rather than to a subtype — it will need updating.

- ✨ The ``cypher`` directive option is now accepted on :ref:`needpie` and :ref:`needbar`
  for `ubCode`_ compatibility (:pr:`1818`)

  The two chart directives join :ref:`needlist`, :ref:`needtable` and :ref:`needflow` in
  accepting this option and then ignoring it, so that a document authored for ubCode also builds
  with Sphinx-Needs, instead of failing with an ``unknown option`` error.
  The option never reaches a node, the rendered output, or the ``needs.json`` file.

  On :ref:`needpie` the no-op is visible in the chart, though, which it is not on the three view directives:
  ubCode reads the query as the scope each content line is counted over, whereas Sphinx-Needs
  ignores it, so the same chart can show different numbers in the two tools.

  On :ref:`needbar` the option is accepted so that a document already carrying it builds
  in both.
  See :ref:`ubCode compatibility <ubcode_compat_options>` for the exact per-directive list.

Internal changes
................

- 🔧 mypy is replaced by `ty <https://docs.astral.sh/ty/>`__ for type checking (:pr:`1830`)

  The ``typing`` dependency group is the pinned floor environment — the oldest supported
  Sphinx and Docutils series, the stubs, and ty itself — installed into ``.venvs/typing``,
  and ``uv run poe typecheck`` checks against it, as do the prek hook and CI. Nothing about
  the published package changes: the group is development-only metadata, like the rest of
  ``[dependency-groups]``.

- 🔧 The development extras ``test``, ``test-parallel`` and ``benchmark`` become dependency
  groups, tox is replaced by `poe <https://poethepoet.natn.io/>`__, and CI installs every
  job from ``uv.lock`` (:pr:`1823`)

  The three extras installed only the tools this project is developed with, so this does
  not affect users of the package; ``pip install sphinx-needs[test]`` (or
  ``[test-parallel]``, or ``[benchmark]``) no longer resolves, because dependency groups
  are not published metadata. A contributor gets them with ``uv sync``, and every task —
  the test suite against each supported Sphinx series, the type checker, the documentation
  builds — is listed by ``uv run poe``, as :doc:`contributing` describes.

  The ``plotting``, ``docs`` and the other ``theme-*`` extras are unchanged. ``theme-furo``
  now requires furo 2025.12.19 or newer, the first release of that theme that supports
  Sphinx 9. Every earlier release caps Sphinx below 9.0, so a documentation build with the
  furo theme could not use the Sphinx this package already supports.

Bug fixes
.........

- 🐛 A :ref:`needs_warnings` filter that is neither a string nor a callable is now
  reported, instead of ending the build **(changed output)** (:pr:`1830`)

  The guard for such a value called the warning logger without its ``subtype`` and
  ``location`` arguments, so it raised ``TypeError`` at the end of the build rather than
  logging anything. The entry is now reported as a ``needs.config`` warning and skipped,
  and the remaining warning checks still run.

- 🐛 Eight :ref:`needuml` and :ref:`needarch` inputs that were ignored, or that ended the
  build, are now reported **(changed output)** (:pr:`1800`)

  Three of them ended the whole build with a Python traceback and a "report this to the
  developers" banner, none of them naming the document it came from:

  - An ``:extra:`` value containing a second colon — a URL, a time, a namespaced
    identifier — raised ``ValueError: too many values to unpack``. A pair is now split on
    its first colon only, with both halves stripped, so such values are usable; a segment
    carrying no colon at all is reported and skipped, and an empty one (from a trailing
    comma) is skipped in silence, as an empty ``:config:`` segment always has been.
  - ``uml(id, key=...)`` naming an arch key the need does not carry raised a bare
    ``KeyError``, because the guard subscripted ``arch`` before testing for the key. The
    message the code already held, naming both the key and the need, is now the one
    raised.
  - ``import()`` given an option holding a plain string consumed it one character at a
    time, looking each character up as a need id and reporting the first character as an
    unknown id. Such a value is now refused by name, and a list of ids is imported as it
    always was. Note the one shape this ends: under a ``needs_id_regex`` permitting
    single-character ids, a *string* of concatenated ids used to import them one by one,
    and now errors. An option that is defined but unset still imports nothing, silently.

  **The whitespace strip is the one change to what a working document renders.** It only
  affects an ``:extra:`` written with spaces around a pair, which the documented example
  never had: ``:extra: a:1, b:2`` stored the key ``" b"``, unreachable from a template, so
  ``{{ b }}`` rendered empty and now renders ``2``; and ``:extra: name: X`` stored ``" X"``
  and rendered a leading space, which it no longer does. Both are what the author wrote the
  pair to mean.

  The rest were silent, and are unchanged in what they render:

  - Without ``sphinxcontrib.plantuml`` installed, every diagram in the project was
    replaced by an error node on the page and nothing at all was logged.
  - A ``:config:`` name that ``needs_flow_configs`` does not define was dropped. The
    names it does define are still applied.
  - A non-numeric ``:scale:`` fell back to 100, which it still does.
  - ``ref()`` given both ``option`` and ``text``, or neither, was accepted without a
    word: its own validation read ``(option and text) and (not option and not text)`` and
    so could never hold. What is rendered is unchanged — ``option`` still wins over
    ``text``, and a call with neither still renders a link with no label.
  - ``import()`` ignored an option name the need does not carry.

  The two template-function warnings above are emitted once per distinct message for the
  whole build, so the same call on the same need in a second document is not reported
  again.

  **If you build with** ``-W``, the general rule applies here as it does elsewhere in this
  release series: a mistake that used to be silent — or to crash — is now a warning, and a
  warning fails a ``-W`` build. A project can start failing where it passed even though
  nothing about it changed, most easily by not having ``sphinxcontrib.plantuml`` installed,
  which now reports one warning per needuml. Silence them with
  ``suppress_warnings = ["needs.needuml"]``; the ``:scale:`` one keeps the existing
  ``needs.diagram_scale`` subtype shared with the other diagrams, so covering both takes
  ``suppress_warnings = ["needs.needuml", "needs.diagram_scale"]``. A third subtype,
  ``needs.uml``, already existed and is unchanged: it covers only the
  :ref:`needs_uml_process_max_time` warning.

  Finally, the :ref:`needumls_builder` builder no longer truncates the ``.puml`` files an
  earlier run saved. The generated content is filled in while a document is written,
  after the environment has been pickled, so a build that re-read nothing held an empty
  value for every needuml and wrote it over the good file — reproducible with two
  consecutive ``sphinx-build -b needumls`` runs, the second leaving zero bytes behind. A
  needuml with no generated content is now skipped instead, which also means a build over
  an already up-to-date ``.doctrees`` writes nothing rather than emptying everything; use a
  fresh output folder or ``-E`` to regenerate. A needuml is still not re-rendered when a
  need it references changes in another document; that needs dependency tracking and is not
  addressed here.

- 🐛 Six :ref:`needextract` inputs that ended the build are now reported instead
  **(changed output)** (:pr:`1795`)

  Each of these ended the whole build with a Python traceback and a "please report this
  to the developers" banner, three of them from the directive's own option surface:

  - an argument that looks like a need ID but names no need,
  - an argument and ``:filter:`` together — the combination the documentation warns
    about,
  - ``needs_include_needs = False`` with any needextract in the project, which gave no
    diagnostic at all,
  - a ``needtable`` in the content of an extracted need,
  - a ``needextract`` in the content of an extracted need,
  - a footnote reference in the content of an extracted need.

  The first three were one defect: the name holding a needextract's filter result was
  assigned inside the loop over a document's nodes and read once after it, so any node
  taking an early exit left it unbound. All three are now reported (or, under
  ``needs_include_needs = False``, silently dropped, exactly as every other view
  directive drops itself) and the rest of the build stands.

  The other three come from *when* a need's content is copied. It is snapshotted while
  the need's directive runs, before any of its document's transforms, and spliced into
  the extract's document after all of *that* document's transforms — so it sees neither
  document's pipeline, and a handful of transforms are replayed over it by hand. One of
  those replays, ``env.resolve_references()``, ends by emitting ``doctree-resolved``,
  with the detached container holding the copy standing in for a document: every
  listener of the event ran a second time on a node that is not a document, this
  extension's own listeners included. Sphinx's post-transforms are now applied directly
  instead, so the event is emitted once per document and always with a document — a
  guarantee a third-party listener gets too.

  What a copy cannot render is now dropped from it and named, rather than reaching a
  processor or the writer that cannot cope:

  - ``needbar``, ``needextract``, ``needpie``, ``needtable`` and ``needuml`` — and so
    ``needarch``, which is ``needuml`` restricted to a need's content — in the content of
    an extracted need are omitted from the copy, each reported at the needextract site.
  - A footnote reference in it is rendered as the marker its author wrote, without the
    trailing ``_``, and reported. The footnote's own text stays where it is, so nothing
    disappears from the page.

  Everything else a copy carries is unchanged, byte for byte: rich markup, code blocks,
  images, substitutions, nested needs, figures under ``numfig``, and needs extracted in
  their own document or defined later in the build. In particular the reference contract
  is untouched — a ``:ref:`` or ``:need:`` inside extracted content still resolves to
  the page the need is written on, and so does the extract card's own ID chip.

.. _`release:8.4.0`:

8.4.0
-----

:Released: 27.08.2026
:Full Changelog: `v8.3.1...v8.4.0 <https://github.com/useblocks/sphinx-needs/compare/8.3.1...8.4.0>`__

This release is about the **view directives**, and about a build that no longer stops at
the first bad value. :ref:`needflow` gains a portable vocabulary — a ``:direction:`` that
means the same thing on both engines, named legend configurations, and a
``:show_link_names:`` that says what each connection is labelled with — alongside a long
list of fixes to both of its emitters. :ref:`needs_card_layouts` describes a need's card
as a small dictionary instead of a hand-written layout string, :ref:`list2need` builds its
needs directly and so works in Markdown documents and records the line each need was
written on, and every view can cap what it shows with ``max_items``. Running through the
rest is one theme: configuration mistakes and render failures that used to end the build
with a traceback are now located warnings, which leaves the rest of the build in place —
and, for a project that builds with ``-W``, can turn a green build red until the reported
mistake is fixed or suppressed.

Improvements
............

- ✨ :ref:`list2need` works in Markdown documents, and records the line each need was
  written on (:issue:`1349`, :pr:`1790`)

  The directive used to render every item into a need directive through a template and
  hand the result back to the parser. That step is gone: the items are built directly,
  and a nested item is placed inside its parent. The syntax and its parsing are
  untouched — the same list structure, the same ``(ID)`` capture, the same
  ``:delimiter:`` split, the same ``((option="value"))`` region, the same validation —
  so a list that built before builds the same needs, with the same IDs, apart from the
  one class of item named under Breaking changes below.

  What the step cost, and is therefore fixed:

  - A list written as a ``{list2need}`` fence in a MyST Markdown document produced no
    needs at all, only an error naming a myst-parser internal. It now creates its needs,
    like any other directive.
  - Handing generated text back to the parser advanced its line counter for the rest of
    the file, so every need from the directive onwards — the items themselves, and any
    ordinary need directive written below them — was recorded at a line further down the
    file than it was written, by an amount that grew with each list in the document.
    Every ``lineno`` in ``needs.json`` is now the line the need was written on, inside
    an ``eval-rst`` block in a Markdown document too.
  - An item written ``()`` with options, such as ``* ()A title ((status="open"))``, lost
    them: they became body text. They are now set.

  Four inputs that used to be errors are now defined, none of which a document that
  built cleanly can contain:

  - ``((id="MY-ID"))`` names the need. The template wrote both the derived ID and this
    one as two ``:id:`` lines of the same generated need, which docutils refused with
    ``duplicate option "id"``, so the item was dropped. The ID is applied before
    ``:links-down:`` is built, so the links of the other items agree with it. An empty
    ``((id=""))`` is refused with a diagnostic instead.
  - An inline option naming the same link field as ``:links-down:`` — ``((links="X"))``
    under ``:links-down: links`` — used to produce one corrupt link value and an
    ``unknown outgoing link`` warning. The two sets of links are now merged.
  - An item carrying ``((title_from_content="true"))`` reads it as a need directive
    does.
  - A child of a ``((hide="true"))`` item is rendered at the level above it, rather
    than being placed inside a need that is taken out of the document.

  The content of a parent need no longer holds the generated reStructuredText of its
  children — nesting is a property of the document, not of the parent's text — so
  ``needs.json``, and a filter reading ``content``, see the item's own text only.

- 👌 :ref:`needs_variant_data` is resolved while the configuration is being initialised
  (:issue:`1783`, :pr:`1787`)

  The :ref:`needs_variant_data_file` is loaded, and the inline
  :ref:`needs_variant_data` merged on top of it, during ``config-inited`` instead of
  when document reading starts. What is merged, and which value wins — inline over
  file, ``sphinx-build -D`` over :ref:`needs_from_toml` — is unchanged, as are the
  errors reported for a file that is missing or does not contain valid variant data.
  Only the point in the build at which the work happens has moved. The full-rebuild
  fix this also brings is described under Bug fixes below.

  A file that cannot be used now fails the build during configuration, before any
  document is read, rather than once reading has begun.

  An extension that handles ``config-inited`` after Sphinx-Needs can now read the merged
  map, which matters because configuration deciding which documents exist at all — such
  as ``exclude_patterns`` — can only be changed while that event is running.

  In return, an extension that *writes* :ref:`needs_variant_data` from its own
  ``config-inited`` handler no longer has the file merged into what it wrote, and no
  longer has it validated: resolution has already happened by then, so the value is
  taken as it stands. It is used consistently — the :ref:`variant role <role_variant>`
  and ``var.*`` filter expressions always read the same map — but if you write the
  configuration this way and rely on the merge or the validation, set
  :ref:`needs_variant_data` in ``conf.py``, in :ref:`needs_from_toml`, or with
  ``sphinx-build -D`` instead.

- ✨ New :ref:`needflow` ``:direction:`` option and :ref:`needs_flow_direction`
  configuration (:pr:`1782`)

  A diagram says which way it flows as an intent — ``down`` (the default), ``up``,
  ``right`` or ``left`` — and each engine spells that in its own language, so the same
  document renders the same way on either engine.
  The tokens ``TB``, ``TD``, ``BT``, ``LR`` and ``RL`` are accepted as aliases, so a
  habit picked up from Graphviz or Mermaid does not have to be unlearned.

  .. code-block:: rst

     .. needflow::
        :direction: right

  PlantUML has no bottom-up or right-to-left layout, so ``up`` is drawn ``down`` and
  ``left`` is drawn ``right``, with one ``needs.needflow`` warning per project;
  Graphviz draws all four.
  A diagram is never refused for asking: a plainer diagram is better than a failed build.

  An explicit ``:direction:`` also wins over a layout that the ``:config:`` it is written
  beside happens to set, on both engines, and the disagreement is reported.
  A diagram that does not use the option keeps byte-identical diagram source.

- ✨ :ref:`needflow` ``:show_legend:`` takes the name of a legend configuration
  (:pr:`1782`)

  Written bare it draws exactly the legend it always drew, so no existing diagram
  changes — including the long-standing difference that ``plantuml`` lists every
  configured need type while ``graphviz`` lists only the ones it drew.
  Written with a value it names an entry of the new :ref:`needs_flow_legends`:

  .. code-block:: python

     needs_flow_legends = {
         "beside": {"parts": ["types", "links"], "placement": "external"},
     }

  A legend with ``placement = "external"`` is rendered as a document table beside the
  diagram, so it looks the same on both engines, its text is selectable and searchable,
  and it can describe **link types** — which no in-diagram legend ever could.
  It lists only what the diagram actually drew.
  ``parts`` is an ordered list, and the order is contract: ``["links", "types"]`` puts
  the link table first and keeps it there.

  The new :ref:`needs_flow_show_legend` says *which* legend a diagram gets when it asks
  for one without naming it — never *whether*: asking stays with the directive.
  Resolution is a chain — the option's name, then the project default, then the engine's
  own legend — and a name that is not defined warns and hands on to the next step, so a
  typo in one diagram does not cost the project the legend it configured.

  A ``needs_flow_legends`` entry that cannot be used is reported as a ``needs.config``
  warning and skipped, rather than failing the build.

- ✨ New :ref:`needs_card_layouts` configuration, for describing layouts declaratively
  (:pr:`1765`)

  A *card specification* states what a need should show — ``header``, ``meta``, ``footer``,
  ``side`` and ``collapse`` — as a small dictionary, instead of as hand-written layout
  strings. Specifications are compiled into :ref:`needs_layouts` entries during
  configuration, so a card works wherever a layout name is accepted, and can inherit from
  another card or from a built-in layout via ``extends``:

  .. code-block:: python

     needs_card_layouts = {
         "product": {
             "extends": "clean",
             "meta": {"include": ["status", "tags"]},
             "footer": ["id", "type"],
             "collapse": "closed",
         }
     }

  ``needs_layouts`` is unchanged and remains supported for layouts the card vocabulary
  cannot express. A specification that cannot be compiled, or whose name is already taken
  by an existing layout, is reported as a new ``needs.card_layout`` warning and skipped,
  leaving the rest of the build untouched. See :ref:`card_layouts` for the full vocabulary
  and its documented limits.

- ✨ :ref:`needs_card_layouts` elements gain an object form
  (:pr:`1766`)

  Every element string is now shorthand for an object with a ``type`` key —
  ``"image:diagram"`` is spelled ``{"type": "image", "field": "diagram"}`` — and the two
  spellings mix freely in one list. An object without options compiles to exactly the same
  layout as its string shorthand; the strings stay valid and remain the documented default.
  The object form exists to carry options: ``height`` and ``width`` on ``image`` elements,
  and ``label`` on ``field`` elements, replacing the field name in the rendered
  ``name: value`` pair:

  .. code-block:: python

     needs_card_layouts = {
         "illustrated": {
             "footer": [
                 "id",
                 {"type": "field", "field": "owner", "label": "Owned by"},
             ],
             "side": {
                 "elements": [{"type": "image", "field": "picture", "height": "40px"}]
             },
         }
     }

  Option values are grammar-bound; an option on the wrong type, an unknown key, or a value
  outside its grammar is reported as a ``needs.card_layout`` warning and the card is
  skipped, like any other invalid specification. See
  :ref:`the object form <card_layouts_object_form>` for the option table and grammars.

- ✨ The ``cypher``, ``width`` and ``height`` directive options are now
  accepted for `ubCode`_ compatibility (:pr:`1760`)

  :ref:`needlist`, :ref:`needtable`, :ref:`needflow` and :ref:`needsequence` accept these
  ubCode-only options and then ignore them, so that a document authored for ubCode also
  builds with Sphinx-Needs, instead of failing with an ``unknown option`` error.
  Nothing about the build changes: the options never reach a node, the rendered output, or
  the ``needs.json`` file. See :ref:`ubCode compatibility <ubcode_compat_options>` for the
  exact per-directive list.

- ✨ The ``max_items`` option on :ref:`needlist`, :ref:`needtable`, :ref:`needflow` and
  :ref:`needsequence` now limits how many items a view shows (:pr:`1761`)

  The limit is applied after filtering and sorting, so a view keeps the first items it would
  otherwise have rendered; on :ref:`needsequence` it counts messages rather than needs.
  ``:max_items: 0`` means no limit, and a view without the option falls back to the new
  :ref:`needs_views_max_items` configuration, which defaults to ``0`` — so nothing is limited
  until you ask for it, and existing projects render exactly as before. A view that was
  truncated says so, instead of silently dropping needs: it adds a notice to the page and
  emits a ``needs.max_items`` warning, which a project that caps deliberately can silence
  with ``suppress_warnings = ["needs.max_items"]``.

  Previously the option was accepted and ignored for `ubCode`_ compatibility, which was only
  ever in an unreleased state, so no released behaviour changes.
  The stored environment version is bumped for the new directive option, so the first build
  after upgrading re-reads every document.

- 👌 :ref:`needs_string_links` is validated when it is loaded, and no longer fails the build
  (:pr:`1767`)

  A configuration entry used to be looked at only while a need was being rendered, and then
  indexed into blindly. A missing key, a regular expression that does not compile, a template
  that does not parse, or an entry that is not a dictionary each aborted the whole build with
  an uncaught exception naming neither the entry nor a file — and did so even when no need
  used the field the entry names.

  Every entry is now validated once, during configuration. A problem is reported as a new
  ``needs.string_link`` warning naming the entry, and only that entry is skipped, so a
  configuration that used to fail the build now builds and renders everything else. The same
  warning also covers the cases that previously passed in silence — an unknown key inside an
  entry, an ``options`` entry naming a field that is registered nowhere, an empty ``options``
  — none of which skips the entry.

  **If you build with** ``-W``, take this as the general rule: a configuration mistake that
  used to be silent — or to crash — is now a warning, and a warning fails a ``-W`` build. So
  a project whose ``needs_string_links`` contains anything questionable can start failing
  where it passed, even though nothing about it changed. The same goes for the list-field fix
  below, which reaches render-time failures that the meta area used to swallow. Silence the
  configuration warnings with ``suppress_warnings = ["needs.string_link"]``; render-time
  failures keep the existing ``needs.layout`` subtype, so covering both takes
  ``suppress_warnings = ["needs.string_link", "needs.layout"]``.

  Two spellings of ``options`` are now skipped with a warning, and both used to render
  links, so **if your links have disappeared this is the paragraph to read**. A **bare
  string** was accepted before, but with two contradictory meanings: the ``,``/``;``
  splitting silently did not happen, while the per-field test degraded into a substring
  match, so ``options = "myfield"`` also applied to a field named ``my``. A **mapping**
  (``{"myfield": True}``) worked by accident, through iteration over its keys. Write either
  as a list. A list, tuple, set or frozenset of names is accepted, as is an already-compiled
  ``re.Pattern`` for ``regex`` (a *bytes* pattern is not, as it could never match a field value).

- 👌 :ref:`needflow` ``:debug:`` shows the generated diagram source as a code block under the
  plantuml engine too **(changed output)**

  The plantuml engine emitted raw HTML, an unnumbered and unstyled ``<pre>`` block,
  where the graphviz engine emitted a literal block,
  so the same option gave the source line numbers and the theme's code styling
  on one engine only.
  Both now emit a literal block.
  The plantuml source is shown unhighlighted, because Pygments has no PlantUML lexer.

  This is a deliberate change to the rendered page rather than a fix:
  a project that styles or scrapes the debug block sees the new markup.

Deprecations
............

- 🔧 The undocumented ``needtable`` ``:style_col:`` option is deprecated —
  it was declared but never read, so it has never had any effect.
  A document that sets it still builds and now gets a ``deprecated`` warning;
  the line can simply be deleted.

Breaking changes
................

- ‼️ A :ref:`list2need` item written ``()`` gets the same generated ID as one written
  without brackets (:pr:`1790`)

  Writing an empty bracketed group used to suppress the ID of the generated need, which
  sent it down the need directives' own ID generator — a different one, which reads
  :ref:`needs_id_from_title` where list2need's does not, and hashes the content when the
  title is empty. One list could therefore carry two kinds of generated ID at once,
  chosen by two characters of punctuation. The directive now derives every ID itself.

  Under the default configuration the two generators agreed for an item whose title
  carries no options, so almost every project sees no change. **A project that sets**
  ``needs_id_from_title``, **writes** ``()`` **on an item with no title, or writes**
  ``()`` **on an item that also carries an** ``((option="value"))`` **area, gets a
  different ID for those items**, and any ``:need:`` reference to the old ID has to be
  updated. Give such an item an explicit ID — ``* (MY-ID)A title`` — if its ID has to
  stay as it was.

  The third case is the widest of the three, because it needs no configuration: the
  ID list2need derives is the hash of the title *before* the option area is removed
  from it, which is the ID an item without the ``()`` has always been given, while the
  second generator hashed the title after it. So ``* ()A title ((status="open"))``
  moves from ``R_328F3`` to ``R_0FF10`` — the ID ``* A title ((status="open"))``
  already had.

- ‼️ :ref:`needflow` ``:show_link_names:`` takes an optional value, and now wins over
  :ref:`needs_flow_show_links` (:pr:`1782`)

  The option chooses what each connection is labelled with: ``none``, ``outgoing``,
  ``incoming`` or ``type``.
  Written bare it still means ``outgoing``, which is what the flag has always drawn, so
  no existing document changes; the other three values are new.

  ``needs_flow_show_links`` takes the same four values, and ``True``/``False`` keep
  meaning ``outgoing``/``none``.
  Any other non-string value is read for its truth, because that is what a value declared
  a boolean for years actually did — ``1`` still draws labels.

  **A string that is not one of the four values now warns and falls back to** ``none``,
  where it used to be truthy and draw labels.
  That is the one input whose behaviour changes.
  If you build with ``-W``, note that the warning fails the build; silence it with
  ``suppress_warnings = ["needs.config"]`` or, better, write one of the four values.

  The option now overrides the configuration instead of being combined with it.
  A project that turned labels on previously left no way of drawing a single unlabelled
  diagram; ``:show_link_names: none`` is that way.

  Enumerated ``needs_flow_*`` configuration values — ``needs_flow_show_links``,
  :ref:`needs_flow_direction` and :ref:`needs_flow_engine` — are now matched without
  regard to case or surrounding whitespace, exactly as the matching directive options
  always have been.
  A project whose value only differed in capitalisation stops warning and starts being
  honoured.


Internal changes
................

These changes do not affect user-facing behaviour:

- ♻️ :ref:`needflow`'s two engines now share one graph-model pass, with no change to the
  generated diagram source

Bug fixes
.........

- 🐛 An invalid ``predicates`` expression warns instead of ending the build (:pr:`1791`)

  A ``predicates`` match expression on a :ref:`needs_fields` or :ref:`needs_links`
  default that cannot be evaluated — one naming ``section_name`` or ``content``, say,
  neither of which a predicate has access to — used to raise out of the need's creation
  and end the whole build with a traceback and a "please report this to the developers"
  banner. No need was created, no other warning in the project was ever reported, and
  nothing said which document the expression had failed on.

  Such an expression is now reported as a ``needs.config`` warning, located at a need it
  was evaluated against and naming the field, the expression and the underlying error,
  and is then skipped: the remaining predicates are still evaluated, and if none of them
  matches then the plain ``default`` applies, exactly as it does for a predicate that
  simply did not match. A statically malformed ``predicates`` value — the wrong number
  of items in a pair, say — has always been reported this way; only the expression
  itself was left to end the build.

  The warning is deduplicated on its full message, so a single configuration mistake --
  such as the name typo above, which fails identically for every need -- is reported once
  rather than once per need. An expression that fails only for some needs, or for
  different reasons on different needs, is reported once per distinct error.

- 🐛 A need records the line it is actually written on **(changed output)** (:issue:`1349`, :pr:`1789`)

  ``rst_prolog``, ``.. include::`` and :ref:`list2need` each put text into the document
  being parsed, and each one used to shift the ``lineno`` recorded for every need after
  it by the length of that text. The shifts compound, so in a document with a prolog and
  a couple of includes the recorded line was routinely past the end of the file. The
  line is now resolved back to the one the directive stands on — the same line the
  directive's own warnings have always reported.

  **No warning location regresses.** The only warning locations that move are the
  ones this corrects — sites that report at a need's stored line now name the true
  one. Everything anchored through the directive's own location helper, including
  the content a :ref:`need_pre_template` or :ref:`need_post_template` renders, is
  byte-identical to before.

  One thing is deliberately unchanged: ``lineno_content`` is still the parser's own
  counter, because that is what it is used as. (The needs :ref:`list2need` *generates*
  recorded their position inside the generated block when this entry was written;
  :pr:`1790` builds them directly, so they now record the line of their own list item.)

- 🐛 Fix :ref:`needs_variant_data_file` triggering full rebuilds (:issue:`1783`, :pr:`1787`)

  The merged variant data was written back onto the configuration after Sphinx's
  ``config-inited`` checkpoint, so the pickled configuration held the merged map while
  the next build compared it against the unmerged one — a difference Sphinx read as a
  changed ``env`` value, re-reading every document on every incremental build. The
  merge now happens before that checkpoint, so an unchanged file is recognised as
  unchanged and nothing is re-read.

  Editing the file's *contents* is now what triggers the rebuild, because the merged
  map is part of the configuration being compared. The :ref:`variant role
  <role_variant>` previously advised a clean build (``sphinx-build -E``) to pick such an
  edit up; that advice is gone, along with the need for it.

  Projects that set :ref:`needs_variant_data` inline only were never affected and are
  unchanged.

- 🐛 :ref:`needs_string_links` no longer makes a field value disappear when its template fails

  A template that fails at render time — an unknown filter, say — logged a warning and then
  returned nothing at all, and the value vanished from the page rather than merely losing its
  link. It now falls back to the plain text, which is what a non-matching regular expression
  has always done, and the warning says which need it came from.

- 🐛 :ref:`needs_string_links` renders separators between items only **(changed output)**
  (:pr:`1718`)

  In a need's meta area, the separator condition counted the *characters* of the value instead
  of its items, so every item got a trailing ``;`` — and a single-character value got no
  separator at all. N items now produce N-1 separators, exactly as :ref:`needtable` cells have
  always done. Fields not named in any ``options`` are unaffected.
  The one-line fix landed in :pr:`1718`; this release also pins the rule with regression
  tests on both surfaces.

- 🐛 :ref:`needs_string_links` applies to list fields in the meta area **(changed output)**

  A field holding a list (``tags``, or any array field) was linked element by element in a
  :ref:`needtable` but rendered as plain text in the need itself. Both surfaces now link the
  elements, so the same field no longer renders differently depending on where you look at it.
  Empty elements are left alone on both surfaces, rather than linked to the bare url.

  One consequence is worth calling out for ``-W`` builds: a template that fails at render
  time on a **list** field is now reported (as a ``needs.layout`` warning, the subtype every
  render-time failure uses), where the meta area previously failed silently. A project whose
  list-field template is broken and which has no :ref:`needtable` rendering that field emitted
  no warning at all before.

- 🐛 :ref:`needs_string_links` drops items that are empty once stripped, so ``AB-1, , AB-2``
  is two items rather than three with an empty one in the middle.

- 🐛 :ref:`needflow` no longer fails the build when a need type has no ``color`` (or an
  empty one) and the diagram shows a legend (:issue:`1664`).

  ``color`` is optional in :ref:`needs_types`, but both engines read it unguarded while
  building the legend, so ``:show_legend:`` ended the build with ``KeyError: 'color'``.
  Such a type keeps its legend row, with an empty color swatch; a type whose ``color`` is
  set to an empty string no longer emits an empty swatch value either.

- 🐛 :ref:`needflow` needs whose ids differ only in punctuation are no longer drawn as a
  single node by the plantuml engine.

  PlantUML entity names cannot contain punctuation, so ids such as ``R-1`` and ``R=1`` both
  became ``R_1`` and silently collapsed into one node, taking their edges with them.
  Entity names are now assigned per diagram, so that they stay unique; the names shown by
  ``:debug:`` therefore change for such ids. :ref:`needuml` entity names are unchanged.

- 🐛 :ref:`needflow` ``:border_color:`` accepts a value written with a leading ``#``.

  ``#00FF00`` previously reached graphviz as ``##00FF00`` and PlantUML as ``line:#00FF00``,
  which PlantUML rejects outright. Both engines now normalise the value and add the prefix
  their own syntax needs. Relatedly, a variant expression that matches nothing now means
  "no border color" under graphviz, instead of the literal color ``#None``.

- 🐛 :ref:`needflow` ``:highlight:`` filters that consult ``needs`` now also work for a
  need with parts or child needs.

  The graphviz engine draws such a need as a subgraph, and that path evaluated the filter
  without the needs list, so the same expression could behave differently -- or fail the
  build -- depending on whether a need happened to have children.

- 🐛 A graphviz :ref:`needflow` image without an ``:alt:`` option now gets
  ``alt="needflow graphviz diagram"``.

  The intended default was unreachable, so every such image was published with an empty
  ``alt`` attribute. Writing ``:alt:`` with no value still gives an empty ``alt``, for a
  diagram that is purely decorative.
  The stored environment version is bumped, because the option is recorded differently
  when it is not given, so the first build after upgrading re-reads every document.

- 🐛 The :ref:`needflow` warning for an unknown ``:config:`` name now names
  :ref:`needs_flow_configs`, which was misspelled as ``need_flows_configs``.

- 🐛 The :ref:`needflow` warning for an unknown ``:link_types:`` value now carries the
  source location of the directive under the graphviz engine, as it already did under
  plantuml.

- 🐛 A wrapped :ref:`needflow` graphviz label no longer breaks an HTML entity in two.

  A need title is wrapped to the label width and escaped for graphviz's HTML-like labels,
  but the escaping ran first,
  so the wrapper counted the characters of an entity and could break inside one:
  a title holding a quote wrapped to ``&quo<br/>t;``,
  which graphviz refuses to render, ending the build with ``not well-formed (invalid token)``.
  Wrapping now happens first,
  which also makes the wrap width count what the reader sees rather than what the escaper wrote.

- 🐛 A :ref:`needs_graphviz_styles` element type holding something other than a mapping of
  attributes is now reported and ignored.

  Such a value travelled unchecked into the emitter,
  where ``'str' object has no attribute 'items'`` ended the whole build with a traceback
  instead of a message.
  It is now reported as a ``needs.needflow`` warning naming the config,
  and the diagram is drawn without the offending style.

- 🐛 An unknown :ref:`needs_flow_engine` value is now reported,
  and the default engine draws the diagram.

  The value was checked with a bare ``assert``,
  which ends the build with a traceback rather than a message —
  and which ``python -O`` strips altogether,
  leaving the unknown name to fail somewhere further downstream.
  It is now a ``needs.config`` warning, said once for the project.

- 🐛 :ref:`needflow` naming several graphviz ``:config:`` styles no longer leaks the merged
  style into the diagrams after it.

  The merge took the first style's attributes by reference
  and then updated that same dictionary with the second style's,
  rewriting the configured (and built-in) styles in place:
  every later diagram naming the first style inherited the second one's attributes,
  for the rest of the build.
  A page therefore rendered differently depending on which diagrams came before it.

- 🐛 ``c.this_doc()`` now works in :ref:`needpie`, :ref:`needbar` and the
  :ref:`need_count` role (:issue:`1449`)

  These evaluate their filters themselves, and did not pass on the document the
  directive or role was written in, so ``c.this_doc()`` ended in a
  ``this_doc can not be used in this context`` warning and counted nothing. They now
  resolve it against their own document, as :ref:`needtable`, :ref:`needlist` and the
  other directives whose ``:filter:`` runs through ``process_filters`` already did.

- 🐛 ``c.this_doc()`` now also works in :ref:`needsequence` ``:filter:``,
  :ref:`needflow` ``:highlight:`` and :ref:`needgantt` ``:milestone_filter:``

  These three options are evaluated with ``filter_single_need``, which *raises* on an
  invalid filter, and none of the four call sites caught it — so ``c.this_doc()`` here
  ended the build with ``this_doc can not be used in this context`` rather than merely
  warning. Each now resolves the filter against the document its own directive is
  written in, continuing the coverage that the entry above began.

  Filters configured in **conf.py**, such as :ref:`needs_constraints` and
  :ref:`needs_warnings`, remain uncovered: they belong to the project rather than to any
  document, so there is no origin document to resolve ``c.this_doc()`` against.

- 🐛 :ref:`needpie` and :ref:`needbar` images are now byte-identical between builds of
  unchanged sources.

  Matplotlib writes the wall clock time into every SVG and PDF it produces, and — with
  no hash salt configured — derives an SVG's internal element ids from a random
  ``uuid4``, so two builds of the same chart never agreed byte for byte. The date is now
  left out of both formats, and the ids are salted with the chart's own file name, which
  is already derived from the directive's target id. This covers every image the
  directives write: SVG for the HTML builders, PDF for the LaTeX builder, and PNG, which
  already carried no timestamp. Nothing about the rendered chart changes.

- 🐛 :ref:`needbar` no longer fails the build when ``:ylabels: FROM_DATA`` is given on
  its own.

  The default xlabels — ``1``, ``2``, … one per column — were derived before the ylabels
  column had been taken out of the content, so there was always one too many of them and
  the build ended with ``length of xlabels: N+1 is not equal with sum of columns: N``.
  Grids that give both label options, or only ``:xlabels: FROM_DATA``, are unaffected.

- 🐛 A :ref:`needpie` with a title now uses it as the image's ``alt`` text, as
  :ref:`needbar` already did.

  Until now every pie was published with the ``alt`` docutils falls back to — the
  image's own file URI — which tells a screen reader nothing. A pie without a title
  keeps that fallback.

- 🐛 A :ref:`needpie` whose values are all zero no longer writes an unreferenced image
  file.

  Such a pie is replaced by the "No needs passed the filters" paragraph, but the chart
  had already been rendered into ``_images/``, where it then stayed, referenced by
  nothing.

- 🐛 :ref:`needreport` reports a template it cannot render, instead of ending the build

  A template with a Jinja syntax error — or one that merely applies a filter to a variable
  that does not exist, which is what the stale example in these docs did — raised out of
  the directive and took the whole build down with it. That is the failure mode
  :pr:`1105` set out to remove, and the missing-file case has warned rather than aborted
  ever since; the render case now does too, as a ``needs.needreport`` warning naming the
  template and repeating the engine's own explanation. The directive then contributes
  nothing to the page, exactly as it already did for a template that is missing.

  Two smaller diagnostics come with it. A :ref:`needs_render_context` entry that takes
  over one of the reserved context names — ``types``, ``links``, ``options`` or ``usage``
  — is now reported; which value wins is deliberately unchanged, since these have been
  silently overridable for years, and only ``report_directive`` is meant to be set this
  way. The collision is a property of the configuration rather than of any one directive,
  so it is reported once per build. And when :ref:`needs_report_template` holds a path
  that is absolute in the POSIX sense, the "could not load" warning explains why it names
  a path nobody wrote down: the value is always resolved relative to the source
  directory, so such a path is appended to it rather than read from where it points.
  A Windows drive-letter path is not relative, so it is used as it stands.

  One consequence is worth calling out for ``-W`` builds: a project that overrides one of
  those four reserved names renders exactly as it did before, but now emits a warning
  where it emitted none, so a green build turns red until the entry is removed or the
  warning is suppressed.

- 🐛 :ref:`needreport` renders without an extension providing ``dropdown``
  (:issue:`899`)

  Each section of the default template is wrapped in a ``dropdown`` directive, which
  neither Sphinx nor Sphinx-Needs provides. A project without an extension supplying one
  got a docutils error per section — at line numbers belonging to the template rather
  than to the document, so pointing at innocent lines — and, because Sphinx strips
  ``system_message`` nodes, the report then vanished from the page altogether: an empty
  section, four errors on the console, and a build that still exited ``0`` unless ``-W``
  was in use.

  When nothing provides ``dropdown``, the report is now rendered with ``admonition``
  instead, and one ``needs.needreport`` warning names both remedies. Projects that do
  load such an extension are unaffected: the directive is looked up in the registry, so
  a provider is used exactly as before and nothing is warned about. Nor is an explicit
  choice ever second-guessed — ``needs_render_context = {"report_directive": "dropdown"}``
  is honoured as written, provider or not.

  The substitution is decided on the rendered report and adopted only when it changes it,
  so a project with a template of its own gains neither the substitution nor the warning
  unless it was actually rendering a ``dropdown``. A template that never produces one —
  because it writes its own directive, or shadows ``report_directive`` with a
  ``{% set %}`` — is left exactly as it is, and so is one with ``.. dropdown::``
  hardcoded in it, which re-rendering cannot reach. If the substituted render fails where
  the default one succeeded, the default is kept and nothing is reported.

  The decision is a textual scan of the rendered report, so a template that merely shows
  ``.. dropdown::`` as example markup while producing it through ``report_directive`` is
  treated as though it used it.

- 🐛 :ref:`needgantt` draws each task once, in its type color **(changed output)**
  (:pr:`1778`)

  Tasks are declared as ``[<title>] as [<id>]``, which binds every later ``[...]``
  reference to the *id*, but the completion and color lines addressed tasks by their
  *title*. PlantUML does not reject an unbound reference — it silently declares a second,
  zero length task of that name — so every need carrying a type color or a completion
  value was drawn twice, which, since :ref:`needs_types` entries carry a color by default,
  is every need in almost every chart. The color and the completion landed on the phantom
  bar, too, leaving the real one in PlantUML's default grey: a three need chart rendered
  as six bars, three of them grey and full length, three of them zero length and correctly
  colored. Both lines now address the task by its id, so a chart of N needs draws N bars,
  colored and shaded as configured.

- 🐛 :ref:`needgantt_start_date` names the month it was given, and a December date no
  longer ends the build **(changed output)** (:pr:`1778`)

  The date was reformatted through a month name table indexed with the 1-based month
  number, so the chart started one month later than asked for — ``2020-03-25`` became
  ``the 25th of April 2020`` — and any December date raised
  ``IndexError: list index out of range``, aborting the build. The generated statement is
  now the ISO date, which PlantUML also accepts (``Project starts 2020-03-25``) and which
  renders the identical chart, and which cannot mis-suffix a date either: ``2020-01-01``
  used to be written ``the 01th of February 2020``.

Documentation
.............

- 📚 :ref:`needgantt` no longer claims that task elements are linked to their related
  need when PlantUML's output format is ``svg`` (:pr:`1778`)

  No such link has ever been generated; the only link a chart produces is its caption,
  which points at the generated image file.

- 📚 The :ref:`needpie` and :ref:`needbar` pages are corrected against what the two
  directives actually do.

  Both claimed that several image files are written per chart, where exactly one is,
  and both called a literal content value a "float/int", where only a non-negative
  integer is read as one. The pages now also say what an invalid value really does —
  a label, ``:explode:`` or grid-shape mismatch, an unknown color and an unknown style
  all end the build — and that the rotation options take non-negative integers, that a
  filter containing a comma needs a custom ``:separator:``, and that ``:colors:``
  shorter than the data is extended with the default colors rather than repeated.
  ``needpie`` gains the missing ``:filter_warning:`` section and states that content
  and ``:filter-func:`` are alternatives; ``needbar`` states that it takes no filter
  options at all.

- 📚 :ref:`needs_string_links` documents the behaviour it always had: the ``,``/``;`` splitting
  and its lack of an escape, that the first entry naming a field wins with no fallthrough, that
  the pattern is searched rather than anchored, that :ref:`needs_render_context` shadows
  same-named capture groups, and that the templates are rendered with MiniJinja rather than
  Jinja2.

- 📚 The :ref:`needreport` and :ref:`needs_report_template` pages are corrected against
  what the directive actually does.

  The "default template" the configuration page printed had drifted so far from the
  packaged one that copying it — the customisation route both pages recommend — ends the
  build, because it reads two context variables, ``fields`` and ``json_exclude_fields``,
  that have never existed. The page now includes the packaged template from the source
  tree, so the two cannot diverge again, and the context is described as it is: the key is
  ``options``, ``report_directive`` is listed, and every number in ``usage`` is called out
  as permanently ``0`` — real counts come from the :ref:`need_count` role that the
  template emits, and those count need parts and :ref:`needs_external_needs` alike.

  The ``:template:`` option, until now documented nowhere, gains a section of its own and
  the three-level precedence it takes part in is written down. ``needs_report_template``
  is described as resolved relative to the source directory rather than "must be an
  absolute path"; the ``dropdown`` prerequisite and the ``report_directive`` escape hatch
  now also appear on the configuration page; and an ``.rst`` template kept inside the
  source directory is noted as being built as a document of its own, with the
  ``exclude_patterns`` entry that avoids it.

- 📚 The :ref:`list2need` page is corrected against what the directive actually does
  (:pr:`1788`)

  A new :ref:`Need IDs <list2need_ids>` section replaces the claim that an ID is captured
  by "the same mechanism as :ref:`need_part`". It is not: the bracketed group is searched
  for anywhere in the line, runs greedily from the first ``(`` to the last ``)``, and
  accepts a far wider character class — so a title carrying a second parenthetical, as in
  ``(REQ-1) The system (as defined) shall work``, yields an ID that
  :ref:`needs_id_regex` then refuses, and a title with a parenthetical but no leading ID
  has it taken as the ID and deleted from the title. The section also writes down the
  generated-ID formula — the need type's prefix followed by the ``SHA1`` of the title,
  cut to :ref:`needs_id_length` — and the consequence that follows from the document not
  being part of the hash input: the same title at the same level in two documents produces
  the same ID, and the second need is dropped with a duplicate-ID warning.

  The list-structure rules are stated rather than left to be discovered: the indentation
  must be a multiple of two spaces and one level is always exactly two, tabs are expanded
  before the directive sees them and so cannot be used, and a continuation line that starts
  in the first column loses its first word. The :ref:`list2need_meta_data` section replaces
  "the position of the option-string inside the line is not important" with what the
  regular expression does — only the **first** ``((...))`` region is read, it runs greedily
  from the first ``((`` to the last ``))``, so text between two regions is deleted, and an
  unquoted value such as ``((status=open))`` is dropped in silence.

  The "List with need-ids" example built a need titled ``(FEATURE``, because the default
  ``.`` delimiter splits ``(FEATURE.3)`` before the ID is read; it now uses an ID without a
  dot, and says why.

- 📚 ``docs/ubproject.toml``, the `ubCode`_ configuration of this documentation, is brought
  up to date with current ubCode releases

  It now mirrors the parts of ``conf.py`` that ubCode also understands (the ``|br|``
  substitution, the ``:pr:`` / ``:issue:`` roles and the intersphinx projects), and drops
  five ``extend_directives`` entries for directives that ubCode now supports natively.
  Sphinx is unaffected: ``needs_from_toml`` reads only the ``[needs]`` table, which is
  unchanged.

.. _`release:8.3.1`:

8.3.1
-----

:Released: 11.08.2026
:Full Changelog: `v8.3.0...v8.3.1 <https://github.com/useblocks/sphinx-needs/compare/8.3.0...8.3.1>`__

This is a patch release with a PlantUML bug fix and a documentation
restructuring.

Bug fixes
.........

- 🐛 Generated PlantUML diagrams (:ref:`needuml`, :ref:`needarch`,
  :ref:`needflow`, :ref:`needsequence`, :ref:`needgantt`) now derive PlantUML's
  working directory from the *physical* path of the source document instead of
  its logical docname (:issue:`1749`).

  Relative ``!include`` paths therefore also resolve for documents whose source
  file does not live under ``srcdir`` — e.g. documents contributed by
  `sphinx-mounts <https://github.com/useblocks/sphinx-mounts>`__ — which
  previously failed with a misleading
  ``WARNING: plantuml command '...' cannot be run``.
  Ordinary documents keep the exact working directory they had before.

Documentation
.............

- 📚 The documentation now uses the shared
  `sphinx-syntax-example <https://github.com/sphinx-extensions2/sphinx-syntax-example>`__
  ``syntax-example`` directive, in place of the bespoke ``need-example`` directive
  that was defined in ``docs/conf.py``.
  Consequently, the ``docs`` extra now requires Python >= 3.11.

.. _`release:8.3.0`:

8.3.0
-----

:Released: 08.07.2026
:Full Changelog: `v8.2.0...v8.3.0 <https://github.com/useblocks/sphinx-needs/compare/8.2.0...8.3.0>`__

Improvements
............

- ✨ :ref:`needs_role_need_template` is now rendered with
  `Jinja <https://jinja.palletsprojects.com/>`_ instead of Python's
  ``str.format`` (:issue:`1697`, :pr:`1698`)

  Jinja filters and control structures such as ``{% if %}`` are now supported,
  and the additional variables ``id_complete``, ``id_parent``, ``id_part``,
  ``is_need`` and ``is_part`` are available (also via a ``need`` object, e.g.
  ``{{ need.type }}``). The inline role variant ``:need:`[[...]] <ID>``` is
  likewise rendered as Jinja.

  .. deprecated:: 8.3.0

     The old ``str.format`` syntax (``{field}`` placeholders) is deprecated.
     Templates using it are still rendered with ``str.format`` and emit a
     ``needs.deprecated`` warning; migrate ``{field}`` to ``{{ field }}`` (e.g.
     ``"{title} ({id})"`` → ``"{{ title }} ({{ id }})"``). Support for the old
     syntax will be removed in a future release.

.. _`release:8.2.0`:

8.2.0
-----

:Released: 01.07.2026
:Full Changelog: `v8.1.1...v8.2.0 <https://github.com/useblocks/sphinx-needs/compare/8.1.1...8.2.0>`__

This release is all about **building one documentation source for many
product variants**. If you maintain docs that differ by architecture, build
flavour, feature flags or customer edition, the new variant-data tooling lets
you describe those parameters once and let Sphinx-Needs do the branching — in
filters, in need fields, in prose, and in whole sections. The other headline is
``network_back`` schema validation, which finally lets you express link-coverage
rules from the side of the relationship where they actually make sense.

Variant data: describe your build once, reuse it everywhere
...........................................................

The centrepiece of 8.2.0 is :ref:`needs_variant_data` — a structured,
namespaced replacement for the old flat ``needs_filter_data``. You define your
variant parameters as ordinary (nestable) data and read them back through a
clean ``var`` namespace:

.. code-block:: python

   # conf.py
   needs_variant_data = {
       "cpu": "arm",
       "debug": True,
       "build": {"optimization": 2, "features": ["feature_a", "feature_b"]},
   }

Once configured, the same ``var`` data is available in four complementary ways,
so you can pick the right tool for each spot in your docs:

- **In filters** — ``var.build.debug`` reads far more naturally than the old
  bracket syntax, and nested data avoids clashing with your need field names:

  .. code-block:: rst

     .. needtable::
        :filter: var.cpu == "arm" and var.build.debug == True

- **In need field values** — inject a variant value straight into a field with
  the new :ref:`\<{ ... }> syntax <needs_variant_data_references>` (for any
  field flagged ``parse_variants``):

  .. code-block:: rst

     .. req:: Example
        :id: VD_001
        :arch: <{ var.cpu }>

- **In prose** — the new :ref:`variant role <role_variant>` drops a resolved
  value straight into your text, rendering the configured ``cpu`` value as
  ``arm``.

- **In whole blocks** — the new :ref:`if directive <if>` includes or excludes
  entire sections (needs and all) at parse time, based on a ``var`` expression:

  .. code-block:: rst

     .. if:: var.cpu == "arm"

        This section — and every need inside it — is only built for ARM.

Variant data can also be loaded from JSON via :ref:`needs_variant_data_file`
and swapped per build with ``sphinx-build -D needs_variant_data_file=...``,
making it easy to generate variant-specific outputs from a single source tree
(:pr:`1715`, :pr:`1716`, :pr:`1721`, :pr:`1737`).

Improvements
............

- ✨ Add a ``network_back`` schema-validation key, the sibling of ``network``,
  that validates a need's **incoming** links instead of its outgoing ones. This
  lets you state a rule from the target's point of view — for example *"every
  requirement must be covered by at least one test"* — once, on the requirement,
  instead of repeating it on every test. It reuses the familiar ``items`` /
  ``contains`` / ``minContains`` / ``maxContains`` structure and can be freely
  mixed and nested with ``network`` (see :ref:`network_back_validation`)
  (:pr:`1731`)

- 👌 Allow link fields in :ref:`needservice` directive options, so needs
  created via a custom service can declare links to other needs (:pr:`1632`).
  Thanks to `@filipepcampos <https://github.com/filipepcampos>`__

- 👌 Honor ``-D`` command-line overrides when loading needs from a TOML file,
  so per-build configuration works as expected (:pr:`1717`)

- 👌 Include the JSON location (path) in ``$ref`` resolution error messages,
  making schema-configuration mistakes much easier to track down (:pr:`1736`)

- 👌 Track JSON files imported via :ref:`needimport` as build dependencies, so
  editing an imported file triggers a rebuild (:pr:`1730`). Thanks to
  `@yhontyk <https://github.com/yhontyk>`__

- 🔧 Add a root ``context7.json`` configuration file so AI assistants using
  Context7 can discover the live Sphinx-Needs documentation and use the
  project-specific reference instead of stale training data (:issue:`1719`)

Deprecations
............

- ⚠️ Deprecate :ref:`needs_filter_data` in favour of the new, structured
  :ref:`needs_variant_data`. It keeps working for now but emits a warning; the
  flat data it provides is injected at the filter root and can collide with need
  field names, which the namespaced ``var`` data avoids (:pr:`1715`)

Breaking changes
................

- ‼️ Remove the discontinued **Open-Needs** service (:pr:`1732`)

  The Open-Needs project is discontinued and ``open-needs.org`` no longer
  resolves, so the ``open-needs`` service has been removed. The
  ``sphinx_needs.services.open_needs.OpenNeedsService`` import and the
  ``params``, ``prefix`` and ``url_postfix`` extra fields that the service
  registered are no longer available.

Bug fixes
.........

- 🐛 Fix ``needpie`` raising ``All wedge sizes are zero`` on matplotlib 3.11+
  when a pie has no data (e.g. zero matching needs); an empty pie with its
  legend is now rendered instead (:issue:`1727`)

- 🐛 Sort need link and backlink lists in ``needs.json`` and HTML output using
  natural, case-insensitive ordering (e.g. ``REQ_2`` < ``REQ_9`` < ``REQ_10``)
  and collapse duplicate entries, so build outputs are reproducible regardless
  of need load order (e.g. when using :ref:`needs_external_needs`)
  (:issue:`1371`)

- 🐛 Fix parent-child relationship of newly created nodes for needs. This
  fixes interoperability with Sphinx extensions that look up source lines,
  like sphinxcontrib-spelling (:issue:`1564`). Thanks to
  `@tim-nordell-nimbelink <https://github.com/tim-nordell-nimbelink>`__

.. _`release:8.1.1`:

8.1.1
-----

:Released: 20.05.2026
:Full Changelog: `v8.1.0...v8.1.1 <https://github.com/useblocks/sphinx-needs/compare/8.1.0...6d0c7c071db3ecec49580dccbaece18d56624301>`__

This is a patch release with bug fixes and a minor performance improvement.

Performance
...........

- ⚡️ Add ``NeedItem.is_in_document()`` (:pr:`1709`)

  Replace direct ``need["docname"] == docname`` comparisons with a method on
  ``NeedItem`` and ``NeedPartItem``, encapsulating the document membership
  logic behind a single access point. Speeds up document purges on projects
  with many needs.

Bug fixes
.........

- 🐛 Fix ``needs_schema_definitions`` triggering full rebuilds (:issue:`1710`, :pr:`1712`).
  ``resolve_schemas_config`` mutated the schemas dict in place after Sphinx's
  ``config-inited`` checkpoint, so the pickled config diverged from the config
  loaded on the next build — causing Sphinx to detect a spurious change and
  rebuild every document on every incremental run. The resolved schemas are
  now stored on the env via ``SphinxNeedsData`` accessors, leaving the config
  object byte-equal across builds.

- 🐛 Fix Docker build by switching PlantUML source to GitHub releases (:pr:`1708`).
  The Dockerfile hardcoded a Sourceforge mirror that became unreachable,
  breaking the ``Docker-Image`` workflow. The download URL now points at the
  official ``github.com/plantuml/plantuml/releases/latest/download/plantuml.jar``
  endpoint.

.. _`release:8.1.0`:

8.1.0
-----

:Released: 20.05.2026
:Full Changelog: `v8.0.0...v8.1.0 <https://github.com/useblocks/sphinx-needs/compare/8.0.0...8.1.0>`__

This release focuses on **filter performance improvements** and bug fixes.

Performance
...........

- ⚡️ Short-circuit simple filter expressions to avoid ``eval()`` overhead (:pr:`1677`)

  Common filter patterns (e.g. ``id == "REQ_001"``, ``type == "spec"``) are now
  matched and evaluated directly without invoking Python's ``eval()``, significantly
  reducing filtering time for large need sets.

- ⚡️ Add ``NeedItem.filter_context()`` to avoid costly ``{**need}`` unpacking (:pr:`1706`)

  Filter evaluation no longer creates a full dictionary copy of each need on every
  filter call, reducing memory allocations and improving throughput.

- ⚡️ Cache ``NeedLink`` filter string (:pr:`1705`)

  Pre-compute and store the filter string on ``NeedLink`` construction, avoiding
  repeated string formatting on every access through ``NeedItem.__getitem__``.

Bug fixes
.........

- 🐛 Fix ``needflow`` rendering very dark / black nodes when a need type has no
  ``color`` set in ``needs_types`` (:issue:`1664`, :pr:`1702`).
  Previously a hard-coded ``#000000`` fallback was used as the fill color, which
  produced unreadable nodes — especially under browser dark mode.
  When no color is configured, no color is emitted and the diagram engine's
  default node color is used.

  .. note::

     This is a minor behavior change for users with ``needs_types`` entries
     that omit the ``color`` key: diagrams (``needflow``, ``needuml``,
     ``needgantt``) that previously rendered such nodes as solid black will
     now render them with the diagram engine's default node color (typically
     light). To preserve the old appearance, set ``"color": "#000000"``
     explicitly on the affected ``needs_types`` entry.

- 🐛 Fix ``:need:`` role in section headings by registering ``NeedRef`` node
  with Sphinx's LaTeX builder (:pr:`1700`).

.. _`release:8.0.0`:

8.0.0
-----

:Released: 19.03.2026
:Full Changelog: `v7.0.0...v8.0.0 <https://github.com/useblocks/sphinx-needs/compare/7.0.0...8.0.0>`__

This release introduces **conditional link assessment** — the ability to attach
:ref:`filter_string` conditions to links that are checked against the target need at build time.
It also overhauls the internal link representation and fixes ``links_from_content`` to
use the parsed doctree instead of fragile regex matching.

Conditional link assessment
...........................

A major motivation for requirements-management tooling is ensuring traceability —
not just *that* two needs are linked, but that the link is **valid in context**.
For example, a specification should only link to requirements that are in an
``"open"`` or ``"approved"`` state, or a test should only reference an implementation
at a compatible version.

Sphinx-Needs now supports this via **inline conditions** on link references
(see :ref:`need_conditional_links`).
Append a :ref:`filter_string` in square brackets after the target ID:

.. code-block:: rst

   .. spec:: My Specification
      :links: REQ_001[status=="open"], REQ_002[version>=3]

Each condition is evaluated against the **target** need's fields.
If a condition evaluates to ``False``, a ``needs.link_condition_failed`` warning is emitted;
if the condition syntax is invalid, a ``needs.link_condition_invalid`` warning is emitted.
Links without conditions continue to work exactly as before.

The condition is a standard :ref:`filter_string` expression, so you can use any Python-style
comparison operators (``==``, ``!=``, ``>``, ``<``, ``>=``, ``<=``), membership checks
(``in``, ``not in``), boolean connectives (``and``, ``or``, ``not``), and built-in helpers
like ``search()``.

This means conditions already work with **numeric fields** such as ``integer`` or ``number``
(decimal) types. For example, if you define a ``version`` field:

.. code-block:: toml

   [needs.fields.version]
   schema.type = "integer"
   nullable = false

You can then enforce version constraints on links:

.. code-block:: rst

   .. spec:: My Specification
      :links: REQ_001[version>=2]

When the condition contains square brackets (e.g. for list indexing), use multiple opening
brackets — the parser matches N opening ``[`` with N closing ``]``:
``REQ_001[[tags[0]=="important"]]``.

- ✨ Add conditional need link assessment (:pr:`1675`)
- ♻️ Add ``_split_link_list`` parser with condition syntax support (:pr:`1674`)
- 👌 Parse link conditions from imported and external needs (:pr:`1680`)
- 👌 Add :ref:`needs_json_include_link_conditions` config option (:pr:`1681`)

  Controls whether conditions are included in ``needs.json`` output (default: ``True``).
  Backlink fields are never affected.

- 👌 Add ``parse_conditions`` configuration for link types (:pr:`1684`)

  Per-link-type control over whether ``[condition]`` brackets are parsed.
  Set ``parse_conditions = false`` on a link type to treat brackets as literal ID text.

  .. code-block:: toml

     [needs.links.raw_links]
     parse_conditions = false

.. note::

   **Potential future directions**:

   - **Hash-based checks**: combined with a ``hash`` field and a dynamic function that
     computes a content hash, conditions like ``REQ_001[hash=="abc123"]`` could detect
     when a linked need's content has changed since the link was authored.
   - **Semantic version comparisons**: a dedicated semver field type would enable
     conditions like ``REQ_001[version~=">=1.2.0"]`` with proper semver semantics.
   - **Terse constraint syntax**: a more compact notation (e.g. ``REQ_001[s=open,v>=2]``
     with field shorthands) is under consideration for common cases, but would
     complement — not replace — the current filter-string syntax.

``links_from_content`` rewrite
..............................

The ``links_from_content`` dynamic function previously used a regex to
extract ``:need:`ID``` references from raw RST source text.
This was fragile and could not handle custom titles (e.g. ``:need:`My Title <REQ_001>```),
nested content, or other edge cases.

It now walks the **parsed doctree** for the source need, collecting ``NeedRef`` nodes
directly. This is more robust and correctly handles all role syntax variants.

**Limitations**: ``links_from_content`` requires a stored doctree node.
It will emit a warning and return an empty list for:

- **External needs** (loaded via ``needimport`` / ``needs_external_needs``) — they have no doctree.
- **Need parts** — not supported; a warning is emitted.

- ♻️ Fix ``links_from_content`` to use parsed doctree nodes instead of regex (:pr:`1685`)

Breaking changes
................

- ‼️ ``ENV_DATA_VERSION`` bumped to 4 (:pr:`1683`)

  The internal format for storing link data in the Sphinx build environment has changed
  (links are now stored as structured ``NeedLink`` objects instead of plain strings).
  **Incremental builds from a previous version will trigger a full rebuild automatically.**

- ‼️ ``need["links"]`` (and other link fields) now returns a fresh ``list[str]`` copy
  rather than a reference to the internal storage (:pr:`1670`)

  Previously, code like ``need["links"].append("NEW_ID")`` would mutate the internal list.
  This now **silently has no effect** — the returned list is a projection from the internal
  ``NeedLink`` representation. This should only affect exotic use cases such as dynamic
  functions or custom extensions that mutate link lists via ``__getitem__`` access.
  Use the ``NeedItem`` API (e.g. ``get_links(as_str=False)``) for direct access to the
  internal ``NeedLink`` objects.

Internal changes
................

These changes do not affect user-facing behaviour but improve link handling internals:

- ♻️ Introduce ``NeedLink`` structured internal representation for links (:pr:`1670`)
- ♻️ Store ``NeedLink`` instead of ``str`` in ``LinksLiteralValue`` and ``LinksFunctionArray`` (:pr:`1673`)
- 🔧 Use ``NeedLink`` directly in ``update_back_links`` function (:pr:`1672`)
- 🔧 Store ``NeedPartData.backlinks`` as ``NeedLink`` instead of ``str`` (:pr:`1679`)
- 🔧 Use ``get_links(as_str=False)`` in needextend to avoid round-trip serialization (:pr:`1678`)
- ♻️ Store ``NeedLink`` on ``NeedRef`` node at parse time instead of re-parsing later (:pr:`1682`)
- 🧪 Add tests for variants in links (:pr:`1669`)

Bug fixes
.........

- 🐛 Fix linkcheck CI job warnings (:pr:`1667`)

Documentation
.............

- 📚 Add sphinx-ai-index to Sphinx docs builder (:pr:`1671`)

.. _`release:7.0.0`:

7.0.0
-----

:Released: 24.02.2026
:Full Changelog: `v6.3.0...v7.0.0 <https://github.com/useblocks/sphinx-needs/compare/6.3.0...7.0.0>`__

This is a major release that consolidates field, link, and default configuration
into a single, composable schema system — inspired by
`SysML2 <https://github.com/Systems-Modeling/SysML-v2-Release>`__.
See the `extensible schema proposal <https://github.com/useblocks/sphinx-needs/discussions/1646>`__
for the full design rationale.

This release completes the first two phases of the proposal:
migrating fields (``needs_extra_options`` → :ref:`needs_fields`) and
links (``needs_extra_links`` → :ref:`needs_links`).
The next potential phase is **per-type schemas with type inheritance**,
allowing individual need types to specialize fields and links
(see `discussion comment <https://github.com/useblocks/sphinx-needs/discussions/1646#discussioncomment-15788244>`__
for the implementation plan).

All deprecated configuration options continue to work in this release but emit warnings.
We recommend migrating to the new options as soon as possible;
deprecated options will be removed in a future major release.

Consolidated field & link configuration
........................................

The core theme of this release is moving from many scattered configuration options
to a **unified per-field / per-link definition**.
This makes the configuration more explicit, easier to understand, and
lays the groundwork for future per-type schemas.

- ✨ Add :ref:`needs_fields` configuration, deprecate ``needs_extra_options`` (:pr:`1611`)

  The new :ref:`needs_fields` is a **dictionary** mapping field names to their full configuration.
  It replaces the flat list ``needs_extra_options`` and also allows **specializing core fields**
  (e.g. ``status``, ``tags``) by narrowing their type constraints
  (following the `Liskov substitution principle <https://en.wikipedia.org/wiki/Liskov_substitution_principle>`__).

  .. code-block:: toml
     :caption: Before (deprecated)

     needs_extra_options = ["priority", "verified"]

  .. code-block:: toml
     :caption: After

     [needs.fields.priority]
     description = "Priority level"
     schema.type = "integer"
     schema.minimum = 1
     schema.maximum = 5

     [needs.fields.verified]
     schema.type = "boolean"

- ⚠️ Migrate ``needs_extra_links`` to :ref:`needs_links` (:pr:`1649`)

  The new :ref:`needs_links` uses the same dict-based pattern as :ref:`needs_fields`,
  replacing the list-based ``needs_extra_links``.
  The redundant ``option`` key is no longer needed.

  .. code-block:: toml
     :caption: Before (deprecated)

     [[needs.extra_links]]
     option = "blocks"
     incoming = "is blocked by"

  .. code-block:: toml
     :caption: After

     [needs.links.blocks]
     incoming = "is blocked by"

- ✨ Add ``default`` and ``predicates`` keys to :ref:`needs_fields` and :ref:`needs_links`,
  deprecate ``needs_global_options`` (:pr:`1612`)

  Field defaults and conditional (predicate-based) defaults can now be set
  **directly on each field or link**, replacing the separate ``needs_global_options`` configuration.

  .. code-block:: toml
     :caption: Before (deprecated)

     [needs.global_options.status]
     default = "draft"
     predicates = [['status == "open"', "active"]]

  .. code-block:: toml
     :caption: After

     [needs.fields.status]
     default = "draft"
     predicates = [['status == "open"', "active"]]

- ✨ Add ``nullable`` key to :ref:`needs_fields` items (:pr:`1613`)

  Individual fields can now declare whether ``null`` (``None``) is a valid value.

- ✨ Add ``parse_variants`` to :ref:`needs_fields` / :ref:`needs_links`,
  deprecate ``needs_variant_options`` (:pr:`1614`)

  Variant parsing is now enabled per-field/link instead of via a separate global list.

  .. code-block:: toml
     :caption: Before (deprecated)

     needs_variant_options = ["author", "status"]

  .. code-block:: toml
     :caption: After

     [needs.fields.author]
     parse_variants = true

     [needs.fields.status]
     parse_variants = true

- ♻️ Move ``needs_statuses`` and ``needs_tags`` checking to schema validation (:pr:`1605`)

  ``needs_statuses`` and ``needs_tags`` are now deprecated.
  Use schema ``enum`` constraints on the ``status`` and ``tags`` fields instead:

  .. code-block:: toml
     :caption: Before (deprecated)

     needs_statuses = [{name = "draft"}, {name = "approved"}]
     needs_tags = [{name = "security"}, {name = "usability"}]

  .. code-block:: toml
     :caption: After

     [needs.fields.status]
     schema.enum = ["draft", "approved"]

     [needs.fields.tags]
     schema.items.enum = ["security", "usability"]

API changes
...........

- ✨ Add ``add_field`` API; deprecate ``add_extra_option`` (:pr:`1641`)

  Extensions that programmatically add fields should migrate from
  :py:func:`~sphinx_needs.api.configuration.add_extra_option` to the new
  :py:func:`~sphinx_needs.api.configuration.add_field`,
  which accepts the same schema, default, and predicate options as :ref:`needs_fields`.

- 👌 Allow ``add_field`` API to set defaults/predicates (:pr:`1643`)

Breaking changes
................

- ‼️ ``needs_fields`` and ``add_field`` default to **nullable with no default** (:pr:`1645`)

  When defining a field via :ref:`needs_fields` or ``add_field`` **without** an explicit ``schema``,
  the field now defaults to ``nullable=True`` with no default value (i.e. ``null``).

  Previously, fields without an explicit schema defaulted to ``nullable=False`` with a
  default of ``""`` (empty string). This was a legacy of the untyped ``needs_extra_options`` era
  and caused confusion when users expected unset fields to be ``null`` rather than an empty string.

  The old ``needs_extra_options`` / ``add_extra_option`` APIs retain their legacy behaviour,
  so **only** users who have already migrated to ``needs_fields`` / ``add_field`` are affected.

  To restore the old behaviour explicitly:

  .. code-block:: toml

     [needs.fields.my_field]
     nullable = false
     default = ""

- ‼️ Need fields added by services default to nullable and null (:pr:`1644`)

  Fields registered by built-in services (e.g. GitHub) now default to nullable with no default,
  matching the new ``needs_fields`` convention.

- ⚠️ Separate reduced vs full need representation for schema validation (:pr:`1652`)

  Schema validation now distinguishes between a **reduced** need representation
  (for type-specific ``local``/``network`` schemas, where default-valued and empty fields are
  stripped) and a **full** representation (for global field/link constraints).

  Previously, fields with default ``[]`` values (link fields, ``tags``) were stripped before
  validation, silently bypassing constraints like ``minItems``, ``contains``, and ``minContains``.
  These fields are now retained as ``[]`` in global constraint validation, so such constraints
  will now correctly trigger on needs that have empty link/tag lists.

- ♻️ Replace ``jinja2`` with ``minijinja`` for template rendering (:pr:`1659`)

  The ``jinja2`` dependency has been replaced by ``minijinja`` (``minijinja-py``),
  a lightweight, Rust-based Jinja2-compatible template engine.
  This provides faster template rendering and a smaller dependency footprint.

  **Standard Jinja2 syntax is fully supported** — most custom templates will work without changes.
  Notable differences:

  - ``None`` renders as ``"none"`` (lowercase) instead of ``"None"``.
    Use ``{% if field %}{{ field }}{% endif %}`` to guard against ``None`` output.
  - A few Jinja2-only filters are not available: ``wordcount``, ``center``, ``urlize``,
    ``xmlattr``, ``forceescape``. See the ``minijinja``
    `documentation <https://docs.rs/minijinja/latest/minijinja/>`__ for alternatives.

Compatibility changes
.....................

- ⬆️ Support Sphinx 9 and Docutils 0.22 (:pr:`1653`)

  Sphinx-Needs now supports Sphinx 7.4 through 9.x and Docutils 0.22.

Bug fixes
.........

- 🐛 Fix ``needs.json`` read/write when no needs are present (:pr:`1661`)
- 🐛 Fix ``needextend`` data purging and deterministic ordering (:pr:`1657`)
- 🐛 Fix schema validation returning per-need errors (:pr:`1640`)

Improvements
............

- 👌 Default values of extra fields now checked against schema definitions (:pr:`1647`)
- 👌 Expose ``parse_dynamic_functions`` in field and link configuration (:pr:`1660`)
- 👌 Minor improvements for ``needs_fields`` inheritance (:pr:`1635`)
- ✨ Add ``uniqueItems`` to ``array`` schema validation (:pr:`1610`)

Internal changes
................

These changes do not affect user-facing behaviour but improve the codebase:

- ♻️ Migrate use of ``extra_links`` to Schema-Based Access (:pr:`1638`)
- 🔧 Refactor schema validation: separate select filtering from local validation (:pr:`1655`)
- 🔧 Simplify field/link validation (:pr:`1654`)
- 🔧 Simplify ``generate_needs`` function (:pr:`1651`)
- 🔧 Rename "option" to "field" internally (:pr:`1642`)
- 🔧 Refactor ``populate_field_type`` to use type-directed schema walking (:pr:`1639`)
- 🔧 Store full schema on ``FieldSchema`` (:pr:`1603`)
- 🔧 Add ``validate_extra_option_schema`` (:pr:`1602`)
- 🔧 Remove use of ``extra_options`` after config resolution (:pr:`1607`)
- 🔧 Move link ``schema`` to ``LinkSchema`` (:pr:`1617`)
- 🔧 Simplify ``import_prefix_link_edit`` (:pr:`1615`)
- 🔧 Add ``AGENTS.md`` (:pr:`1621`)
- 🧪 Add tests for ``create_inherited_field`` (:pr:`1636`)

Documentation fixes
...................

- 📚 Fix typo in sort of ``needtable`` documentation (:pr:`1619`)
- 📚 Fix small grammatical error in ``need.rst`` (:pr:`1637`)
- 📚 Fix typo in documentation for GitHub service example (:pr:`1634`)

.. _`release:6.3.0`:

6.3.0
-----

:Released: 15.12.2025
:Full Changelog: `v6.2.0...v6.3.0 <https://github.com/useblocks/sphinx-needs/compare/6.2.0...6.3.0>`__

- ⬆️ Support Python 3.14 (:pr:`1598`)
- ♻️ Remove ``typeguard`` dependency (:pr:`1597`)
- 👌 Relative paths from toml configuration (:pr:`1589`)

  Ensure that file paths originating from a :ref:`needs_from_toml` file are relative to that file, rather than the :file:`conf.py` file

- ✨ Add new ``needs_links`` configuration (dict-based) as replacement for ``needs_extra_links`` (list-based)

  The new :ref:`needs_links` configuration uses a dictionary mapping link name to configuration,
  removing the redundant ``option`` key required in :ref:`needs_extra_links`.
  Also adds support for a ``description`` field for link types.
  The old ``needs_extra_links`` configuration is now deprecated but remains supported for backward compatibility.

- ✨ Expose ``parse_dynamic_functions`` in field and link configuration

  Add per-field/link ``parse_dynamic_functions`` option to :ref:`needs_fields`, :ref:`needs_links`,
  and the ``add_field`` / ``add_extra_option`` API functions.
  Also add a new :ref:`needs_parse_dynamic_functions` global config option (default ``True``)
  that sets the default for all extra fields and links when not explicitly set per-field/link.
  This provides a migration path to eventually disable dynamic function parsing by default
  in a future major release.

.. _`release:6.2.0`:

6.2.0
-----

:Released: 28.11.2025
:Full Changelog: `v6.1.1...v6.2.0 <https://github.com/useblocks/sphinx-needs/compare/6.1.1...6.2.0>`__

This release introduces performance improvements for schema validation, to make it ~3 times faster (:pr:`1581`, :pr:`1582`, :pr:`1583`, :pr:`1584`).

This includes a change in dependencies, from ``jsonschema`` to ``jsonschema-rs`` for the core validation engine.

.. _`release:6.1.1`:

6.1.1
-----

:Released: 25.11.2025
:Full Changelog: `v6.1.0...v6.1.1 <https://github.com/useblocks/sphinx-needs/compare/6.1.0...6.1.1>`__

This release focuses on schema validation improvements and bug fixes.

- ✨ Add ``needs_schema_validation_enabled`` configuration (:pr:`1574`)

  New configuration option to disable schema validation entirely.
  This is set to ``True`` by default, for backward compatibility,
  and provides an opt-out mechanism when schema validation is not needed.

  See :ref:`needs_schema_validation_enabled` for more information.

- ✨ Add ``allow_type_coercion`` configuration for external/import ``needs.json`` reads (:pr:`1573`)

  New configuration option for ``needs_external_needs`` and the ``needimport`` directive
  that controls whether field values should be automatically coerced to expected types.
  For example, enables/disables parsing comma-separated strings like ``"a,b,c"`` into
  list types like ``["a", "b", "c"]``.
  Set to ``True`` by default for backward compatibility.
  Setting to ``False`` may improve performance by skipping additional parsing.

  See :ref:`needs_external_needs` and :ref:`needimport` for more information.

- 👌 Allow ``\.`` in schema regex patterns (:pr:`1568`)

  The regex pattern ``\.`` is now allowed in schema validations.

- 🐛 Fix schema network type injection (:pr:`1570`)

  Fixed type injection mechanism that was failing for link types called ``contains`` or ``items``.
  Constrained the injection to specific schema path structure locations.

- 🐛 Fix ``needs.json`` schema for nullable fields (:pr:`1571`)

  Nullable fields now correctly reflect that property in the ``needs.json`` schemas section.

.. _`release:6.1.0`:

6.1.0
-----

:Released: 31.10.2025
:Full Changelog: `v6.0.1...v6.1.0 <https://github.com/useblocks/sphinx-needs/compare/6.0.0...6.1.0>`__

Main focus of this release is the improvement of the schema severity handling.

- 👌 Improve schema severity handling (:pr:`1561`)

  The PR removes the setting ``needs_schema_severity``.

  All violations are printed to the console unless suppressed by ``suppress_warnings``.
  To enable :ref:`granular warning suppression <suppress_validation_messages>`,
  the following warning types were added:

  - info: sn_schema_info
  - warning: sn_schema_warning
  - violation: sn_schema_violation

  The severities ``info`` and ``warning`` are logged as ``logger.warning()``.
  The severity ``violation`` is logged as ``logger.error()`` so they appear as a different
  color in the output.

  The ``schema_violations.json`` file contains all violations, irrespective of the severity.
  Any downstream tool can filter for the required severity levels.

  In ``schema_violations.json``, child elements do not contain ``log_lvl`` and ``type`` anymore
  to avoid duplication.

- 👌 Make ``incoming`` / ``outgoing`` keys optional in ``needs_extra_links`` (:pr:`1548`)

  Defining a link is now possible with just ``needs_extra_links = [{"option": "links"}]``.

- 🔧 Run new ubc action on docs (:pr:`1541`)

  A new `GitHub action <https://github.com/useblocks/ubc-action>`__ to run ``ubc``
  is now used to lint all RST sources in the CI. Next step is to create a
  pre-commit hook for local usage.

Minor documentation updates and internal improvements:

- 📚 Co-locate dynamic and variant function docs (:pr:`1544`)
- 📚 Fix linkchecks (:pr:`1556`)
- 📚 Improve schema docs (:pr:`1554`)
- 📚 Enable link to full schema example (:pr:`1538`)
- ♻ Early resolution of schema_debug_path (:pr:`1563`)
- 🔧 Derive core ``FieldSchema`` from ``NeedsCoreFields`` (:pr:`1546`)
- 🧪 Add snapshot test for field schema (:pr:`1545`)

.. _`release:6.0.1`:

6.0.1
-----

:Released: 02.10.2025
:Full Changelog: `v6.0.0...v6.0.1 <https://github.com/useblocks/sphinx-needs/compare/6.0.0...02eb6e771a6cc39cc8875c9a77520c02135cc084>`__

This release contains bug fixes for the 6.0.0 schema validation system and some minor improvements.

- 👌 Add schema to add_extra_option :pr:`1527`

  Added ``schema`` parameter to
  :py:func:`add_extra_option <sphinx_needs.api.configuration.add_extra_option>`
  API to support typed fields in extensions that add extra options programmatically.

- 🐛 Inject build_tags to variant filter strings :pr:`1531`

  Introduced a new context variable ``build_tags`` into
  :ref:`variant filter strings <needs_variant_support>` that contains
  all defined Sphinx build tags to be used as variant selector.
  The new variable can be used like this: ``'tag1' in build_tags``.
  This also avoids polluting the variable namespace with tags.

- 🐛 Fix name error schema_path_contains :pr:`1530`

  Fixed bug when using ``contains`` validation on empty link lists.

- 🔧 Fix schema json missing exc message :pr:`1526`
- 🔧 Improve error for variant options :pr:`1524`

  Better error messages when variant options are incorrectly set to link types.

- 📚 Add release labels to changelog :pr:`1523`

  Added stable release labels to changelog for better URL references.

.. _`release:6.0.0`:

6.0.0
-----

:Released: 28.09.2025
:Full Changelog: `v5.1.0...v6.0.0 <https://github.com/useblocks/sphinx-needs/compare/5.1.0...fc765b4ea6fdf79ad146cf2ce66e084178de3a9f>`__

This release introduces strong typing for extra option fields to the Sphinx-Needs codebase.
This affects needs read from RST sources (or others like .md), but also imported/exported needs
of needs.json files.

The default type for extra options is still ``string``, so existing configuration should work
as before. Type errors are detected early once each need is fully resolved, i.e. after
reading in the sources and evaluating :ref:`needs_global_options` (defaults),
:ref:`needextend`, :ref:`variants <needs_variant_support>` and :ref:`dynamic_functions`.
Errors in the typing system lead to needs not being created.

The release also introduces a new :ref:`schema_validation` system that integrates
into the strong typing. It is JSON schema compliant in large parts with custom extensions
to support network validation.

The core of Sphinx-Needs had to be refactored in large parts to enable these changes.
The following are the main user-facing changes:

- ♻️ Allow for typed ``needs_extra_options`` fields :pr:`1516`

  The ``needs_extra_options`` configuration option was extended to support schema information.
  The field ``schema.type`` globally sets the type for the field. Users can select between
  ``string``, ``number`` (float), ``integer``, ``boolean`` and ``array``. For the ``array`` type
  another keyword ``schema.items.type`` defines the list items type.

  Examples in TOML configuration:

  .. code-block:: toml

     [[needs.extra_options]]
     name = "priority"
     description = "Priority level, 1-5 where 1 is highest and 5 is lowest"
     schema.type = "integer"
     schema.minimum = 1
     schema.maximum = 5

     [[needs.extra_options]]
     name = "asil"
     description = "Automotive Safety Integrity Level"
     schema.type = "string"
     schema.enum = ["QM", "A", "B", "C", "D"]

  **Key Changes:**

  - Strong typing for ``needs_extra_options`` with JSON schema validation
  - Delayed resolution for dynamic functions, needextend, defaults, and variants
  - Automatic type coercion from string inputs (directive options) to proper types
  - Missing fields are set to ``None`` (null in JSON)
  - needs.json import/export with type validation and coercion; empty ``""`` field values
    of existing needs.json files of type ``integer`` are coerced to ``0``, and for
    type ``number`` to ``0.0`` for backwards compatibility. Empty strings for ``boolean``
    fields are coerced to ``True`` as this is often used as a flag.
  - Integration with schema validation system. The same fields for :ref:`supported_data_types`
    can be set in the definition, so they are set globally for that field.

  The implementation strives to be as backwards compatible as possible. See below for details.

- ✨ Schema validation :pr:`1467`

  The PR adds a fast, declarative and versatile JSON schema based need validation.
  The schema is defined in the :ref:`needs_schema_definitions` configuration option or
  as JSON format passed via :ref:`needs_schema_definitions_from_json`.

  **Key Features:**

  - JSON Schema standard compliance using ``$defs`` and ``$ref`` for reusable sub-schemas
  - Fully typed implementation with runtime validation of schema definitions
  - Auto-injection of default string type when not specified
  - Select mechanism, comparable to database queries to select need nodes for validation.
  - Root ``validate`` key with ``local`` and ``network`` sub-sections for validation types.
    The split enables IDE extensions such as `ubCode`_ to validate-on-type for need-local
    changes and also run network validation once the index is fully built.
  - Debug mechanism using :ref:`needs_schema_debug_active` to check why validations pass or fail.
    4 files are written per validation: original need, reduced need, applied schema and
    a result file with user and validation message. File naming pattern is
    ``<need_id>__<schema_path>__<validation_rule>.<json|txt>``. Nested graph-validations are also
    dumped.
  - String regex pattern constraints with cross-engine compatibility
  - Semantic equivalence to JSON Schema spec for array ``items``, ``minItems``, ``maxItems``,
    ``contains``, ``minContains``, and ``maxContains``

  The new validation can replace :ref:`needs_warnings`, :ref:`needs_constraints`,
  :ref:`needs_id_regex`, :ref:`needs_statuses`, and :ref:`needs_tags` in the future.

  The implementation of the new strong typing and schema validation into `ubCode`_ is on the
  immediate roadmap.

- 👌 Write schema violations into a JSON file :pr:`1503`

  Schema validation violations are now exported to a JSON file (``schema_violations.json``)
  for external tooling integration and automated quality assurance workflows. This enables
  CI/CD systems and external analysis tools to programmatically process validation results.

- Always generate schema violations.json report file :pr:`1511`

**These PRs were part of the internal changes:**

- 🧪 Move to snapshot testing for test_schema :pr:`1519`
- 🔧 Add ``VariantFunctionParsed`` dataclass :pr:`1515`
- 🔧 Add ``DynamicFunctionParsed`` dataclass :pr:`1514`
- ♻️ Auto-compute certain need fields :pr:`1496`
- ♻️ Set some core need fields to nullable :pr:`1488`
- 🔧 Split import item filtering to separate function :pr:`1484`
- ♻️ Lazily assess directive options :pr:`1482`
- 🧪 Improve test for need parts :pr:`1507`
- 👌 Improve need part processing :pr:`1469`
- 🔧 Centralise allowed variant core need fields :pr:`1424`
- ✨ Add ``is_import`` need field :pr:`1429`

  New field to identify needs that were imported from external sources.

**Breaking Changes**

- :ref:`Variants <needs_variant_support>` have to be wrapped with ``<< >>``. This allows
  for a safer parsing strategy and support for usage in array elements.
- The variant delimiter has changed to only allow ``,``. Formerly also ``;`` was possible.
- 🐛 Fix: disallow need variants for list type fields :pr:`1489`

  Variants no longer supported in list-type fields due to parsing instability.
  This feature might be re-introduced in future.
  The new syntax ``<< >>`` would make this much easier.

- ‼️ remove parsing of deprecated ``needs_global_options`` format :pr:`1517`

  Removes support for the deprecated legacy format of
  ``needs_global_options``. The system now only accepts the dictionary format
  introduced in version 5.1.0. Projects using the old format will receive a warning
  that the configuration is not a ``dict`` and the parsing will be skipped entirely.
  Users must migrate to the new explicit format for global options to continue working.

- ‼️ Improve needs default field application (via needs_global_options) :pr:`1478`

  Previously defaults would be applied to any fields of a need with a "falsy" value,
  e.g. ``None``, ``False``, ``0``, ``""``, ``[]``. This is an issue if the user wants to
  specifically set fields to these values, without them being overridden by defaults.
  Therefore, now defaults are only applied to fields with a missing or None value.

- ‼️ Disallow ``add_extra_option`` overriding an internal field :pr:`1477`

  Needs are stored in a flat dictionary as of now, so they cannot overlap.

- ♻️ Store needs as ``NeedItem`` / ``NeedPartItem``, rather than standard ``dict`` :pr:`1485`

  Replaces standard dictionary storage with specialized ``NeedItem`` and ``NeedPartItem`` classes.
  This allows better encapsulation and control over data mutation.

  This is breaking for any users doing "non-API" modifications or additions to the needs data,
  i.e. directly adding dict items.
  It should not change interactions with standard APIs like ``add_need`` or filter strings.

  These PRs are also related:

  - ♻️ Improve storage of part data on NeedItem :pr:`1509`
  - 🔧 Improve storage of content generation on ``NeedItem`` :pr:`1506`
  - 🔧 Improve storage of constraint results on ``NeedItem`` :pr:`1504`
  - 👌 Capture more information about modifications on ``NeedItem`` :pr:`1502`
  - ♻️ split off ``source`` fields in ``NeedItem`` internal data :pr:`1491`
  - ♻️ split ``NeedItem`` internal data into core, extras, links and backlinks :pr:`1490`

- ⬆️ Drop Python 3.9 :pr:`1468`
- ⬆️ Drop Sphinx<7.4, test against Python 3.13 :pr:`1447`

**Further improvements and fixes**

- 🔧 Improve plantuml check + add tests :pr:`1521`

  PlantUML extension detection now uses ``app.extensions`` for better compatibility with dynamic
  registration. Thanks to @AlexanderLanin for the initial implementation.

- ♻️ Warn for missing needimport files :pr:`1510`

  Missing :ref:`needimport` files now emit warnings instead of throwing exceptions, making
  it possible to ignore the problem for specific use cases.

- 🐛 Avoid leaking auth credentials for ext. need warnings :pr:`1512`
- ♻️ Exclude ``is_need`` / ``is_part`` from ``needs.json`` output :pr:`1505`

  It doesn't make sense to have these, since only needs are written, not parts.
  Also, these fields are "thrown away" when passing in external/import needs.json.

  These fields are only really used during processing, within filter contexts, when filtering
  across both needs and parts.

- 👌 Reset directive option specs at start of build :pr:`1448`

  Internal fix to reset directive options for consistent builds & testing.

- 🐛 Warn on dynamic function with surrounding text :pr:`1426`

  Added warning when dynamic functions are used for a list type with surrounding text
  as the surrounding text will be silently ignored.

- Allow ``collapse`` and ``hide`` in ``needs_global_options`` :pr:`1456`
- 🔧 Allow template global_options :pr:`1454`
- 👌 Re-allow dynamic functions for ``layout`` field :pr:`1423`
- 🔧 Allow pre/post template ``global_options`` :pr:`1428`

**Minor documentation updates**

- 📚 Clarify c.this_doc() for needextend :pr:`1475`
- 📚 Fix needs_extra_links name :pr:`1501`
- 📚 Format configuration.rst :pr:`1473`
- 📚 Fix escape sequences :pr:`1470`

**Infrastructure**

- 🔧 benchmark group non win32 :pr:`1450`
- 🐛 Fix cyclic imports :pr:`1443`
- 🔧 Added yamlfmt pre-commit :pr:`1446`
- 🔧 Use ubuntu-latest in CI :pr:`1439`
- 📚 update tox version to py39 :pr:`1438`

.. _`release:5.1.0`:

5.1.0
-----

:Released: 06.03.2025
:Full Changelog: `v5.0.0...v5.1.0 <https://github.com/useblocks/sphinx-needs/compare/5.0.0...9ad91a92c68899f750081f6d683473080a567cad>`__

The :ref:`needs_global_options` configuration option has been updated to a new format,
to be more explicit and to allow for future improvements :pr:`1413`.
The old format is currently still supported, but will emit a warning.
Additionally, checks are put in place to ensure that the keys used are from the allowed set (:pr:`1410`).:

- any ``needs_extra_options`` field
- any ``needs_extra_links`` field
- ``status``
- ``layout``
- ``style``
- ``tags``
- ``constraints``

.. code-block:: python
   :caption: Old format

   needs_global_options = {
      "field1": "a",
      "field2": ("a", 'status == "done"'),
      "field3": ("a", 'status == "done"', "b"),
      "field4": [
         ("a", 'status == "done"'),
         ("b", 'status == "ongoing"'),
         ("c", 'status == "other"', "d"),
      ],
   }

.. code-block:: python
   :caption: New format

   needs_global_options = {
      "field1": {"default": "a"},
      "field2": {"predicates": [('status == "done"', "a")]},
      "field3": {
         "predicates": [('status == "done"', "a")],
         "default": "b",
      },
      "field4": {
         "predicates": [
               ('status == "done"', "a"),
               ('status == "ongoing"', "b"),
               ('status == "other"', "c"),
         ],
         "default": "d",
      },
   }

.. _`release:5.0.0`:

5.0.0
-----

:Released: 18.02.2025
:Full Changelog: `v4.2.0...v5.0.0 <https://github.com/useblocks/sphinx-needs/compare/4.2.0...5.0.0>`__

This release includes a number of changes,
to bring more clarity to the needs data structure and post-processing steps.
In most cases it should not be breaking,
but may be in some corner cases.

- ✨ Add ``c.this_doc()`` check for use in directive ``:filter:`` option :pr:`1393` and :pr:`1405`

  This allows for filtering of needs only in the same document as the
  directive itself, e.g.

  .. code-block:: rst

     .. needextend:: c.this_doc() and status is None
        :status: open

  This works for all common filtered directives, see :ref:`filter_current_page`

- ♻️ Remove ``full_title`` need field and only trim generated titles :pr:`1407`

  The existence of both ``title`` and ``full_title`` is confusing and unnecessary (in most cases these are equal), and so ``full_title`` is removed.

  Trimming (when :ref:`needs_max_title_length` is set) is now only applied to auto-generated titles,
  as per the documentation in :ref:`needs_title_from_content`

- ♻️ Make ``needextend`` argument declarative :pr:`1391`

  The argument for ``needextend`` can refer to either a single need ID or
  filter function.
  Currently, the format cannot be known until all needs have been
  processed, and it is resolved during post-processing.
  This is problematic for (a) user readability, (b) improving processing
  performance and issue feedback

  This PR slightly modifies the argument processing to allow for two
  "explicit" formats:

  - ``<ID>``, if the argument is enclosed in ``<>`` it is always processed as a single ID
  - ``"filter string"``, if the argument is enclosed in ``""`` it is always processed as a filter string

  See :ref:`needextend` for more information.

- ♻️ Remove back link manipulation from ``needextend`` :pr:`1386`

  Back links are computed at the end of the need post-processing, after
  ``needextend`` have been applied.

  Back links should always be in-sync with forward links, therefore it
  doesn't make sense to modify back links in this way.

- ♻️ Do not process dynamic functions on internal need fields :pr:`1387` and :pr:`1406`

  For most "internal" need fields it does not make sense that these would
  be dynamic, and anyway this would fail since their values are not string
  types.

  Dynamic function processing is now skipped, for core fields that
  should not be altered by the user.
  The following fields are allowed to contain dynamic functions:

  - ``status``
  - ``tags``
  - ``style``
  - ``constraints``
  - all ``needs_extra_options``
  - all ``needs_extra_links``
  - all ``needs_global_options``

- ♻️ Remove ``delete`` from internal needs and ``needs.json`` :pr:`1347`

  The ``:delete:`` option on a need directive deletes a need before
  creating/storing it, therefore it is impossible for it to be
  anything other than ``False``.
  Storing the field on a need is misleading, because it suggests that the
  need will be deleted, which is not possible with the current sphinx-needs logic.

- 👌 Add type warnings of extra options in external/import reads :pr:`1389`

  Currently, the value of all extra options is expected to be a string;
  other types are not supported in various aspects of sphinx-needs (such
  as ``needextend``, dynamic functions and filtering), and in-fact are
  already silently converted to strings during the reads.

  The warnings ``needs.mistyped_external_values`` and ``needs.mistyped_import_values`` are added for non-string values,
  for ``needs_external_needs`` and ``needimport`` sources respectively.

- 🔧 Synchronize list splitting behaviour in ``need`` and ``needextend`` directives :pr:`1385`

.. _`release:4.2.0`:

4.2.0
-----

:Released: 07.01.2025
:Full Changelog: `v4.1.0...v4.2.0 <https://github.com/useblocks/sphinx-needs/compare/4.1.0...4.2.0>`__

- ⬆️ Drop Python 3.8 and Sphinx 6
- ✨ Add :ref:`needs_import_keys` configuration :pr:`1379`
- 👌 Allow ``filter-func`` in ``needpie`` to have multiple dots in the import path :pr:`1350`
- 🐛 Make external paths relative to ``confdir``, not ``srcdir`` :pr:`1378`
- 🔧 Release needs data mutation lock at end of process :pr:`1359`
- 🔧 Add ``lineno`` to default output of ``needs.json`` :pr:`1346`

.. _`release:4.1.0`:

4.1.0
-----

:Released: 28.10.2024
:Full Changelog: `v4.0.0...v4.1.0 <https://github.com/useblocks/sphinx-needs/compare/4.0.0...4.1.0>`__

New
...

- ✨ Add ``needs_from_toml`` configuration :pr:`1337`

  Configuration can now be loaded from a TOML file, using the ``needs_from_toml`` configuration option.
  See :ref:`needs_from_toml` for more information.

- ✨ Allow configuring description of extra options in ``needs_extra_options`` :pr:`1338`

  The ``needs_extra_options`` configuration option now supports dict items with a ``name`` and ``description`` key,
  See :ref:`needs_extra_options` for more information.

Fixes
.....

- 🐛 Fix clickable links to needs in ``needflow``, when using the ``graphviz`` engine :pr:`1339`
- 🐛 Allow sphinx-needs to run without ``sphinxcontrib.plantuml`` installed :pr:`1328`
- 🔧 Remove some internal fields from needs layout :pr:`1330`
- 🔧 Merge defaults into user-defined configuration earlier (to avoid sphinx warnings) :pr:`1341`

.. _`release:4.0.0`:

4.0.0
-----

:Released: 09.10.2024
:Full Changelog: `v3.0.0...v4.0.0 <https://github.com/useblocks/sphinx-needs/compare/3.0.0...4.0.0>`__

Breaking Changes
................

This commit contains a number of breaking changes:

Improvements to filtering at scale
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For large projects, the filtering of needs in analytical directives such as :ref:`needtable`, :ref:`needuml`, etc, can be slow due to
requiring an ``O(N)`` scan of all needs to determine which to include.

To address this, the storage of needs has been refactored to allow for pre-indexing of common need keys, such as ``id``, ``status``, ``tags``, etc, after the read/collection phase.
Filter strings such as ``id == "my_id"`` are then pre-processed to take advantage of these indexes and allow for ``O(1)`` filtering of needs, see the :ref:`filter_string_performance` section for more information.

This change has required changes to the internal API and stricter control on the access to and modification of need data, which may affect custom extensions that modified needs data directly:

- Access to internal data from the Sphinx ``env`` object has been made private
- Needs data during the write phase is exposed with either the read-only :class:`.NeedsView` or :class:`.NeedsAndPartsListView`, depending on the context.
- Access to needs data, during the write phase, can now be achieved via :func:`.get_needs_view`
- Access to mutable needs should generally be avoided outside of the formal means, but for back-compatibility the following :external+sphinx:ref:`Sphinx event callbacks <events>` are now available:

  - ``needs-before-post-processing``: callbacks ``func(app, needs)`` are called just before the needs are post-processed (e.g. processing dynamic functions and back links)
  - ``needs-before-sealing``: callbacks ``func(app, needs)`` just after post-processing, and before the needs are changed to read-only

Additionally, to identify any long running filters,
the :ref:`needs_uml_process_max_time`, :ref:`needs_filter_max_time` and :ref:`needs_debug_filters` configuration options have been added.

Key changes were made in:

- ♻️ Replace need dicts/lists with views (with fast filtering) in :pr:`1281`
- 🔧 split ``filter_needs`` func by needs type in :pr:`1276`
- 🔧 Make direct access to ``env`` attributes private in :pr:`1310`
- 👌 Move sorting to end of ``process_filters`` in :pr:`1257`
- 🔧 Improve ``process_filters`` function in :pr:`1256`
- 🔧 Improve internal API for needs access in :pr:`1255`
- 👌 Add ``needs_uml_process_max_time`` configuration in :pr:`1314`
- ♻️ Add ``needs_filter_max_time`` / ``needs_debug_filters``, deprecate ``export_id`` in :pr:`1309`

Improved warnings
~~~~~~~~~~~~~~~~~

sphinx-needs is designed to be durable and only except when absolutely necessary.
Any non-fatal issues during the build are logged as Sphinx warnings.
The warnings types have been improved and stabilised to provide more information and context, see :ref:`config-warnings` for more information.

Additionally, the :func:`.add_need` function will now only raise the singular exception :class:`.InvalidNeedException` for all need creation issues.

Key changes were made in:

- 👌 Warn on unknown need keys in external/import sources in :pr:`1316`
- ♻️  Extract ``generate_need`` from ``add_need`` & consolidate warnings in :pr:`1318`

Improved ``needs.json``
~~~~~~~~~~~~~~~~~~~~~~~

A  number of output need fields have been changed, to simplify the output.
Key changes were made in:

- 🔧  change type of need fields with ``bool | None`` to just ``bool`` in :pr:`1293`
- ♻️ Remove ``target_id`` core need field in :pr:`1315`
- ♻️ Output ``content`` in ``needs.json`` not ``description`` in :pr:`1312`
- 👌 Add ``creator`` key to ``needs.json`` in :pr:`1311`

Replacement of ``[[...]]`` and ``need_func`` in need content
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The parsing of the ``[[...]]`` dynamic function syntax in need content could cause confusion and unexpected behaviour.
This has been deprecated in favour of the new, more explicit :ref:`ndf role <ndf>`, which also deprecates the ``need_func`` role.

See :pr:`1269` and :pr:`1266` for more information.

Removed deprecation
~~~~~~~~~~~~~~~~~~~

The deprecated ``needfilter`` directive is now removed (:pr:`1308`)

New and improved features
.........................

- ✨ add ``tags`` option for ``list2need`` directive in :pr:`1296`
- ✨ Add ``ids`` option for ``needimport`` in :pr:`1292`
- 👌 Allow ``ref`` in ``needuml`` to handle need parts in :pr:`1222`
- 👌 Improve parsing of need option lists with dynamic functions in :pr:`1272`
- 👌 Improve warning for needextract incompatibility with external needs in :pr:`1325`
- 🔧 Set ``env_version`` for sphinx extension in :pr:`1313`

Bug Fixes
.........

- 🐛 Fix removal of ``Needextend`` nodes in :pr:`1298`
- 🐛 Fix ``usage`` numbers  in ``needreport`` in :pr:`1285`
- 🐛 Fix ``parent_need`` propagation from external/imported needs in :pr:`1286`
- 🐛 Fix ``need_part`` with multi-line content in :pr:`1284`
- 🐛 Fix dynamic functions in ``needextract`` need in :pr:`1273`
- 🐛 Disallow dynamic functions ``[[..]]`` in literal content in :pr:`1263`
- 🐛 fix parts defined in nested needs in :pr:`1265`
- 🐛 Handle malformed ``filter-func`` option value in :pr:`1254`
- 🐛 Pass ``needs`` to ``highlight`` filter of ``graphviz`` ``needflow`` in :pr:`1274`
- 🐛 Fix parts title for ``needflow`` with ``graphviz`` engine in :pr:`1280`
- 🐛 Fix ``need_count`` division by 0 in :pr:`1324`

.. _`release:3.0.0`:

3.0.0
-----

:Released: 28.08.2024
:Full Changelog: `v2.1.0...v3.0.0 <https://github.com/useblocks/sphinx-needs/compare/2.1.0...59cc6bf>`__

This release includes a number of new features and improvements, as well as some bug fixes.

Updated dependencies
....................

- sphinx: ``>=5.0,<8`` to ``>=6.0,<9``
- requests: ``^2.25.1`` to ``^2.32``
- requests-file: ``^1.5.1`` to ``^2.1``
- sphinx-data-viewer: ``^0.1.1`` to ``^0.1.5``

Documentation and CSS styling
.............................

The documentation theme has been completely updated, and a tutorial added.

To improve ``sphinx-needs`` compatibility across different Sphinx HTML themes,
the CSS for needs etc has been modified substantially, and so,
if you have custom CSS for your needs, you may need to update it.

See :ref:`install_theme` for more information on how to setup CSS for different themes,
and :pr:`1178`, :pr:`1181`, :pr:`1182` and :pr:`1184` for the changes.

``needflow`` improvements
.........................

The use of `Graphviz <https://graphviz.org/>`__ as the underlying engine for ``needflow`` diagrams, in addition to the default `PlantUML <http://plantuml.com>`__,
is now allowed via the global :ref:`needs_flow_engine` configuration option, or the per-diagram :ref:`engine <needflow_engine>` option.

The intention being to simplify and improve performance of graph builds, since ``plantuml`` has issues with JVM initialisation times and reliance on a third-party sphinx extension.

See :ref:`needflow` for more information,
and :pr:`1235` for the changes.

additional improvements:

- ✨ Allow setting an ``alt`` text for ``needflow`` images
- ✨ Allow creating a ``needflow`` from a ``root_id`` in :pr:`1186`
- ✨ Add ``border_color`` option for ``needflow`` in :pr:`1194`

``needs.json`` improvements
...........................

A ``needs_schema`` is now included in the ``needs.json`` file (per version), which is a JSON schema for the data structure of a single need.

This includes defaults for each field, and can be used in combination with the :ref:`needs_json_remove_defaults` configuration option to remove these defaults from each individual need.

Together with the new automatic minifying of the ``needs.json`` file, this can reduce the file size by down to 1/8th of its previous size.

The :ref:`needs_json_exclude_fields` configuration option can also be used to modify the excluded need fields from the ``needs.json`` file,
and backlinks are now included in the ``needs.json`` file by default.

See :ref:`needs_builder_format` for more information,
and :pr:`1230`, :pr:`1232`, :pr:`1233` for the changes.

Additionally, the ``content_node``, ``content_id`` fields are removed from the internal need data structure (see :pr:`1241` and :pr:`1242`).

Additional improvements
.......................

- 👌 Capture filter processing times when using ``needs_debug_measurement=True`` in :pr:`1240`
- 👌 Allow ``style`` and ``color`` fields to be omitted for ``needs_types`` items and a default used in :pr:`1185`
- 👌 Allow ``collapse`` / ``delete`` / ``jinja_content`` directive options to be flags in :pr:`1188`
- 👌 Improve ``need-extend``; allow dynamic functions in lists in :pr:`1076`
- 👌 Add collapse button to ``clean_xxx`` layouts in :pr:`1187`
- 🐛 fix warnings for duplicate needs in parallel builds in :pr:`1223`
- 🐛 Fix rendering of ``needextract`` needs and use warnings instead of exceptions in :pr:`1243` and :pr:`1249`

.. _`release:2.1.0`:

2.1.0
-----

:Released: 08.05.2024
:Full Changelog: `v2.0.0...v2.1.0 <https://github.com/useblocks/sphinx-needs/compare/2.0.0...2.1.0>`__

Improvements
............

- 👌 Default to warning for missing ``needextend`` ID in :pr:`1066`
- 👌 Make ``needtable`` titles more permissive in :pr:`1102`
- 👌 Add ``filter_warning`` directive option, to replace default warning text in :pr:`1093`
- 👌 Improve and test github ``needservice`` directive in :pr:`1113`
- 👌 Improve warnings for invalid filters (add source location and subtype) in :pr:`1128`
- 👌 Exclude external needs from ``needs_id_regex`` check in :pr:`1108`
- 👌 Fail and emit warning on filters that do not return a boolean result in :pr:`964`
- 👌 Improve ``Need`` node creation and content parsing in :pr:`1168`
- 👌 Add loading message to ``permalink.html`` in :pr:`1081`
- 👌 Remove hard-coding of ``completion`` and ``duration`` need fields in :pr:`1127`

Bug fixes
.........

- 🐛 Image layout function in :pr:`1135`
- 🐛 Centralise splitting of need ID in :pr:`1101`
- 🐛 Centralise need missing link reporting in :pr:`1104`

Internal improvements
.....................

- 🔧 Use future annotations in all modules in :pr:`1111`
- 🔧 Replace black/isort/pyupgrade/flake8 with ruff in :pr:`1080`
- 🔧 Add better typing for ``extra_links`` config variable in :pr:`1131`
- 🔧 Centralise need parts creation and strongly type needs in :pr:`1129`
- 🔧 Fix typing of need docname/lineno in :pr:`1134`
- 🔧 Type ``ExternalSource`` config dict in :pr:`1115`
- 🔧 Enforce type checking in ``needuml.py`` in :pr:`1116`
- 🔧 Enforce type checking in ``api/need.py`` in :pr:`1117`
- 🔧 Add better typing for ``global_options`` config variable in :pr:`1120`
- 🔧 Move dead link need fields to internals in :pr:`1119`
- 🔧 Remove usage of ``hide_status`` and ``hide_tags`` in :pr:`1130`
- 🔧 Remove ``hidden`` field from ``extra_options`` in :pr:`1124`
- 🔧 Remove ``constraints`` from ``extra_options`` in :pr:`1123`
- 🔧 Remove use of deprecated ``needs_extra_options`` as ``dict`` in :pr:`1126`

.. _`release:2.0.0`:

2.0.0
-----

:Released: 13.11.2023
:Full Changelog: `1.3.0...v2.0.0 <https://github.com/useblocks/sphinx-needs/compare/1.3.0...faba19e>`__

This release is focussed on improving the internal code-base and its build time performance, as well as improved build warnings and other functionality improvements / fixes.

Changed
.......

* Add Sphinx 7 support and drop Python 3.7 (:pr:`1056`).
  Sphinx 5, 6, 7 and Python 3.8 to 3.11 are now fully supported and tested.
* The ``matplotlib`` dependency (for ``needbar`` and ``needpie`` plots) is now optional, and should be installed with ``sphinx-needs[plotting]``, see :ref:`installation`  (:pr:`1061`)
* The ``NeedsBuilder`` format name is changed to ``needs`` (:pr:`978`)

New
...

* Added Builder :ref:`needs_id_builder` and config option :ref:`needs_build_json_per_id` in ``conf.py`` (:pr:`960`)
* Added ``needs_reproducible_json`` config option for the needs builder, see :ref:`needs_build_json` (:pr:`1065`)
* Added error messages for constraint failures (:pr:`1036`)

Improved
........

Performance:

* General performance improvement (up to 50%) and less memory consumption (~40%).
* ``external_needs`` now uses cached templates to save generation time.
* Improved performance for :ref:`needextend` with single needs.
* Improved performance by memoizing the inline parse in ``build_need`` (:pr:`968`)
* Remove ``deepcopy`` of needs data (:pr:`1033`)
* Optimize ``needextend`` filter_needs usage (:pr:`1030`)
* Improve performance of needs builders by skipping document post-transforms (:pr:`1054`)

Other:

* Improve sphinx warnings (:pr:`975`, :pr:`982`)
  All warnings are now suffixed with ``[needs]``, and can be suppressed (see `suppress_warnings <https://www.sphinx-doc.org/en/master/usage/configuration.html#confval-suppress_warnings>`_)
* Improve logging for static file copies (:pr:`992`)
* Improve removal of hidden need nodes (:pr:`1013`)
* Improve ``process_constraints`` function (:pr:`1015`)
* Allow ``needextend`` directive to use dynamic functions (:pr:`1052`)
* Remove some unnecessary keys from output ``needs.json`` (:pr:`1053`)

Fixed
.....

* Fix gantt chart rendering (:pr:`984`)
* Fix ``execute_func`` (:pr:`994`)
* Fix adding sections to hidden needs (:pr:`995`)
* Fix ``NeedImport`` logic (:pr:`1006`)
* Fix creation of need title nodes (:pr:`1008`)
* Fix logic for ``process_needextend`` function (:pr:`1037`)
* Fix usage of reST syntax in prefix parameter of meta (:pr:`1046`)

Internal
........

* 🔧 Centralise access to sphinx-needs config to ``NeedsSphinxConfig``  (:pr:`998`)
* 🔧 Centralise sphinx ``env`` data access to ``SphinxNeedsData`` (:pr:`987`)
* 🔧 Consolidate needs data post-processing into ``post_process_needs_data`` function  (:pr:`1039`)
* 🔧 Add strict type checking (:pr:`1000`, :pr:`1002`, :pr:`1042`)
* 🔧 Replace ``Directive`` with ``SphinxDirective`` (:pr:`986`)
* 🔧 Remove ``unwrap`` function (:pr:`1017`)
* 🔧 Add ``remove_node_from_tree`` utility function (:pr:`1063`)
* ♻️ Refactor needs post-processing function signatures (:pr:`1040`)
* 📚 Simplify Sphinx-Needs docs builds (:pr:`972`)
* 📚 Always use headless plantuml (:pr:`983`)
* 📚 Add intersphinx (:pr:`991`)
* 📚 Add outline of extension logic (:pr:`1012`)
* 📚 Fixed extra links example (:pr:`1016`)
* 🧪 Remove boilerplate from test build ``conf.py`` files (:pr:`989`, :pr:`990`)
* 🧪 Add headless java to test builds (:pr:`988`)
* 🧪 Add snapshot testing (:pr:`1019`, :pr:`1020`, :pr:`1059`)
* 🧪 Make documentation builds fail on warnings (:pr:`1005`)
* 🧪 Add testing of JS scripts using Cypress integrated into PyTest (:pr:`1051`)
* 🧪 Add code coverage to CI testing (:pr:`1067`)

.. _`release:1.3.0`:

1.3.0
-----

Released: 16.08.2023

* Improvement: Configuration option :ref:`needs_debug_measurement` added, which creates a runtime report
  for debugging purposes.
  (:pr:`917`)
* Bugfix: Replace hardcoded ``index`` with config value ``root_doc``.
  (:pr:`877`)
* Bugfix: Fix unbounded memory usage in pickle environment.
  (:pr:`912`)
* Bugfix: Supports "None" body in Github services.
  (:issue:`903`)
* Removed esbonio for :ref:`ide`.
* Removed configuration option **needs_ide_snippets_id** to support custom need ID for :ref:`ide` snippets.
* Removed configuration **needs_ide_directive_snippets** to support custom directive snippets for IDE features.
* Provided new IDE support option: VsCode extension
  `Sphinx-Needs-VsCode <https://marketplace.visualstudio.com/items?itemName=useblocks.sphinx-needs-vscode>`_.
* Improvement: Added configuration option :ref:`needs_report_dead_links`, which can deactivate log messages of
  outgoing dead links.
  (:issue:`920`)
* Improvement: Configuration option :ref:`needs_allow_unsafe_filters` added, which allows unsafe filter for
  :ref:`filter_func`.
  (:issue:`831`)

.. _`release:1.2.2`:

1.2.2
-----

Released: 08.02.2023

* Bugfix: Changed needed version of jsonschema-lib to be not so strict.
  (:pr:`871`)

.. _`release:1.2.1`:

1.2.1
-----

Released: 08.02.2023

* Bugfix: Fixed pygls version compatibility.
  (:pr:`867`,
  :pr:`865`)

.. _`release:1.2.0`:

1.2.0
-----

Released: 24.01.2023

* Bugfix: Allowing newer versions of jsonschema.
  (:pr:`848`)
* Improvement: Adds :ref:`list2need` directive, which allows to create simple needs from list.
  (:issue:`854`)

.. _`release:1.1.1`:

1.1.1
-----

Released: 21.12.2022

* Bugfix: Removed outdated JS codes that handles the collapse button.
  (:issue:`840`)
* Improvement: Write autogenerated images into output folder
  (:issue:`413`)
* Improvement: Added vector output support to need figures.
  (:issue:`815`).
* Improvement: Introduce the jinja function ``ref`` for :ref:`needuml`.
  (:issue:`789`)
* Bugfix: Needflow fix bug in child need handling.
  (:issue:`785`).
* Bugfix: Needextract handles image and download directives correctly.
  (:issue:`818`).
* Bugfix: Needextract handles substitutions correctly.
  (:issue:`835`).

.. _`release:1.1.0`:

1.1.0
-----

Released: 22.11.2022

* Bugfix: Expand/Collapse button does not work.
  (:issue:`795`).
* Bugfix: ``singlehtml`` and ``latex`` related builders are working again.
  (:issue:`796`).
* Bugfix: Needextend throws the same information 3 times as part of a single warning.
  (:issue:`747`).
* Improvement: Memory consumption and runtime improvements
  (:issue:`790`).
* Improvement: Obfuscate HTTP authentication credentials from log output.
  (:issue:`759`)
* Bugfix: needflow: nested needs on same level throws PlantUML error.
  (:issue:`799`)

.. _`release:1.0.3`:

1.0.3
-----

Released: 08.11.2022

* Improvement: Fixed :ref:`needextend` error handling by adding a strict-mode option to it.
  (:issue:`747`)
* Improvement: Fixed issue with handling needs-variants by default.
  (:issue:`776`)
* Improvement: Performance fix needs processing.
  (:issue:`756`)
* Improvement: Performance fix for needflow.
  (:issue:`760`)
* Improvement: Fixed rendering issue with the debug layout.
  (:issue:`721`)
* Improvement: Added :ref:`needs_show_link_id`.
* Improvement: Supported arguments as filter string for :ref:`needextract`.
  (:issue:`688`)
* Improvement: Added :ref:`needs_render_context` configuration option which enables you to use custom data as the
  context when rendering Jinja templates or strings.
  (:issue:`704`)
* Improvement: Supported ``target_url`` for :ref:`needs_external_needs`.
  (:issue:`701`)
* Bugfix: Fixed needuml key shown in need meta data by providing internal need option ``arch``.
  (:issue:`687`)
* Improvement: Included child needs inside their parent need for :ref:`needflow`.
  (:issue:`714`)
* Improvement: Supported generate need ID from title with :ref:`needs_id_from_title`.
  (:issue:`692`)
* Improvement: Supported download ``needs.json`` for :ref:`needimport`.
  (:issue:`715`)
* Bugfix: Fixed import() be included in needarch.
  (:issue:`730`)
* Bugfix: Needuml: uml() call circle leads to an exception :ref:`needarch_ex_loop`.
  (:issue:`731`)
* Improvement: needarch provide need() function to get "need data".
  (:issue:`732`)
* Improvement: needuml - flow() shall return plantuml text without newline.
  (:issue:`737`)
* Bugfix: Needuml used but "sphinxcontrib.plantuml" not installed leads to exception
  (:issue:`742`)
* Improvement: better documentation of mixing orientation and coloring in needs_extra_links
  (:issue:`764`)
* Bugfix: Needarch: Fixed import() function to work with new implemented flow() (#737).
  (:issue:`752`)
* Bugfix: Needtable: generate id for nodes.table
  (:issue:`434`)
* Improvement: Updated pantuml in test folder to same version as in doc folder
  (:issue:`765`)

.. _`release:1.0.2`:

1.0.2
-----

Released: 22.09.2022

* Improvement: Added support for variants handling for need options.
  (:issue:`671`)
* Improvement: Added Jinja support for need content via the :ref:`jinja_content` option.
  (:issue:`678`)
* Improvement: Added checks and warnings for :ref:`needimport` and :ref:`needs_external_needs`.
  (:issue:`624`)
* Improvement: Support for :ref:`needs_string_links` in :ref:`needtable`.
  (:issue:`535`)
* Improvement: Added ``key`` option for :ref:`needuml`.
* Bugfix: Removed default setting ``allowmixing`` for :ref:`needuml`.
  (:issue:`649`)
* Bugfix: Fixed the collapse button issue for needs including nested needs.
  (:issue:`659`)
* Bugfix: Fixed :ref:`needextract` filter options issue involved with :ref:`need_part`.
  (:issue:`651`)
* Improvement: Added ``save`` option for :ref:`needuml`.
* Improvement: Added builder :ref:`needumls_builder` and config option :ref:`needs_build_needumls` in ``conf.py``.
* Improvement: Added ``filter`` function for :ref:`needuml`.
* Improvement: Renamed jinja function ``need`` to ``flow`` for :ref:`needuml`.
* Improvement: Added directive :ref:`needarch`.
* Improvement: Added configuration option **needs_ide_snippets_id** to support custom need ID for :ref:`ide` snippets.
* Improvement: Provides jinja function :ref:`needarch_jinja_import` for :ref:`needarch` to execute :ref:`needuml_jinja_uml`
  automatically for all the links defined in the need :ref:`need_links` options.
* Improvement: Added configuration **needs_ide_directive_snippets** to support custom directive snippets for IDE features.
  (:issue:`640`)
* Bugfix: Updated pip install URLs in Dockerfile.
  (:issue:`673`)
* Improvement: Providing IDE features support for **ide_myst**.

.. _`release:1.0.1`:

1.0.1
-----

Released: 11.07.2022

* Notice: **Sphinx <5.0 is no longer supported.**
* Notice: **Docutils <0.18.1 is no longer supported.**
* Improvement: Provides :ref:`needuml` for powerful, reusable Need objects.
* Improvement: Provides :ref:`needreport` for documenting configuration used in a **Sphinx-Needs** project's **conf.py**.
* Improvement: Provides initial support for Sphinx-Needs IDE language features.
  (:pr:`584`)
* Improvement: Support snippet for auto directive completion for Sphinx-Needs IDE language features.
* Improvement: Added ``show_top_sum`` to :ref:`Needbar <needbar>` and make it possible to rotate the bar labels.
  (:issue:`516`)
* Improvement: Added ``needs_constraints`` option. Constraints can be set for individual needs and describe properties
  a need has to meet.
* Improvement: Added customizable link text of :ref:`Need <needref>`.
  (`#439 <https://github.com/useblocks/sphinx-needs/discussions/439>`_)
* Bugfix: Fixed lsp needs.json path check.
  (:issue:`603`,
  :issue:`633`)
* Bugfix: Support embedded needs in embedded needs.
  (:issue:`486`)
* Bugfix: Correct references in :ref:`needtables <needtable>` to be external or internal instead of always external.
* Bugfix: Correct documentation and configuration in :ref:`need_tags` to *list* type.
* Bugfix: Handle overlapping labels in :ref:`needpie`.
  (:issue:`498`)
* Bugfix: :ref:`needimport` uses source-folder for relative path calculation (instead of confdir).

.. _`release:0.7.9`:

0.7.9
-----

Released: 10.05.2022

* Improvement: Add permanent link layout function.
  (:issue:`390`)
* Improvement: Support for **Sphinx-Needs** Docker Image.
  (:issue:`531`)
* Bugfix: :ref:`needextract` not correctly rendering nested :ref:`needs <need>`.
  (:issue:`329`)

.. _`release:0.7.8`:

0.7.8
-----

Released: 29.03.2022

* Improvement: Provides line number info for needs node.
  (:issue:`499`)
* Bugfix: :ref:`needpie` causing a crash in some cases on newer matplotlib versions.
  (:issue:`513`,
  :issue:`517`)
* Bugfix: :ref:`needpie` takes need-parts in account for filtering.
  (:issue:`514`)
* Bugfix: Empty and invalid ``need.json`` files throw user-friendly exceptions.
  (:issue:`441`)

.. _`release:0.7.7`:

0.7.7
-----

Released: 04.03.2022

* Bugfix: ``need`` role supporting lower and upper IDs.
  (:issue:`508`)
* Bugfix: Correct image registration to support build via Sphinx API.
  (:issue:`505`)
* Bugfix: Correct css/js file registration on windows.
  (:issue:`455`)

.. _`release:0.7.6`:

0.7.6
-----

Released: 28.02.2022

* Improvement: :ref:`filter_func` support arguments.
  (:issue:`429`)
* Improvement: Adds :ref:`needs_build_json` config option to build ``needs.json`` in parallel to other output formats.
  (:issue:`485`)
* Improvement: Migrate tests to Pytest and Sphinx internal testing structure.
  (:issue:`471`)
* Bugfix: :ref:`needs_builder` supports incremental build (no doctree deletion).
  (:issue:`481`)
* Bugfix: :ref:`needs_external_needs` working with :ref:`role_need`.
  (:issue:`483`)

.. _`release:0.7.5`:

0.7.5
-----

Released: 21.01.2022

* Improvement: :ref:`needbar` is introduced
  (:issue:`452`)
* Improvement: :ref:`needs_external_needs` supports relative path for ``base_url``.
* Improvement: ``needs.json`` schema gets checked during a :ref:`needimport`
  (:issue:`456`)
* Improvement: Supports :ref:`filter_func` for :ref:`needpie`
  (:issue:`400`)
* Bugfix: Changed :ref:`needgantt` strftime format string according to C89 defined value.
  (:issue:`445`)
* Bugfix: :ref:`needpie` option :legend: is correctls rendered
  (:issue:`448`)
* Bugfix: :ref:`needpie` figures are closed after creation, to free memory and suppress matplotlib warning
  (:issue:`450`)
* Bugfix: Added implementation for simple_footer grid in Layouts Grids
  (:issue:`457`)
* Bugfix: Changed :ref:`needs_external_needs` Fix issue when loading needs from URL.
  (:issue:`459`)
* Bugfix: Changed :ref:`needs_external_needs` getting from URL was using parameter related to local file.
  (:issue:`458`)

.. _`release:0.7.4`:

0.7.4
-----

Released: 30.11.2021

* Improvement: Adds :ref:`needservice_debug` flag for :ref:`needservice`.
* Improvement: Better css table handling.
* Improvement: Adds :ref:`needtable_class` to :ref:`needtable` to set own css classes for tables.
  (:issue:`421`)
* Improvement: Adds :ref:`needs_string_links` to support easy string2link transformations.
  (:issue:`404`)
* Improvement: Adds :ref:`needtable_colwidths` to :ref:`needtable` directive, to allow the definition of column widths.
  (:issue:`402`)

.. _`release:0.7.3`:

0.7.3
-----

Released: 08.11.2021

* Improvement: Schema check for ``need.json`` files implemented.
* Improvement: New option for ``needtable`` and co: :ref:`filter_func`, which allows to reference and use python code
  as filter code from external files
  (:issue:`340`)
* Bugfix: Fixed :ref:`needs_builder` handling warnings about missing needs.json when :ref:`needs_file` not configured
  (:issue:`340`)
* Bugfix: unstable build with :ref:`needs_external_needs`
  (:issue:`399`)
* Bugfix: :ref:`needs_external_needs` reads external need status now and warnings gets not checked for
  :ref:`needs_external_needs`
  (:issue:`375`)

.. _`release:0.7.2`:

0.7.2
-----

Released: 08.10.2021

* Improvement: New config option :ref:`needs_builder_filter` to define a filter for the needs builder.
  (:issue:`342`)
* Improvement: Added option ``json_path`` for :ref:`needs_external_needs` to support external needs from local ``needs.json`` files.
  (:issue:`339`)
* Improvement: Providing :ref:`needs_table_classes` to allow to set custom table css classes, to better support
  themes like ReadTheDocs.
  (:issue:`305`)
* Improvement: Supporting user defined filter code function for :ref:`needs_warnings`
  (:issue:`345`)
* Improvement: Supporting caption for :ref:`needtable`
  (:issue:`348`)
* Improvement: New config option :ref:`needs_filter_data` to allow to use custom data inside a :ref:`filter_string`
  (:issue:`317`)
* Improvement: API to register warnings
  (:issue:`343`)
* Bugfix: Scrolling tables improved and ReadTheDocs Tables fixed
  (:issue:`305`)
* Bugfix: :ref:`needtable` need parts 'id' column is not linked
  (:issue:`336`)
* Bugfix: :ref:`needtable` need parts 'incoming' column is empty
  (:issue:`336`)
* Bugfix: :ref:`needs_warnings` not written to error log.
  (:issue:`344`)
* Improvement: Providing :ref:`needs_warnings_always_warn` to raise sphinx-warnings for each not passed :ref:`needs_warnings`.
  (:issue:`344`)
* Bugfix: :ref:`needimport` relative path not consistent to Sphinx default directives.
  (:issue:`351`)

.. _`release:0.7.1`:

0.7.1
-----

Released: 21.07.2021

* Improvement: Support for parallel sphinx-build when using ``-j`` option
  (:issue:`319`)
* Improvement: Better ``eval()`` handling for filter strings
  (:issue:`328`)
* Improvement: Internal :ref:`performance measurement <performance>` script
* Improvement: :ref:`Profiling support <profiling>` for selected functions

.. _`release:0.7.0`:

0.7.0
-----

Released: 06.07.2021

* Improvement: Providing :ref:`needs_external_needs` to allow usage and referencing of external needs.
  (:issue:`137`)
* Improvement: New directive :ref:`needextend` to modify or extend existing needs.
  (:issue:`282`)
* Improvement: Allowing :ref:`needtable_custom_titles` for :ref:`needtable`.
  (:issue:`299`)
* Bugfix: :ref:`needextend` does not support usage of internal options.
  (:issue:`318`)
* Bugfix: :ref:`needtable` shows attributes with value ``False`` again.
* Bugfix: ``:hide:`` and ``:collapse: True`` are working inside :ref:`needimport`.
  (:issue:`284`,
  :issue:`294`)
* Bugfix: :ref:`needpie` amount labels get calculated correctly.
  (:issue:`297`)

.. _`release:0.6.3`:

0.6.3
-----

Released: 18.06.2021

* Improvement: Dead links (references to not found needs) are supported and configurable by :ref:`allow_dead_links`.
  (:issue:`116`)
* Improvement: Introducing :ref:`need_func` to execute :ref:`dynamic_functions` inline.
  (:issue:`133`)
* Improvement: Support for :ref:`!multiline_option` in templates.
* Bugfix: needflow: links  for need-parts get correctly calculated.
  (:issue:`205`)
* Bugfix: CSS update for ReadTheDocsTheme to show tables correctly.
  (:issue:`263`)
* Bugfix: CSS fix for needtable :ref:`needtable_style_row`.
  (:issue:`195`)
* Bugfix: ``current_need`` var is accessible in all need-filters.
  (:issue:`169`)
* Bugfix: Sets defaults for color and style of need type configuration, if not set by user.
  (:issue:`151`)
* Bugfix: :ref:`needtable` shows horizontal scrollbar for tables using datatables style.
  (:issue:`271`)
* Bugfix: Using ``id_complete`` instead of ``id`` in filter code handling.
  (:issue:`156`)
* Bugfix: Dynamic Functions registration working for external extensions.
  (:issue:`288`)

.. _`release:0.6.2`:

0.6.2
-----

Released: 30.04.2021

* Improvement: Parent needs of nested needs get collected and are available in filters.
  (:issue:`249`)
* Bugfix: Copying static files during sphinx build is working again.
  (:issue:`252`)
* Bugfix: Link function for layouts setting correct text.
  (:issue:`251`)

.. _`release:0.6.1`:

0.6.1
-----

Released: 23.04.2021

* Support: Removes support for Sphinx version <3.0 (Sphinx 2.x may still work, but it gets not tested).
* Improvement: Internal change to poetry, nox and github actions.
  (:issue:`216`)
* Bugfix: Need-service calls get mocked during tests, so that tests don't need reachable external services any more.
* Bugfix: No warning is thrown any more, if :ref:`needservice` can't find a service config in **conf.py**
  (:issue:`168`)
* Bugfix: Needs nodes get ``ids`` set directly, to avoid empty ids given by sphinx or other extensions for need-nodes.
  (:issue:`193`)
* Bugfix: :ref:`needimport` supports extra options and extra fields.
  (:issue:`227`)
* Bugfix: Checking for ending ``/`` of given github api url.
  (:issue:`187`)
* Bugfix: Using correct indention for pre and post_template function of needs.
* Bugfix: Certain log message don't use python internal ``id`` any more.
  (:issue:`225`)
* Bugfix: JS-code for meta area collapse is working again.
  (:issue:`242`)

.. _`release:0.6.0`:

0.6.0
-----

* Improvement: Directive :ref:`needservice` added, which allow to include data from external services like Jira or github.
  See also :ref:`services`
  (:issue:`163`)
* Improvement: :ref:`github_service` added to fetch issues, pr or commits from GitHub or GitHub Enterprise.
* Bugfix: Role :ref:`role_need_outgoing` shows correct link instead of *None*
  (:issue:`160`)

.. _`release:0.5.6`:

0.5.6
-----

* Bugfix: Dynamic function registration via API supports new internal function handling
  (:issue:`147`)
* Bugfix: Deactivated linked gantt elements in :ref:`needgantt`, as PlantUML does not support them in its
  latest version (not beta).

.. _`release:0.5.5`:

0.5.5
-----

* Improvement: Added :ref:`needsequence` directive. (:issue:`144`)
* Improvement: Added :ref:`needgantt` directive. (:issue:`146`)
* Improvement: Added two new need-options: :ref:`need_duration` and :ref:`need_completion`
* Improvement: Configuration option :ref:`needs_duration_option` and :ref:`needs_completion_option` added
* Bugfix: Using of `tags.has() <https://www.sphinx-doc.org/en/master/usage/configuration.html#conf-tags>`_ in
  **conf.py** does not raise an exception any more. (:issue:`142`)
* Improvement: Clean up of internal configuration handling and avoiding needs_functions to get pickled by sphinx.

.. _`release:0.5.4`:

0.5.4
-----

* Improvement: Added options :ref:`need_pre_template` and :ref:`need_post_template` for needs. (:issue:`139`)
* Bugfix: Setting correct default value for :ref:`needs_statuses` (:issue:`136`)
* Bugfix: Dynamic functions can be used in links (text and url) now.

.. _`release:0.5.3`:

0.5.3
-----

* Improvement: Added ``transparent`` for transparent background to needflow configurations.
* Improvement: :ref:`needflow` uses directive argument as caption now.
* Improvement: Added option :ref:`needflow_align` to align needflow images.
* Improvement: Added option :ref:`needflow_scale` to scale needflow images. (:issue:`127`)
* Improvement: Added option :ref:`needflow_highlight` to :ref:`needflow`. (:issue:`128`)
* Improvement: :ref:`need_count` supports :ref:`ratio calculation <need_count_ratio>`. (:issue:`131`)
* Improvement: :ref:`needlist`, :ref:`needtable` and :ref:`needflow` support :ref:`filter_code`. (:issue:`132`)
* Improvement: :ref:`needflow` caption is a link to the original image file. (:issue:`129`)
* Bugfix: :ref:`need_template` can now be set via :ref:`needs_global_options`.
* Bugfix: Setting correct urls for needs in :ref:`needflow` charts.
* Bugfix: Setting correct image candidates (:issue:`134`)

.. _`release:0.5.2`:

0.5.2
-----

* Improvement: **Sphinx-Needs** configuration gets checked before build. (:issue:`118`)
* Improvement: ``meta_links_all`` :ref:`layout function <layout_functions>` now supports an exclude parameter
* Improvement: :ref:`needflow`'s :ref:`connection line and arrow type <needflow_style_start>` can be configured.
* Improvement: Configurations added for :ref:`needflow`. Use :ref:`needs_flow_configs` to define them and :ref:`needflow_config` for activation.
* Improvement: :ref:`needflow` option :ref:`needflow_debug` added, which prints the generated PlantUML code after the flowchart.
* Improvement: Supporting Need-Templates by providing need option :ref:`need_template` and
  configuration option :ref:`needs_template_folder`. (:issue:`119`)
* Bugfix: :ref:`needs_global_options` handles None values correctly. ``style`` can now be set.
* Bugfix: :ref:`needs_title_from_content` takes ``\n`` and ``.`` as delimiter.
* Bugfix: Setting css-attribute ``white-space: normal`` for all need-tables, which is set badly in some sphinx-themes.
  (Yes, I'm looking at you *ReadTheDocs theme*...)
* Bugfix: ``meta_all`` :ref:`layout function <layout_functions>` also outputs extra links and the ``no_links``
  parameter now works as expected
* Bugfix: Added need-type as css-class back on need. Css class name is ``needs_type_(need_type attribute)``.
  (:issue:`124`)
* Bugfix: Need access inside list comprehensions in :ref:`filter_string` is now working.

.. _`release:0.5.1`:

0.5.1
-----

* Improvement: Added :ref:`needextract` directive to mirror existing needs for special outputs. (:issue:`66`)
* Improvement: Added new styles ``discreet`` and ``discreet_border``.
* Bugfix: Some minor css fixes for new layout system.

.. _`release:0.5.0`:

0.5.0
-----

* Improvement: Introduction of needs :ref:`layouts_styles`.
* Improvement: Added config options :ref:`needs_layouts` and :ref:`needs_default_layout`.
* Improvement: Added :ref:`needpie` which draws pie-charts based on :ref:`filter_string`.
* Improvement: Added config option :ref:`needs_warnings`. (:issue:`110`)
* Bugfix: Need css style name is now based on need-type and not on the longer, whitespace-containing type name.
  Example: ``need-test`` instead of not valid ``need-test case``. (:issue:`108`)
* Bugfix: No more exception raise if ``copy`` value not set inside :ref:`needs_extra_links`.
* Improvement: Better log message, if required id is missing. (:issue:`112`)
* Removed: Configuration option :ref:`!needs_collapse_details`. This is now realized by :ref:`layouts`.
* Removed: Configuration option :ref:`!needs_hide_options`. This is now realized by :ref:`layouts`.
* Removed: Need option :ref:`!need_hide_status`. This is now realized by :ref:`layouts`.
* Removed: Need option :ref:`!need_hide_tags`. This is now realized by :ref:`layouts`.

**WARNING**: This version changes a lot the html output and therefore the needed css selectors. So if you are using
custom css definitions you need to update them.

.. _`release:0.4.3`:

0.4.3
-----

* Improvement: Role :ref:`role_need` supports standard sphinx-ref syntax. Example: ``:need:`custom name <need_id>```
* Improvement: Added :ref:`global_option_filters` to set values of global options only under custom circumstances.
* Improvement: Added sorting to :ref:`needtable`. See :ref:`needtable_sort` for details.
* Improvement: Added dynamic function :ref:`links_content` to calculated links to other needs automatically from need-content.
  (:issue:`98`)
* Improvement: Dynamic function :ref:`copy` supports uppercase and lowercase transformation.
* Improvement: Dynamic function :ref:`copy` supports filter_string.
* Bugfix: Fixed corrupted :ref:`dynamic_functions` handling for ``tags`` and other list options.
  (:issue:`100`)
* Bugfix: Double entries for same need in :ref:`needtable` fixed. (:issue:`93`)

.. _`release:0.4.2`:

0.4.2
-----

* Improvement: Added ``signature`` information to need-object. Usable inside :ref:`filter_string`.
  Mainly needed by `Sphinx-Test-Reports <https://sphinx-test-reports.readthedocs.io/en/latest/>`_ to link imported
  test cases to needs documented by
  `sphinx-autodoc <https://www.sphinx-doc.org/en/master/usage/extensions/autodoc.html>`_.

.. _`release:0.4.1`:

0.4.1
-----

* Improvement: Added :ref:`need_style` option to allow custom styles for needs.
* Improvement: Added :ref:`needtable_style_row` option to allow custom styles for table rows and columns.

.. _`release:0.4.0`:

0.4.0
-----

* Improvement: Provides API for other sphinx-extensions. See :ref:`api` for documentation.
* Improvement: Added :ref:`support` page.
* Bugfix: Fixed deprecation warnings to support upcoming Sphinx3.0 API.

.. _`release:0.3.15`:

0.3.15
------

* Improvement: In filter operations, all needs can be accessed  by using keyword ``needs``.
* Bugfix: Removed prefix from normal needs for needtable (:issue:`97`)

.. _`release:0.3.14`:

0.3.14
------

* Improvement: Added config option :ref:`needs_role_need_max_title_length` to define the maximum title length of
  referenced needs. (:issue:`95`)

.. _`release:0.3.13`:

0.3.13
------

* Bugfix: Filters on needs with ``id_parent`` or ``id_complete`` do not raise an exception any more and filters
  gets executed correctly.

.. _`release:0.3.12`:

0.3.12
------

* Improvement: Tables can be sorted by any alphanumeric option. (:issue:`92`)
* Improvement: :ref:`need_part` are now embedded in their parent need, if :ref:`needflow` is used. (:issue:`83`)
* Bugfix: Links to :ref:`need_part` are no longer rendered to parent need, instead the link goes directly to the need_part. (:issue:`91`)
* Bugfix: Links in :ref:`needflow` get shown again by default (:issue:`90`)

.. _`release:0.3.11`:

0.3.11
------

* Improvement: Added config option :ref:`needs_extra_links` to define additional link types like *blocks*, *tested by* and more.
  Supports also style configuration and custom presentation names for links.
* Improvement: Added :ref:`!export_id` option for filter directives to export results of filters to ``needs.json``.
* Improvement: Added config option :ref:`needs_flow_show_links` and related needflow option :ref:`needflow_show_link_names`.
* Improvement: Added config option :ref:`needs_flow_link_types` and related needflow option :ref:`needflow_link_types`.
* Bugfix: Unicode handling for Python 2.7 fixed. (:issue:`86`)

.. _`release:0.3.10`:

0.3.10
------

* Bugfix: **type** was missing in output of builder :ref:`needs_builder` (:issue:`79`)
* Bugfix: **needs_functions** parameter in *conf.py* created a sphinx error, if
  containing python methods. Internal workaround added, so that usage of own
  :ref:`dynamic_functions` stays the same as in prior versions (:issue:`78`)

.. _`release:0.3.9`:

0.3.9
-----

* Bugfix: Grubby tag/link strings in needs, which define empty links/tags, produce a warning now.
* Bugfix: Better logging of document location, if a filter string is not valid.
* Bugfix: Replaced all print-statements with sphinx warnings.

.. _`release:0.3.8`:

0.3.8
-----

* Improvement: :ref:`need_part` has now attributes ``id_parent`` and ``id_complete``, which can be referenced
  in :ref:`filter_string`.
* Improvement: :ref:`needtable` supports presentation of filtered :ref:`need_part` (without showing parent need).

.. _`release:0.3.7`:

0.3.7
-----

* Improvement: :ref:`filter_string` now supports the filtering of :ref:`need_part`.
* Improvement: The ID of a need is now printed as link, which can easily be used for sharing. (:issue:`75`)
* Bugfix: Filter functionality in different directives are now using the same internal filter function.
* Bugfix: Reused IDs for a :ref:`need_part` are now detected and a warning gets printed. (:issue:`74`)

.. _`release:0.3.6`:

0.3.6
-----

* Improvement: Added needtable option :ref:`needtable_show_parts`.
* Improvement: Added configuration option :ref:`needs_part_prefix`.
* Improvement: Added docname to output file of builder :ref:`needs_builder`
* Bugfix: Added missing needs_import template to MANIFEST.ini.

.. _`release:0.3.5`:

0.3.5
-----

* Bugfix: A :ref:`need_part` without a given ID gets a random id based on its content now.
* Bugfix: Calculation of outgoing links does not crash, if need_parts are involved.

.. _`release:0.3.4`:

0.3.4
-----

* Bugfix: Need representation in PDFs were broken (e.g. all meta data on one line).

.. _`release:0.3.3`:

0.3.3
-----

* Bugfix: Latex and Latexpdf are working again.

.. _`release:0.3.2`:

0.3.2
-----

* Bugfix: Links to parts of needs (:ref:`need_part`) are now stored and presented as *links incoming* of target link.

.. _`release:0.3.1`:

0.3.1
-----

* Improvement: Added dynamic function :ref:`check_linked_values`.
* Improvement: Added dynamic function :ref:`calc_sum`.
* Improvement: Added role :ref:`need_count`, which shows the amount of found needs for a given filter-string.
* Bugfix: Links to :ref:`need_part` in :ref:`needflow` are now shown correctly as extra line between
    need_parts containing needs.
* Bugfix: Links to :ref:`need_part` in :ref:`needtable` are now shown and linked correctly in tables.

.. _`release:0.3.0`:

0.3.0
-----

* Improvement: :ref:`dynamic_functions` are now available to support calculation of need values.
* Improvement: :ref:`needs_functions` can be used to register and use own dynamic functions.
* Improvement: Added :ref:`needs_global_options` to set need values globally for all needs.
* Improvement: Added :ref:`!needs_hide_options` to hide specific options of all needs.
* Bugfix: Removed needs are now deleted from existing needs.json (:issue:`68`)
* Removed: :ref:`!needs_template` and :ref:`!needs_template_collapse` are no longer supported.

.. _`release:0.2.5`:

0.2.5
-----

* Bugfix: Fix for changes made in 0.2.5.

.. _`release:0.2.4`:

0.2.4
-----

* Bugfix: Fixed performance issue (:issue:`63`)

.. _`release:0.2.3`:

0.2.3
-----

* Improvement: Titles can now be made optional.  See :ref:`needs_title_optional`. (:issue:`49`)
* Improvement: Titles be auto-generated from the first sentence of a requirement.  See :ref:`needs_title_from_content` and :ref:`title_from_content`. (:issue:`49`)
* Improvement: Titles can have a maximum length.  See :ref:`needs_max_title_length`. (:issue:`49`)

.. _`release:0.2.2`:

0.2.2
-----

* Improvement: The sections, to which a need belongs, are now stored, filterable and exported in ``needs.json``. See updated :ref:`option_filter`. (:pr:`53` )
* Improvement: Project specific options for needs are supported now. See :ref:`needs_extra_options`. (:pr:`48` )
* Bugfix: Logging fixed (:issue:`50` )
* Bugfix: Tests for custom styles are now working when executed with all other tests (:pr:`47`)

.. _`release:0.2.1`:

0.2.1
-----

* Bugfix: Sphinx warnings fixed, if need-collapse was used. (:issue:`46`)
* Bugfix: dark.css, blank.css and common.css used wrong need-container selector. Fixed.

.. _`release:0.2.0`:

0.2.0
-----

* Deprecated: ``needfilter`` is replaced by :ref:`needlist`, :ref:`needtable` or :ref:`needflow`. Which support additional options for related layout.
* Improvement: Added :ref:`needtable` directive.
* Improvement: Added `DataTables <https://datatables.net/>`_ support for :ref:`needtable` (including table search, excel/pdf export and dynamic column selection).
* Improvement: Added :ref:`needs_id_regex`, which takes a regular expression and which is used to validate given IDs of needs.
* Improvement: Added meta information shields on documentation page
* Improvement: Added more examples to documentation
* Bugfix: Care about unneeded separator characters in tags (:issue:`36`)
* Bugfix: Avoiding multiple registration of resource files (js, css), if sphinx gets called several times (e.g. during tests)
* Bugfix: Needs with no status shows up on filters (:issue:`45`)
* Bugfix: Supporting Sphinx 1.7 (:issue:`41`)

.. _`release:0.1.49`:

0.1.49
------

* Bugfix: Supporting plantuml >= 0.9 (:issue:`38`)
* Bugfix: need_outgoing does not crash, if given need-id does not exist (:issue:`32`)

.. _`release:0.1.48`:

0.1.48
------

* Improvement: Added configuration option :ref:`needs_role_need_template`.
* Bugfix: Referencing not existing needs will result in build warnings instead of a build crash.
* Refactoring: needs development files are stored internally under *sphinxcontrib/needs*, which is in sync with
    most other sphinxcontrib-packages.

.. _`release:0.1.47`:

0.1.47
------

* Bugfix: dark.css was missing in MANIFEST.in.
* Improvement: Better output, if configured needs_css file can not be found during build.

.. _`release:0.1.46`:

0.1.46
------

* Bugfix: Added python2/3 compatibility for needs_import.

.. _`release:0.1.45`:

0.1.45
------

* Bugfix: needs with no status are handled the correct way now.

.. _`release:0.1.44`:

0.1.44
------

* Bugfix: Import statements are checked, if Python 2 or 3 is used.

.. _`release:0.1.43`:

0.1.43
------

* Improvement: Added "dark.css" as style
* Bugfix: Removed "," as as separator of links in need presentation.

.. _`release:0.1.42`:

0.1.42
------

* Improvement: Added config parameter :ref:`needs_css`, which allows to set a css file.
* Improvement: Most need-elements (title, id, tags, status, ...) got their own html class attribute to support custom styles.
* Improvement: Set default style "modern.css" for all projects without configured :ref:`needs_css` parameter.

.. _`release:0.1.41`:

0.1.41
------

* Improvement: Added config parameters :ref:`needs_statuses` and :ref:`needs_tags` to allow only configured statuses/tags inside documentation.
* Bugfix: Added LICENSE file (MIT)

.. _`release:0.1.40`:

0.1.40
------

* Bugfix: Removed jinja activation

.. _`release:0.1.39`:

0.1.39
------

* Bugfix: Added missing needimport_template.rst to package
* Bugfix: Corrected version param of needimport

.. _`release:0.1.38`:

0.1.38
------

* Improvement: **:links:**, **:tags:** and other list-based options can handle "," as delimiter
    (beside documented ";"). No spooky errors are thrown any more if "," is used accidentally.

.. _`release:0.1.37`:

0.1.37
------

* Bugfix: Implemented 0.1.36 bugfix also for ``needfilter`` and :ref:`needimport`.

.. _`release:0.1.36`:

0.1.36
------

* Bugfix: Empty **:links:** and **:tags:** options for :ref:`need` raise no error during build.

.. _`release:0.1.35`:

0.1.35
------

* Improvement/Bug: Updated default node_template to use less space for node parameter representation
* Improvement: Added **:filter:** option to :ref:`needimport` directive
* Bugfix: Set correct default value for **need_list** option. So no more warnings should be thrown during build.
* Bugfix: Imported needs gets sorted by id before adding them to the related document.

.. _`release:0.1.34`:

0.1.34
------

* Improvement: New option **tags** for :ref:`needimport` directive
* Bugfix: Handling of relative paths in needs builder

.. _`release:0.1.33`:

0.1.33
------

* New feature: Directive :ref:`needimport` implemented
* Improvement: needs-builder stores needs.json for all cases in the build directory (like _build/needs/needs.json) (See `issue <https://github.com/useblocks/sphinx-needs/issues/9>`_)
* Bugfix: Wrong version in needs.json, if an existing needs.json got imported
* Bugfix: Wrong need amount in initial needs.json fixed

.. _`release:0.1.32`:

0.1.32
------

* Bugfix: Setting correct working directory during conf.py import
* Bugfix: Better config handling, if Sphinx builds gets called multiple times during one single python process. (Configs from prio sphinx builds may still be active.)
* Bugifx: Some clean ups for using Sphinx >= 1.6

.. _`release:0.1.31`:

0.1.31
------

* Bugfix: Added missing dependency to setup.py: Sphinx>=1.6

.. _`release:0.1.30`:

0.1.30
------

* Improvement: Builder :ref:`needs_builder` added, which exports all needs to a json file.

.. _`release:0.1.29`:

0.1.29
------

* Bugfix: Build has crashed, if sphinx-needs was loaded but not a single need was defined.

.. _`release:0.1.28`:

0.1.28
------

* Bugfix: Added support for multiple sphinx projects initialisations/builds during a single python process call.
    (Reliable sphinx-needs configuration separation)

.. _`release:0.1.27`:

0.1.27
------

* New config: :ref:`needs_show_link_type`
* New config: :ref:`needs_show_link_title`

.. _`release:0.1.26`:

0.1.26
------

* Bugfix: Working placement of "," for links list produced by roles :ref:`role_need_outgoing`
    and :ref:`role_need_incoming`.

.. _`release:0.1.25`:

0.1.25
------

* Restructured code
* Restructured documentation
* Improvement: Role :ref:`role_need_outgoing` was added to print outgoing links from a given need
* Improvement: Role :ref:`role_need_incoming` was added to print incoming links to a given need

.. _`release:0.1.24`:

0.1.24
------

* Bugfix: Reactivated jinja execution for documentation.

.. _`release:0.1.23`:

0.1.23
------

* Improvement: :ref:`complex filter <filter>` for needfilter directive supports :ref:`regex searches <re_search>`.
* Improvement: :ref:`complex filter <filter>` has access to nearly all need variables (id, title, content, ...)`.
* Bugfix: If a duplicated ID is detected an error gets thrown.

.. _`release:0.1.22`:

0.1.22
------

* Improvement: needfilter directives supports complex filter-logic by using parameter :ref:`filter`.

.. _`release:0.1.21`:

0.1.21
------

* Improvement: Added word highlighting of need titles in linked pages of svg diagram boxes.

.. _`release:0.1.20`:

0.1.20
------

* Bugfix for custom needs_types: Parameter in conf.py was not taken into account.

.. _`release:0.1.19`:

0.1.19
------

* Added configuration parameter :ref:`needs_id_required`.
* Backwards compatibility changes:
* Reimplemented **needlist** as alias for ``needfilter``
* Added *need* directive/need as part of the default :ref:`needs_types` configuration.

.. _`release:0.1.18`:

0.1.18
------

**Initial start for the changelog**

* Free definable need types (Requirements, Bugs, Tests, Employees, ...)
* Allowing configuration of needs with a
* directive name
* meaningful title
* prefix for generated IDs
* color
* Added **needfilter** directive
* Added layouts for needfilter:
* list (default)
* table
* diagram (based on plantuml)
* Integrated interaction with the activated plantuml sphinx extension
* Added role **need** to create a reference to a need by giving the id
