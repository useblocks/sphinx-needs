.. _changelog:

Changelog
=========

Unreleased
----------

- ‼️ The output of a template (a declared template directive or ``ub-template``) publishes
  only files under the source directory. An image, a figure, a video or a download (in MyST
  also a link to a file) whose path leaves it, such as ``../../private/a.png`` or ``//etc/hosts``, was
  copied into the site, though the path may come from data. Now it is left out, a download
  keeping its text, and reported as ``ub_directives.template_output_reads_file``, which
  fails a build run with ``-W``. A path written whole in the directive's body on the page is
  still allowed. Otherwise move the file under the source directory, or link it there and
  name it through the link. On a page of sphinx-mounts the mount's folders, and what its
  ``path_check_allow`` names, take the place of the source directory; with a sphinx-mounts
  that has no ``sphinx_mounts.api.document_roots``, the page's own folder does. A picture
  that matplotlib's ``plot`` directive draws in the output is still shown when the page and
  the plot's script are inside the folder of ``conf.py``. Clean the
  build once: a page that is not read again keeps what it published.
  See :ref:`templates_files`
  (`#2760 <https://github.com/useblocks/sphinx-needs/pull/2760>`__,
  `#XXXX <https://github.com/useblocks/sphinx-needs/pull/XXXX>`__)

- 🐛 A directive of a Sphinx domain in the output of a template (``need:req``,
  ``py:function``, ``glossary``) runs once. It also ran while the output was only searched for a section
  title, so a need written ``need:req`` was refused because its id was already taken, by itself,
  and a description was reported as a duplicate. A ``need:req`` with ``:template:`` in the
  output is now refused as ``req`` with it is
  (`#2760 <https://github.com/useblocks/sphinx-needs/pull/2760>`__)

- ‼️ On a reStructuredText page the cells of a ``csv-table`` in the output of a template, and
  what a need in it gets from the project's default need template, are held to the rules of
  output. They passed as the page's own text: an ``include`` there printed the file, and a
  ``ub-template`` in a cell was expanded. Now such a directive renders nothing and is reported
  (``ub_directives.template_output_reads_file``, ``ub_directives.template_nested_expansion``),
  and so is an image or a download from outside. Read the file with ``{% include %}`` in
  the template of the directive, or write its text into the need template; a need that needs
  such a template can be written on the page instead of in a template's output
  (`#2760 <https://github.com/useblocks/sphinx-needs/pull/2760>`__)

- ‼️ On a reStructuredText page the output of a template is parsed on its own, as it is on a
  Markdown page and in ubCode, and no longer as if its lines stood on the page. A list at
  the end of the output and the page's own list after it are two lists (``#.`` starts at 1
  again); output that ends in ``::`` does not take quoted lines of the page as its
  literal block, and warns; and with docutils 0.22 or later a transition in a use inside
  ``only`` is an error, where it was kept with a warning. Text that must join the page's
  belongs in the template, or in the directive's body
  (`#2760 <https://github.com/useblocks/sphinx-needs/pull/2760>`__)

- 🐛 With Sphinx-Needs 9.5.0, which notes a need template as a dependency of the page, a need
  in the output of a template is no longer reported as
  ``ub_directives.template_reads_dependency`` where the project gives its needs a default
  need template
  (`#2760 <https://github.com/useblocks/sphinx-needs/pull/2760>`__)

- 🐛 A file that a reStructuredText page includes twice renders its template directives both
  times. The second copy's were reported as ``ub_directives.template_nested_expansion`` and
  rendered nothing
  (`#2760 <https://github.com/useblocks/sphinx-needs/pull/2760>`__)

.. _`release:0.3.0`:

0.3.0
-----

:Released: 2026-12-07

A ``ubproject.toml`` that ``extend``\ s another is read with the files it inherits from,
as ubCode reads it, so presets, template directives and contexts kept in a shared base are
registered in a Sphinx build too, and the ``ub_directives.extend_unsupported`` warning is
gone. Where it reads the variant data itself (sphinx-needs not loaded), variant data that
ub-project refuses now stops the build, where templates saw an empty ``var`` (the ‼️
entry). It requires ub-project 1.4.0 (``>=1.4.0,<2``), and its ``needs`` extra
Sphinx-Needs 9.4.0 (``>=9.4.0,<10``).

- ✨ The project file's ``extend`` chain is followed, through ub-project, and merged as ubCode
  merges it: each ``[parse]`` key (``directive_presets``, ``directive_templates``,
  ``template_contexts``, ``ub_template_enabled``) is taken whole from the nearest file that
  sets it, so presets, template directives and contexts kept in a shared base file are
  registered in a Sphinx build too, and a project's own ``[parse.directive_presets]``
  replaces the base's rather than adding to it. A finding about an inherited table is
  reported in the file that sets it; paths in the tables stay relative to the source
  directory. A cycle or a missing or invalid base is a configuration error, as an unreadable
  file is, and ``ub_directives.extend_unsupported``, which said the chain was not followed,
  is no longer emitted. A symlinked ``ubproject.toml`` follows ``extend`` from the link's own
  directory, as ubCode does, and every file of the chain is held to the types of these keys
  on its own, so a base's value of the wrong type is refused even where the project replaces it
  (`#2469 <https://github.com/useblocks/sphinx-needs/issues/2469>`__)

- ‼️ When this extension reads the variant data itself (sphinx-needs is not loaded), variant
  data that ub-project refuses stops the build with a configuration error naming the file and
  the key, as sphinx-needs refuses it when loaded, where the templates silently saw an empty
  ``var``. Newly refused, also without ``extend``: a missing or invalid ``data_file``, and a
  ``[needs] variant_data`` or ``variant_data_file`` of the wrong type beside a ``[variants]``
  table, as in ubCode. It follows ub-project, which now holds the location it does not read
  to its types
  (`#2469 <https://github.com/useblocks/sphinx-needs/issues/2469>`__)

.. _`release:0.2.0`:

0.2.0
-----

:Released: 2026-11-19

A preset may be based on a need type written as Sphinx-Needs 9.3.0 writes it, qualified
(``need:req``), and a new preset or template name starting with ``need:`` is refused, as
such names are kept for need types. Templates render with minijinja 3.1, so a value a
template builds itself may print differently, a ``.toml`` template context file is read as
TOML 1.1, a self-preset of a domain's directive applies, and ``ub-template :raw: HTML``
emits its output. It installs beside Sphinx-Needs 9.3.0 or later only (both render with
minijinja 3.1), which the ``needs`` extra now installs, and it requires ub-project 1.3.0
(``>=1.3.0,<2``).

- 🐛 A new preset or declared template directive whose name starts with ``need:`` (in any case) is now refused
  (``directive_preset_name_taken``, ``directive_template_invalid``), whether or not a need type of that name exists
  and whether or not sphinx-needs is loaded: ``need:<type>`` is always the need type's qualified directive, so a
  preset ``need:draft`` would be silently replaced the day a need type ``draft`` is added. Such a name was accepted
  before, and is now refused; name it without the prefix (``needle`` and other names without the colon are free).
  A self-preset ``need:<type>`` (named as its base, giving the need type defaults) and a preset whose ``base`` is
  ``need:<type>`` are unchanged
  (`#2538 <https://github.com/useblocks/sphinx-needs/pull/2538>`__)

- ✨ A preset's ``base`` may name a need type qualified, ``need:<type>``, as sphinx-needs now writes every need type
  (``.. need:req::``), and a new preset name ``need:<type>`` is taken by that need type as its bare name is. A bare
  ``base`` naming a need type whose bare directive is not the need (sphinx-needs' ``directive_name = "yield"`` or
  ``"qualified"``) is still that need type; a self-preset of that bare name is of the directive the name is
  (the other extension's under ``"yield"``; none under ``"qualified"``, so it is refused; and the domain's, under
  any value, where a ``std`` or primary-domain directive has the name, such as ``data``)
  (`#2507 <https://github.com/useblocks/sphinx-needs/pull/2507>`__)

- 🐛 A self-preset of a domain's directive (``base = "py:function"`` named ``py:function``, or ``need:req``) now applies
  its defaults in a Sphinx build; before, it was accepted and silently had no effect
  (`#2507 <https://github.com/useblocks/sphinx-needs/pull/2507>`__)

- ⬆️ Templates render with minijinja 3 (``minijinja>=3.0.5,<4``, which was ``~=2.15``), the series ubCode renders
  with; the template corpus both tools are held to is recorded against 3.0.5 **(changed output)**
  (`#2475 <https://github.com/useblocks/sphinx-needs/pull/2475>`__)

  A value a template builds itself prints differently: a list or map with Python's quoting (``['a']``),
  ``items`` pairs as tuples, ``tojson`` spaced as ``json.dumps`` spaces it, and ``round`` half to even. Context
  data prints as the engine prints its values, so ``{{ rows }}`` is ``[1, 'a']``, which was ``[1, "a"]``.
  The full list is in sphinx-needs' changelog entry for the same move.

- ⬆️ Templates render with minijinja 3.1 (``minijinja>=3.1.0,<4``, which was ``>=3.0.5,<4``); the template corpus
  is recorded against 3.1.0, no case in it moves, and one is added **(changed output)**
  (`#2500 <https://github.com/useblocks/sphinx-needs/pull/2500>`__)

  A value a template builds or tests itself can render differently: ``true`` and ``false`` compare and sort as
  ``1`` and ``0`` (``[true, 2, false, 1, 0]|sort`` is ``[False, 0, True, 1, 2]``), ``max`` and ``groupby`` keep the
  first of equal items, ``title`` and ``capitalize`` follow Unicode's case mappings, a map reverses, a negative
  repeat is empty, and ``replace`` takes a count. Under the strict undefined of a template directive, ``|join`` of
  an undefined name is ``template_render_error``, where it was empty. ``4 is divisibleby(0)`` and a slice with a
  negative step, which crashed the engine, are now an error and a result (``[1, 2, 3][5:0:-1]`` is ``[3, 2]``).
  The full list is in sphinx-needs' changelog entry for the same move.

  A render's fuel now also counts the bytes and items it makes, writes or scans, so it bounds memory as well as
  time; the heaviest render in the corpus uses under 0.5% of it.

  ``|length`` and ``|count`` of an undefined name stay ``template_render_error``: minijinja-py 3.1.0's own filters
  make it ``0`` under strict undefined too, so a template that names either filter is rendered a second time to find
  one, and the page keeps the first render's text. The template corpus pins it in a new case,
  ``dialect-undefined-length-is-an-error`` (546 cases). The second render is temporary: it goes once a minijinja-py
  release fixes `minijinja#1028 <https://github.com/mitsuhiko/minijinja/issues/1028>`__.

- ✨ A template context file ending in ``.toml`` (``[parse.template_contexts.<name>] file``) is
  read as TOML 1.1, through ub-project's ``loads_toml``, as ``ubproject.toml`` itself is: an
  inline table may span lines or end with a trailing comma, and a string may use the ``\e``
  and ``\xHH`` escapes. A file that does not parse is still ``template_context_invalid``,
  with the same wording around the parser's message. In the template corpus the four
  ``dx-toml-1-1-*`` cases, which expected TOML 1.0's refusal, now expect their renders
  (``1``, ``1``, ``4`` and ``A``) and no finding, and contract section 4.3 names TOML 1.1
  (`#2476 <https://github.com/useblocks/sphinx-needs/pull/2476>`__).

- 🐛 ``ub-template``'s ``:raw:`` format is read as the ``raw`` directive reads its argument, lower-cased with its
  whitespace collapsed, so ``:raw: HTML`` emits HTML where it rendered nothing; the template corpus pins it in a new
  case, ``ub-template-raw-format-is-normalised`` (547 cases)
  (`#2504 <https://github.com/useblocks/sphinx-needs/pull/2504>`__)

.. _`release:0.1.0`:

0.1.0
-----

:Released: 2026-11-04

The first release: define your own Sphinx directives without writing Python, in
``ubproject.toml`` or ``conf.py``. A directive preset is an existing directive under a name of
your own, with its options preset, or project-wide defaults for an existing one; a template
directive renders a Jinja template with its argument, options and body. With Sphinx-Needs
installed, which is optional, a preset may be based on a need type (Sphinx-Needs 9.2.0 or later,
which the ``needs`` extra installs) and every template sees the project's variant data as ``var``.

- The first release: directive presets (``[parse.directive_presets]``),
  declared template directives (``[parse.directive_templates]``) with template contexts
  (``[parse.template_contexts]``) and ``var``, and the ``ub-template`` directive
  (``[parse] ub_template_enabled``), read from ``ubproject.toml`` to the same contract ubCode implements.
- The same settings can be given in ``conf.py`` (``ub_directive_presets``, ``ub_directive_templates``,
  ``ub_template_contexts``, ``ub_template_enabled``); a key ``ubproject.toml`` sets wins whole, and
  ``-D ub_template_enabled=...`` wins over both. Only ``ubproject.toml`` is read by ubCode.
- A preset based on a need type needs sphinx-needs 9.2 or later: it takes exactly the options the need
  type's directive matches, read through sphinx-needs' public ``resolve_need_option``; with an older
  sphinx-needs it is refused (``directive_preset_unknown_base``).
- A ``needs`` extra installs a sphinx-needs that need-type presets work with (9.2 or later).
