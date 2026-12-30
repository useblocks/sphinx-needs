Changelog
=========

Unreleased
----------

Fixed
.....

- 🐛 ``test-file``, ``test-suite``, ``test-case`` and ``test-report`` written in the content
  of a need that Sphinx-Needs' ``needimport`` creates are not run, and draw nothing: they
  create needs, and Sphinx-Needs runs no such directive in an imported need's content, where
  the needs.json's records are the needs. Sphinx-Needs reports each once
  (``needs.import_nested``), whether the imported need is drawn or hidden, so a ``-W``
  build that imports such a file fails where it passed; add ``"needs.import_nested"`` to
  ``suppress_warnings`` to silence it. It takes the Sphinx-Needs release that adds
  ``generative_directive``; with an earlier one the directives run there as before
  (`#1320 <https://github.com/useblocks/sphinx-needs/issues/1320>`__,
  `#2658 <https://github.com/useblocks/sphinx-needs/issues/2658>`__).

- 🐛 Each Sphinx application accepts exactly its own :ref:`tr_extra_options` on
  ``test-file``, ``test-suite`` and ``test-case``. They were written into the directive
  classes, which every later application in the same Python process shared, so a second
  build in one process -- a test suite, a tool running several builds -- accepted an
  option an earlier build had configured and its own did not, where it reports
  ``unknown option``. Each application now registers directives of its own
  (`#2643 <https://github.com/useblocks/sphinx-needs/issues/2643>`__).

.. _`release:4.1.0`:

4.1.0
-----

:Released: 07.12.2026

``tr_link`` can link a test to a need part: with ``include_parts=True`` every need's parts are compared too, and a
part that matches is linked by its address. A ``ubproject.toml`` that ``extend``\ s a base file is read with it, so
a ``[test_reports]`` kept in a shared base applies. Nothing changes without either. This release requires
Sphinx-Needs 9.4.0 (``>=9.4.0,<10``) and ub-test-reports 2.1.0 (``>=2.1.0,<3``).

New and Improved
................

- ✨ ``tr_link`` takes ``include_parts``: with
  ``[[tr_link('case_name', 'id_complete', include_parts=True)]]``, the need parts of every
  need are compared too, a part's option read as the part answers a filter (its own ``id`` and
  ``id_complete``, its text as ``content`` and ``title``, no ``parent_need``, its need's
  value of every other option), and a part that
  matches is linked by its address, ``<need id>.<part id>``
  (`#1955 <https://github.com/useblocks/sphinx-needs/issues/1955>`__). It is given by name: a
  third positional argument is ignored, as it always was. Without it, nothing changes. The
  :doc:`functions` page now says which argument is read where -- the first on the need the
  call is in, the second on every need, that need included
  (`#2567 <https://github.com/useblocks/sphinx-needs/pull/2567>`__).

- ✨ A ``ubproject.toml`` that ``extend``\ s a base file is read with it (through
  ub-test-reports), so the build applies a ``[test_reports]`` kept in a shared base, where
  it was silently missed, and resolves a relative ``rootdir`` or ``report_template`` set
  there at the base's directory
  (`#2469 <https://github.com/useblocks/sphinx-needs/issues/2469>`__); the ``Applied ...
  from`` line names the file each key came from. See :ref:`tr_declarative`.

.. _`release:4.0.0`:

4.0.0
-----

:Released: 04.11.2026

Every test need now records where it comes from -- the report, its place in it, the test's file and line -- so
Sphinx-Needs' ``c.source`` filters select the needs of one report; a test case read from a plain
``pytest --junitxml`` report is on the test's own line, where it was one line early, and :ref:`tr_line_base` says
what a report's lines count from; Google Test's parameters reach ``case_parameter``; and an edited report is read
again in an incremental build. A major release, because three changes need migrating, each with its migration in
its ‼️ entry: each field is declared on the need types that carry it, so a need type of your own that sets
``case_name`` or ``classname`` names it in its ``needs_types`` entry
(`#2372 <https://github.com/useblocks/sphinx-needs/issues/2372>`__, under *Changed*); a pytest case's
``case_line`` is one more than before (`#2381 <https://github.com/useblocks/sphinx-needs/issues/2381>`__, and
"Upgrading" below); and a :ref:`tr_extra_options` name that is a Sphinx-Needs core field no option can set is a
configuration error. The pre-3.0 ``sphinxcontrib.test_reports`` names and the ``sphinx`` / ``pytest`` extras are not
among them: they keep working, with their warnings, until 5.0, a release later than 3.0.0 announced. A case with no
source file, line or parameter holds ``null`` where it held ``""``, so a filter written ``case_line == ''`` is
written ``case_line is None``. This release requires Sphinx-Needs 9.2.0 (``>=9.2.0,<10``) and ub-test-reports
2.0.0 (``>=2.0.0,<3``).

New and Improved
................

- ✨ A need of a ``test-file``, ``test-suite`` or ``test-case`` -- written by hand, from
  ``:auto_suites:`` / ``:auto_cases:`` or generated by a ``test-report`` -- records where it
  comes from, for Sphinx-Needs' model of a need's source: the report it was read from (with
  the element's place in it: its suites from the top-level one down, the ``classname`` and
  the case, a parameter beside it), the test's source file as the report gives it, for a
  test case, and the page the directive is written on. The record is provisional and
  reaches no ``needs.json``; it adds no field.
  The test's file carries the test's line where the report's base is known (see the ‼️
  entry below), and no line where it is not, and its language, named by its suffix
  (``python``, ``cpp``, ``java``, ...; for a suffix sphinx-codelinks traces, the name it
  gives), or none for a suffix not known. The first build after upgrading reads every page
  once (the extension's ``env_version`` is now 3).

- ✨ :ref:`tr_line_base` (``line_base`` in ``[test_reports]``): what the ``line`` of a report
  without a line-base mark counts from, ``"auto"`` (the default, the rule below), ``0`` or
  ``1`` (`#2381 <https://github.com/useblocks/sphinx-needs/issues/2381>`__). ``-D`` wins
  over the file, as for every bridged value; any other value stops the build with a
  configuration error.

Fixed
.....

- 🐛 A :ref:`tr_extra_options` name matches a directive option ignoring case in MyST too, as
  it did in reStructuredText (#2115): with ``tr_extra_options = ["TestType"]``, MyST's
  ``:TestType:`` -- the configured spelling itself -- was an unknown option and its value
  lost, and only ``:testtype:`` worked. Any case now lands under ``TestType``, on the
  directive and the suites and cases its ``:auto_suites:`` / ``:auto_cases:`` create. Where
  MyST writes one extra option twice in two cases, the one in lower case, else the first
  written, keeps its value and the other is a ``test_reports.option_invalid`` warning. A name
  equal ignoring case to a field the directives set themselves (``Result``) is now refused
  with the configuration error an equal name is; one equal ignoring case to another
  Sphinx-Needs field or link type is refused by Sphinx-Needs' own check. The directives' own
  options are matched by myst-parser exactly, as before. The build-start line for a name with
  capitals now says it is matched in any case.

- ‼️ A test case read from a plain ``pytest --junitxml`` report is on the test's own line:
  pytest counts the ``line`` attribute from 0, and its ``case_line`` was one line early --
  usually a blank line, or ``class TestX:`` for a method
  (`#2381 <https://github.com/useblocks/sphinx-needs/issues/2381>`__). It is now one more
  than before, in every ``test-file``, ``test-suite`` (``:auto_cases:``), ``test-case`` and
  ``test-report``. Reports of the ub-test-reports pytest plugin, which now marks them as
  counting from 1, and Google Test's keep their lines; any other report's line is read as
  written. The record of where a test need comes from gives the test file's line where the
  report's base is known (:ref:`pytest_line_base` has the rule), and no line where it is
  not. No id moves. The first build after the upgrade reads every page again, once. See
  "Upgrading" below.

- 🐛 A Google Test case's parameter reaches its need: ``case_parameter`` holds a
  value-parameterised case's ``value_param`` (``1``, ``(1, 2)``), a typed case's
  ``type_param`` (``int``), or, for a test registered with both through
  ``testing::RegisterTest``, the type first (``int, 42``), each verbatim, where it held no
  value for any Google Test case
  (`#2390 <https://github.com/useblocks/sphinx-needs/issues/2390>`__). The record of where
  the need comes from names the same parameter beside the case. ``case_name`` keeps the name
  as given (``Value/0``), and no id moves.

- 🐛 A need's ``lineno`` is the line its directive is written on. A need a ``test-report``
  generates -- its ``test-file``, suites and cases -- recorded its line in the expanded
  input, a line the page does not have (``defined at index:44`` in the warning about a
  second need of its id, on a ten-line page), and now records the ``test-report``'s own
  line (`#2209 <https://github.com/useblocks/sphinx-needs/issues/2209>`__). Every test need
  after ``rst_prolog`` or in an included file recorded the parser's line, those lines
  counted, and now records its line in the file, as a Sphinx-Needs ``need`` directive
  does; a warning raised in a test need's own content names the line it is on, too. No id
  moves. The first build after the upgrade reads every page again, once.

- 🐛 Editing a custom ``tr_report_template`` re-reads each page that uses a
  ``test-report`` in an incremental build, so the template change reaches the generated
  HTML (`#2427 <https://github.com/useblocks/sphinx-needs/issues/2427>`__).

- 🐛 An edited test report is read again in an incremental build: every page a
  ``test-file``, ``test-suite``, ``test-case``, ``test-report``, ``test-results`` or
  ``test-env`` reads a report on depends on it, where an edit, even a renamed or removed
  case, re-read nothing and left the pages and the ``needs.json`` as they were until a full
  build (`#2424 <https://github.com/useblocks/sphinx-needs/issues/2424>`__). A report that is
  missing or cannot be read is a dependency too, so creating or fixing it re-reads its page;
  until a missing report exists, its page is read again (and warns again) on every build,
  as a ``needimport`` of a missing file is.

- 🐛 A :ref:`tr_extra_options` name that is a field the directives set themselves
  (``result``, ``time``, ``case_name``, ``cases``, ``passed``, ``title``, ...), or that
  :ref:`tr_file_option`, :ref:`tr_source_file_option` or :ref:`tr_source_line_option`
  names, is refused when the build starts, with an ``InvalidConfigurationError`` naming the
  option, as a name the directives read as an option of their own already is
  (`#2181 <https://github.com/useblocks/sphinx-needs/issues/2181>`__). On the directive that
  sets the field, the option ended the build with a bare ``TypeError`` (``add_need() got
  multiple values for keyword argument 'result'``), or, for ``case_file`` and ``case_line``,
  silently overrode the test's source location; on the others it set nothing (the field is
  not declared on their need type) or crashed the same way. ``style``, which only
  ``test-case`` sets, is not refused: it keeps setting the style of a ``test-file`` and a
  ``test-suite``, and a test case it would override refuses its need with the directive's
  warning, where it crashed. The same holds for ``extra_options`` in ``[test_reports]``. A
  report value of a name the directive sets (a ``tr_json_mapping`` key, say) refuses its
  need the same way, where it crashed the build too.

- ‼️ A :ref:`tr_extra_options` name that is a Sphinx-Needs core field no option can set --
  one that is neither a field of the field schema nor an argument of the need's creation,
  such as ``docname``, ``lineno`` or ``parts`` (which crashed the build) -- is refused when
  the build starts, with the same ``InvalidConfigurationError``. Eight of them built on
  master, where ``add_need`` took the option as its own keyword, and are now this
  configuration error: ``external_css`` and ``is_import`` set the need's value,
  ``is_external`` made the need external, ``constraints_passed`` was dropped with a
  ``DeprecationWarning``, and ``arch``, ``external_url``, ``sections`` and ``signature``
  were ignored. As a report value (a ``tr_json_mapping`` key) such a name refuses its need
  with the directive's warning. ``doctype`` and ``jinja_content`` keep reaching
  Sphinx-Needs as the need's own arguments; ``full_title`` and ``allow_type_coercion`` are
  fields, as every other extra option is (#2392), and ``full_title`` is still given as the
  need's full title.

- 🐛 A :ref:`tr_extra_options` name that is no field the directives set but one of
  Sphinx-Needs' own parameter names, such as ``state``, is an ordinary field: it ended the
  build with ``TypeError: add_need() got multiple values for keyword argument 'state'``
  (`#2392 <https://github.com/useblocks/sphinx-needs/issues/2392>`__). The directives create
  their needs through Sphinx-Needs' ``create_need``, which takes the fields and links as two
  mappings; this requires Sphinx-Needs 9.2.0, which adds it.

Changed
.......

- ⚠️ The four pre-3.0 names keep working, each with its warning, until **5.0**, a release later than
  3.0.0 announced: the extension ``sphinxcontrib.test_reports``, the pytest plugin
  ``sphinxcontrib.test_reports.pytest_plugin``, and the parser names
  ``sphinxcontrib.test_reports.junitparser`` and ``sphinxcontrib.test_reports.jsonparser``. So do
  the ``sphinx`` extra, accepted and ignored, and the ``pytest`` extra, a pass-through to
  ``ub-test-reports[pytest]``. The warnings now say the old names stop working in 5.0; rename them
  before then, as the 3.0.0 entry describes.

- 🔧 The directives' needs take their location as Sphinx-Needs' one ``NeedItemSource``,
  where they used its deprecated ``NeedItemSourceUnknown``. Requires Sphinx-Needs
  9.2.0, which adds ``NeedItemSource``.

- 🔧 The id a ``test-file``, ``test-suite`` or ``test-case`` gets without ``:id:`` is
  computed in this package, where it went through a private Sphinx-Needs helper
  (``_make_hashed_id``); every id is the one it was
  (`#2407 <https://github.com/useblocks/sphinx-needs/issues/2407>`__).

- ‼️ Each field is declared on the need types that carry it, no longer on every need
  (changed output; `#2372 <https://github.com/useblocks/sphinx-needs/issues/2372>`__): the
  counters on test files and test suites, ``suite`` on test suites and test cases, the case's own
  fields (``case``, ``case_name``, ``case_parameter``, ``classname``, ``time``, ``result``,
  ``result_text``, ``remote_url`` and the source location) on test cases, and the report path and
  the ``tr_extra_options`` on all three, through Sphinx-Needs' ``add_field(..., types=[...])``. A
  need of another type holds null in them, as before, but a value set there is now reported
  (``needs.undeclared_for_type``) and ignored, and a ``needextend`` setting one on such needs is refused
  (``needs.needextend``). **Migration:** a need type of your own that carries
  one -- a ``test`` need giving the ``case_name`` or ``classname`` a ``tr_link`` or a derived link
  type joins on -- names it in its ``needs_types`` entry, which declares it there too:
  ``[needs.types.test.fields.case_name]`` (or ``needs_types = {"test": {"fields": {"case_name":
  {}}}}`` in ``conf.py``); a ``needs_fields`` entry of the name is the field on every need type,
  as before. A ``needs_types`` entry naming ``testcase``, ``testsuite`` or ``testfile`` now
  narrows that type, where a bare one was ignored and a full one stopped the build. Requires
  Sphinx-Needs 9.2.0, the release with ``add_field``'s ``types``. See :ref:`tr_fields_per_type`.

- 👌 A test case the report gives no source file or line for, or that has no parameter, holds
  ``null`` in ``case_file``, ``case_line`` and ``case_parameter`` (or the fields
  ``tr_source_file_option`` and ``tr_source_line_option`` name), where it held ``""``
  (changed output; `#2372 <https://github.com/useblocks/sphinx-needs/issues/2372>`__). The fields
  were already declared nullable; pytest's default ``junit_family = xunit2`` writes no ``file``
  or ``line``, so on its reports every case changes. A filter written ``case_line == ''`` no
  longer matches such a case: write ``case_line is None`` (or ``not case_line``, which matches
  both) instead. Under ``needs_json_remove_defaults`` the three keys are now left out of the
  ``needs.json`` for such a case (null is their default), where ``""`` was written. The converter
  of ub-test-reports writes the same.

- 📚 The pytest plugin page says what pytest 9.2 changes for the deprecated
  ``-p sphinxcontrib.test_reports.pytest_plugin``: pytest applies its ``filterwarnings``
  while it loads the plugin, so the ``FutureWarning`` is reported in its warnings summary, a
  filter reaches it, and under ``filterwarnings = error`` it stops pytest -- as does a
  ``filterwarnings`` line naming the old module, whatever the ``-p`` line says. Nothing
  changes in the package.

Upgrading: test-case lines from pytest reports
..............................................

1. The lines of a plain ``pytest --junitxml`` report (``junit_family = xunit1``) are now the
   test's own line, one more than before: its need's ``case_line`` (or the field
   :ref:`tr_source_line_option` names). A filter or a link written against the old value
   (``case_line == "12"`` for a test on line 13) no longer finds that test: write the
   test's own line (``"13"``). This holds for every plain report with pytest 8.4 or later,
   and with any pytest for the default suite name ``pytest``; with an older pytest, a
   report whose suite ``junit_suite_name`` renamed is read as before (pytest names the
   root ``pytest tests`` only from 8.4.0).
2. The ub-test-reports pytest plugin now marks its reports, with the suite property
   ``ub_test_reports:line_base`` = ``1``; their lines are read as they are.
3. A report that already counts from 1 but carries no mark is read one line late: one
   written by an earlier version of the plugin (sphinx-test-reports 2.0.0 to 3.0.1,
   ub-test-reports 1.1.0 or earlier), or by another tool such as S-CORE's
   ``score_pytest``. Regenerate it with this version's plugin, or set
   ``tr_line_base = 1`` (``line_base = 1`` in ``[test_reports]``).
   A merged file that holds both plain pytest suites and suites of an earlier plugin cannot
   be read right by any one setting: regenerate it.
4. ub-test-reports' ``JUnitParser``, which ``sphinxcontrib.test_reports.junitparser``
   still names until 5.0, returns lines counted from 1 where it knows the report's base,
   and says so per test case when asked (``parse(line_base_known=True)``); a plain
   ``parse()`` gives the keys it always gave.

.. _`release:3.0.1`:

3.0.1
-----

:Released: 22.10.2026

A compatibility release beside sphinx-needs 9.1.0, which this version requires. ``tr_link`` declares what it
reads, so Sphinx-Needs computes its links before the built-in functions that read them; the package is typed
and its documentation site moved to furo. Nothing changes in the directives' options, the converter or the
pytest plugin.

Changed
.......

- 👌 ``tr_link`` declares what it reads -- the ``source_option`` of its own need and the
  ``target_option`` of every need -- so Sphinx-Needs computes its links in order, with its
  built-in functions: a ``links_from_filter``, a derived ``links`` or ``union`` link type
  or any other built-in function reading them holds them, where each read them empty,
  silently (`#2354 <https://github.com/useblocks/sphinx-needs/issues/2354>`__,
  `#2366 <https://github.com/useblocks/sphinx-needs/pull/2366>`__). It is declared
  with ``sphinx_needs.api.reads`` where that exists; an older Sphinx-Needs computes it as
  before, so the floor on Sphinx-Needs is unchanged. A ``target_option`` naming the link type the call
  fills is now a ``needs.derive_cycle``, and a ``source_option`` or ``target_option``
  computed after the link fields (by a ``[[…]]`` or ``<<…>>`` of its own) is now a
  ``needs.derive_scope``: the call is not run, where it read the option before it was
  computed. The links are what they were in both cases.

- 🏷️ ``sphinx_test_reports`` ships a ``py.typed`` marker (:pep:`561`) and the distribution
  the ``Typing :: Typed`` classifier, so a type checker reads its annotations instead of
  treating it as untyped. The deprecated ``sphinxcontrib.test_reports`` aliases carry none
  (`#2241 <https://github.com/useblocks/sphinx-needs/pull/2241>`__).
- 📚 The documentation site moved from sphinx-immaterial to furo and the look the other
  useblocks sites in this repository share
  (`#1935 <https://github.com/useblocks/sphinx-needs/issues/1935>`__). It follows the
  reader's light or dark setting where it was always dark, navigates from the left sidebar
  rather than tabs along the top, and loads one copy of jQuery rather than two. The front
  page no longer opens with the README's status badges, and the sidebar shows a
  "TestReports" wordmark, light and dark, like the sibling sites' logos, with a matching
  favicon. Nothing in the extension changed.
- ⬆️ The ``docs`` extra installs furo 2025.12.19 or newer in place of sphinx-immaterial,
  for the site above: the first release of that theme that supports Sphinx 9, as every
  earlier one caps Sphinx below 9.0. It is the floor Sphinx-Needs' ``theme-furo`` extra
  already declares.

.. _`release:3.0.0`:

3.0.0
-----

:Released: 14.10.2026

A major release. The Sphinx-free half -- the ``test-reports`` converter, the pytest plugin,
the parsers and the ``[test_reports]`` model -- is its own distribution now,
**ub-test-reports**, and sphinx-test-reports is the Sphinx extension alone, imported as
``sphinx_test_reports``. ``pip install sphinx-test-reports`` brings Sphinx, Sphinx-Needs 9
and ub-test-reports again, reversing 2.0.0's install-footprint change: a test runner or a
build action that wants only the command or the plugin installs ``ub-test-reports``.

Upgrading a documentation project means writing ``extensions = ["sphinx_test_reports"]``;
the old ``sphinxcontrib.test_reports`` names keep working, with a warning, until 4.0. Beyond
that, the directives warn and show an error box where they used to stop the build on a report
they cannot read or an option they refuse
(`#2156 <https://github.com/useblocks/sphinx-needs/pull/2156>`__,
`#2161 <https://github.com/useblocks/sphinx-needs/pull/2161>`__,
`#2162 <https://github.com/useblocks/sphinx-needs/pull/2162>`__), and nested test suites are
documented at every depth (`#2149 <https://github.com/useblocks/sphinx-needs/pull/2149>`__).

The Sphinx-free half is its own distribution, ub-test-reports
.............................................................

- ‼️ The ``test-reports`` converter, the pytest plugin, the parsers, the result
  vocabulary, the deterministic case IDs and the ``[test_reports]`` model of
  ``ubproject.toml`` are now **ub-test-reports** 1.0.0 (3.0.0 requires 1.1.0), a
  distribution of their own with no Sphinx in it, imported as ``ub_test_reports``. They
  moved unchanged::

     pip install ub-test-reports              # the test-reports command
     pip install "ub-test-reports[pytest]"    # and the pytest plugin

  sphinx-test-reports is the Sphinx extension alone, and depends on ub-test-reports, so
  both still arrive with it.

- ‼️ **pip install sphinx-test-reports brings Sphinx, Sphinx-Needs, docutils and
  ub-test-reports again.** This reverses 2.0.0's install-footprint change: the extension's
  dependencies are hard dependencies now, not the ``sphinx`` extra. A CI job or a Bazel
  action that installed sphinx-test-reports only for the ``test-reports`` command or the
  pytest plugin now gets the whole documentation toolchain -- and a resolver conflict
  wherever that environment pins another Sphinx. Install ``ub-test-reports`` there instead:
  it is the same command and the same plugin, without the toolchain.

- ‼️ **The** ``test-reports`` **command belongs to ub-test-reports now**, so a tool installer
  that takes the command from the package you name finds none in sphinx-test-reports:
  ``pipx install sphinx-test-reports`` fails with "No apps associated with package
  sphinx-test-reports", and ``uv tool install sphinx-test-reports`` with "No executables are
  provided by package \`sphinx-test-reports\`". Name ``ub-test-reports`` there (``pipx install
  ub-test-reports``, ``uv tool install ub-test-reports``), and in anything else that looks
  the script up in the installing package's own metadata. ``pip install
  sphinx-test-reports`` still puts ``test-reports`` on the path, through the dependency.

- The ``sphinx`` extra is accepted and ignored until 4.0 -- ``pip install
  "sphinx-test-reports[sphinx]"`` installs exactly what the bare line does -- and the
  ``pytest`` extra passes through to ``ub-test-reports[pytest]`` until 4.0, so 2.0.0's
  documented install lines keep working.

- ‼️ **The pytest plugin is** ``-p ub_test_reports.pytest_plugin``. Its pluggy registration
  name is now ``ub_test_reports.xml_shape`` and the configuration warnings it issues start
  with ``ub_test_reports.pytest_plugin:`` (2.0.0: ``sphinxcontrib.test_reports.xml_shape``
  and ``sphinxcontrib.test_reports.pytest_plugin:``); a warning filter matching that text
  needs the new prefix. The two ``user_properties`` wire names it reserves do not change.

- ‼️ **The old module names need the extension.** ``sphinxcontrib.test_reports.junitparser``,
  ``.jsonparser`` and ``.pytest_plugin`` (below) are shipped by sphinx-test-reports, so they
  resolve only where it is installed -- which now means with Sphinx. On 2.0.0 a Sphinx-free
  environment could ``pip install sphinx-test-reports`` and import them; on 3.0 such an
  environment installs ``ub-test-reports`` and imports ``ub_test_reports.junitparser`` (and
  so on). With only ub-test-reports installed the old names fail as a plain
  ``ModuleNotFoundError: No module named 'sphinxcontrib'``.

- 🔧 The load-time toolchain check is gone. It existed because the toolchain was an opt-in
  extra pip never saw; as hard dependencies, pip resolves the floors itself. An environment
  whose Sphinx-Needs is downgraded below the floor AFTER installing is no longer refused:
  the extension does not check, so a below-floor Sphinx-Needs runs untested (it may work, it
  may fail anywhere); ``pip check`` (or ``uv pip check``) names the conflict. The extension
  itself still refuses a Sphinx older than 7.4 when it loads. With the check went
  ``compat-requirements.txt``, which the release's compatibility cell needed only while the
  toolchain was optional.

- The modules that moved were ``sphinx_test_reports.<module>`` only in this unreleased
  version -- 2.0.0 shipped them as ``sphinxcontrib.test_reports.<module>`` -- so no alias is
  kept for the ``sphinx_test_reports`` spelling; the old names that do keep working are the
  four below.

The import name moves
.....................

- ♻️ The extension is imported as ``sphinx_test_reports`` now, not
  ``sphinxcontrib.test_reports``: ``extensions = ["sphinx_test_reports"]``. The pytest
  plugin and the parsers moved further, to ``ub_test_reports`` (above).

  Four old names keep working until **4.0**, each with a warning that names its
  replacement. 4.0 turns all four into errors that say the same thing. Under pytest's
  ``filterwarnings = error`` the ``FutureWarning`` below is an error already, like any
  other deprecation: a ``conftest.py`` whose ``pytest_plugins`` names the old plugin, or a
  test module importing an old parser name, stops the run.

  - **The extension**, ``extensions = ["sphinxcontrib.test_reports"]``, loads the real one
    and emits a Sphinx warning of type ``test_reports.deprecated`` (Sphinx 8 and later print
    it as ``[test_reports.deprecated]``). A build run with ``-W``
    therefore FAILS on it: write ``"sphinx_test_reports"`` in ``conf.py``, or add
    ``suppress_warnings = ["test_reports.deprecated"]`` until you can. Listing both names
    loads the extension once.
  - **The pytest plugin**, ``-p sphinxcontrib.test_reports.pytest_plugin`` (and the same
    name in ``addopts``, ``PYTEST_PLUGINS`` or a ``conftest.py``'s ``pytest_plugins``),
    loads the real plugin, ``ub_test_reports.pytest_plugin``, and raises a ``FutureWarning``
    at start-up -- once per process, so
    once more for each pytest-xdist worker. A filter written against the old name --
    ``ignore::sphinxcontrib.test_reports.pytest_plugin.TestReportsConfigWarning`` -- still
    matches, because resolving it imports the alias. Change it together with the ``-p``
    line: once ``-p`` names the new module, that import happens inside pytest's own filter
    parsing, and under ``filterwarnings = error`` the alias's ``FutureWarning`` stops pytest
    with a usage error. Naming the plugin under BOTH names, in ``-p``, ``addopts`` or
    ``pytest_plugins``, stops pytest with "Plugin already registered under a different
    name"; keep one.
  - **The parsers**, ``sphinxcontrib.test_reports.junitparser`` and
    ``sphinxcontrib.test_reports.jsonparser``, are the real modules --
    ``ub_test_reports.junitparser`` and ``ub_test_reports.jsonparser`` -- under the old name,
    with a ``FutureWarning`` (once per process) that points at the ``import`` statement
    naming them -- at ``importlib`` itself when they are loaded with
    ``importlib.import_module``. Their classes, and a ``mock.patch`` target through the old
    path, are the real ones.

  The ``FutureWarning`` from a parser import, or from ``pytest_plugins`` in a
  ``conftest.py``, is silenced by ``filterwarnings = ignore::FutureWarning`` (or a narrower
  filter on its message) in the pytest configuration, ``-W ignore::FutureWarning`` on
  pytest's command line, or ``warnings.filterwarnings("ignore", category=FutureWarning)``
  in Python. The one that ``-p``, ``addopts`` or ``PYTEST_PLUGINS`` prints at start-up
  comes before pytest installs any filter, so only Python's own options reach it:
  ``PYTHONWARNINGS=ignore::FutureWarning``, which pytest-xdist's workers inherit, or
  ``python -W ignore::FutureWarning -m pytest``, which reaches the main process only. In
  every case the fix is the new name.

  **Every other** ``sphinxcontrib.test_reports.<module>`` **import breaks now**, as an
  ordinary ``ImportError`` (``ModuleNotFoundError`` for an ``import`` statement):
  ``projectconfig``, ``identity``, ``results``, the directives and the rest were never
  documented as an API. The module is the same under
  its new name -- ``sphinxcontrib.test_reports.projectconfig`` is
  ``ub_test_reports.projectconfig``, and the directives are under ``sphinx_test_reports``.

  The two ``user_properties`` names the pytest plugin reserves for its location override,
  ``sphinxcontrib.test_reports:file`` and ``sphinxcontrib.test_reports:line``, are wire
  names rather than the import path, and do not change.

- 🔧 The package builds with hatchling instead of flit, because its wheel now ships two
  top-level packages: ``sphinx_test_reports`` and the ``sphinxcontrib/test_reports/``
  aliases. ``sphinxcontrib`` stays a namespace package. The package also gains
  ``sphinx_test_reports.__version__``.

New and Improved
................

- 🔧 Sphinx-Test-Reports now lives in the Sphinx-Needs repository, as
  `packages/sphinx-test-reports <https://github.com/useblocks/sphinx-needs/tree/master/packages/sphinx-test-reports>`__.

  The whole of ``useblocks/sphinx-test-reports``' history came with it, rewritten so that
  every historical commit already places its files under that directory: ``git log`` and
  ``git blame`` read the full history there with no ``--follow``, and
  ``packages/sphinx-test-reports/design/import-commit-map.txt`` maps every hash the old
  repository had to its hash in the new one.

  - **The repository** is now https://github.com/useblocks/sphinx-needs. Pull requests and
    branches are opened there, under ``packages/sphinx-test-reports/``.
  - **Issues** move with it. New ones carry the ``pkg: sphinx-test-reports`` label, which
    the issue forms' "Package" dropdown sets.
  - **Release tags** are prefixed: ``sphinx-test-reports-v2.0.0`` rather than ``2.0.0``.
    Six of the ten historical bare names collided with existing Sphinx-Needs releases, so
    the prefix is load-bearing rather than tidy.
  - **The distribution keeps its name.** It is still ``sphinx-test-reports``, and the
    ``test-reports`` command is still the same command, now shipped by ub-test-reports,
    which it depends on. The import names do change, in this same release: see the two
    sections above.

- 🐛 A ``test-env`` directive written with ``:raw:`` and ``:env:`` but no ``:data:`` raised
  ``TypeError`` instead of rendering: that branch iterated the data-option list outside the
  guard its sibling branch keeps it inside.

- 👌 The error node for a missing test file no longer passes a second argument to
  ``docutils``' ``Text()``. That argument (``rawsource``) is ignored, deprecated, and due to
  be removed in Docutils 2.0; on every docutils this package supports it still works, so
  this was never a visible bug -- only a ``DeprecationWarning`` on each missing-file error.

- 🐛 A directive written without a ``:file:`` option raised an unhandled ``TypeError``
  instead of a readable error. The check that was meant to catch it could never run: it sat
  two lines below a slice of the missing value, which raised first. It now raises
  ``TestReportFileNotSetError`` like every other configuration mistake.

- ⬆️ The extension now requires docutils 0.21 or newer, as a dependency, the floor the whole
  Sphinx-Needs workspace declares and type-checks against (previously whatever Sphinx
  accepted, which is 0.20 for Sphinx 7.4 through 9.0). The ``test-reports`` command and the
  pytest plugin, which are ub-test-reports, install no docutils at all.

- ♻️ The ``ubproject.toml`` reader is now `ub-project <https://pypi.org/project/ub-project/>`__,
  the shared reader every useblocks tool uses for the file, and a runtime dependency of
  ub-test-reports, where the ``[test_reports]`` model now lives (standard library only, so
  the ``test-reports`` command and the pytest plugin still run without Sphinx). Nothing changes in behaviour: the walk up to the repository root, the
  anchoring of relative paths at the file's directory and every message are as before. One
  failure that used to escape as a traceback is now reported like the others: a file that
  is not UTF-8 is a configuration error naming the file.

Changed
.......

- 👌 A report that ``test-results``, ``test-file``, ``test-suite`` or ``test-case`` cannot
  find or cannot read is now a Sphinx warning of the new ``test_reports.*`` family
  (``test_reports.report_missing`` / ``test_reports.report_unreadable``, located on the
  directive -- in the file it is written in, an included one too; ``suppress_warnings``
  takes ``test_reports`` or ``test_reports.<subtype>``) and an error box in the page, and
  the build goes on. Before, these stopped the build with an uncaught exception: a build
  with ``-W`` that stopped on an exception now fails on a warning instead, and one without
  it gets a page where it got a traceback. One input that rendered silently before now
  warns: an option line under ``test-results`` in a MyST page (MyST's own ``Unknown option
  keys`` warning). ub-test-reports' ``JUnitFileMissing`` / ``JsonFileMissing`` derive from
  ``Exception`` now, not ``BaseException``. :ref:`tr_warnings` lists the family.
  ``test-env`` joins the family: a file it cannot find or read (``report_missing`` /
  ``report_unreadable``), a file or environment of the wrong shape (``env_shape``), and an
  ``:env:`` / ``:data:`` name the file lacks (``env_not_present`` /
  ``env_key_not_present``), each located; ``InvalidJsonFile`` and ``JsonFileNotFound`` are
  no longer raised by it (the classes stay, deriving from ``Exception`` now).

  ``test-file``, ``test-suite``, ``test-case`` and ``test-report`` join the family for the
  options they refuse (``option_missing``, ``option_invalid``, ``suite_not_found``,
  ``case_not_found``), an ID their ``:auto_suites:`` / ``:auto_cases:`` expansion would
  create twice (``duplicate_id``) and a need sphinx-needs refuses (``need``), each located;
  ``TestReportFileNotSetError``, ``TestReportInvalidOptionError`` and
  ``TestReportIncompleteConfigurationError`` are no longer raised by them (the classes
  stay). One configuration that built before now stops the build with a configuration
  error: a ``tr_extra_options`` that names a built-in option (``Status``, ``Suite``, ...),
  or two names that differ only in case.
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2156 <https://github.com/useblocks/sphinx-needs/pull/2156>`__,
  `#2161 <https://github.com/useblocks/sphinx-needs/pull/2161>`__,
  `#2162 <https://github.com/useblocks/sphinx-needs/pull/2162>`__

Fixed
.....

- 🐛 A test case's message, text and captured output are kept inside the generated literal
  block whatever line-break characters they hold (a carriage return, NEL, LINE SEPARATOR,
  …); text after such a character used to be read as reStructuredText.
  `#2179 <https://github.com/useblocks/sphinx-needs/pull/2179>`__

- 🐛 ``test-results`` on a report that does not exist, that is not well-formed XML, or whose
  numeric attribute is not a number no longer ends the build (``JUnitFileMissing``,
  lxml's ``XMLSyntaxError``, a bare ``ValueError``): it is a located
  ``test_reports.report_missing`` / ``test_reports.report_unreadable`` warning and an error
  box in place of the sections. A ``.json`` argument is refused by name ("test-results
  reads JUnit XML reports; … is a JSON file") before lxml blames the wrong thing.
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2156 <https://github.com/useblocks/sphinx-needs/pull/2156>`__

- 🐛 An option written under ``test-results`` -- ``:class: foo`` -- is refused now: in
  reStructuredText docutils reports it as an ``unknown option: "class"`` directive error;
  in a MyST page MyST warns (``Unknown option keys``) and renders the table. The directive
  declared no options, so docutils folded the option line into the report path, and the
  build ended on a file "not found" whose name had ``:class: foo`` on a second line.
  `#2138 <https://github.com/useblocks/sphinx-needs/issues/2138>`__,
  `#2156 <https://github.com/useblocks/sphinx-needs/pull/2156>`__

- 🐛 ``test-suite`` and ``test-case`` on a report that does not exist no longer fail with
  ``TypeError: 'NoneType' object is not iterable``, and none of the three need directives
  stops the build on a report it cannot read -- a JUnit XML report, or a JSON one that is
  not valid JSON, not UTF-8, not a list of test suites or holds a suite that is not an
  object (``json.decoder.JSONDecodeError``
  and ``ValueError: invalid literal for int() with base 10: 'unknown'`` before): each warns
  once, located on the directive
  (``test_reports.report_missing`` / ``test_reports.report_unreadable``), shows the error
  box ``test-file`` already showed, and creates no need. ``test-file``'s missing-report
  warning is typed now and reads ``Test file not found: <path>``, the box's text (it was
  ``Given test_file path invalid: <path> in <document> (Line: <n>)``, untyped, with its
  location inside the message).
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2156 <https://github.com/useblocks/sphinx-needs/pull/2156>`__

- 🐛 ``test-env`` reads its file as UTF-8 with or without a byte-order mark, on every
  platform: a file saved with a BOM (Windows editors, PowerShell's ``Out-File``) ended the
  build with ``InvalidJsonFile``, as did a UTF-8 file on a machine whose locale is not
  UTF-8. A file that does not exist, is not UTF-8 or is not valid JSON is now a located
  ``test_reports.report_missing`` / ``test_reports.report_unreadable`` warning naming the
  line and column (or the byte), and an error box; ``InvalidJsonFile``,
  ``JsonFileNotFound`` and the never-raised ``InvalidEnvRequested`` stay defined, derive
  from ``Exception`` instead of ``BaseException``, and are not raised by the directive.
  `#2141 <https://github.com/useblocks/sphinx-needs/issues/2141>`__,
  `#2161 <https://github.com/useblocks/sphinx-needs/pull/2161>`__

- 🐛 A ``test-env`` file that is valid JSON but not an object of objects no longer ends the
  build with a ``TypeError`` / ``IndexError``: a file that is not an object shows nothing,
  with a ``test_reports.env_shape`` warning and an error box; an environment that is not
  an object is skipped with an ``env_shape`` warning naming it, the others shown. Under
  ``:raw:`` without ``:data:`` such an environment is shown as its JSON block, without a
  warning, as before. Two inputs that rendered silently before now warn: an environment
  whose value is ``[]`` (an empty section before), and a file whose top level is ``[]``
  (nothing, before).
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2161 <https://github.com/useblocks/sphinx-needs/pull/2161>`__

- 🐛 ``test-env``'s ``:env:`` and ``:data:`` ignore blank elements (``:env: py35, ,flake8``
  warned ``environment '' is not present``) and show a repeated one once
  (``:data: host, host`` warned that ``host`` was missing; ``:env: py35, py35`` showed the
  environment twice). A variable a shown environment lacks is one
  ``test_reports.env_key_not_present`` warning per directive -- ``option 'x' is not present
  in JSON file`` when no environment holds it, else ``option 'x' is not present in 'flake8'
  environment file`` naming those that lack it -- where it was one warning per
  environment, worded differently with and without ``:raw:``. Every warning of the
  directive is located on it and typed (``env_not_present`` for an ``:env:`` the file
  lacks).
  `#2140 <https://github.com/useblocks/sphinx-needs/issues/2140>`__,
  `#2161 <https://github.com/useblocks/sphinx-needs/pull/2161>`__

- 🐛 ``test-env`` shows a scalar as the file spells it: ``true``, ``false``, ``null``,
  ``0`` and ``0.0`` were an empty cell or Python's ``True``, indistinguishable from a
  missing value or the string ``"True"``. A string is shown as it is, any other scalar as
  JSON (a float in Python's spelling, ``1e+16``).
  `#2139 <https://github.com/useblocks/sphinx-needs/issues/2139>`__,
  `#2161 <https://github.com/useblocks/sphinx-needs/pull/2161>`__

- 🐛 ``test-file``, ``test-suite`` and ``test-case`` no longer stop the build on an option
  they refuse: a missing ``:file:`` (``TestReportFileNotSetError``), a ``:collapse:`` that
  is neither true nor false (a bare ``Exception``), a missing ``:suite:`` or ``:case:`` /
  ``:classname:``, and a ``:suite:`` or ``:case:`` that selects nothing
  (``TestReportInvalidOptionError``). Each is a located ``test_reports.option_missing`` /
  ``option_invalid`` / ``suite_not_found`` / ``case_not_found`` warning with the same
  text, and an error box; no need is created. ``:auto_cases:`` without ``:auto_suites:``
  is an ``option_invalid`` warning after the ``test-file``'s need is created (it raised
  ``TestReportIncompleteConfigurationError`` there), and nothing is expanded. The three
  exception classes stay defined for ``except`` clauses.
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2162 <https://github.com/useblocks/sphinx-needs/pull/2162>`__

- 🐛 A duplicate ID in an ``:auto_suites:`` / ``:auto_cases:`` expansion no longer stops the
  build with a bare ``Exception``: the first need is kept, the later one is left out (a
  suite with its cases and nested suites), and a ``test_reports.duplicate_id`` warning
  names the cause -- ``raise tr_suite_id_length``, ``raise tr_case_id_length, or switch
  tr_deterministic_case_ids on``, that the report holds two suites of one name or one
  case twice, or (with ``tr_deterministic_case_ids``) that it holds one case in two suites
  or two cases whose deterministic IDs coincide (``a.C.t`` and ``b.C.t``: a deterministic
  ID keeps only the last part of the classname). Case IDs are now checked across the
  whole report, not one suite: with ``tr_deterministic_case_ids``, the same case in two
  suites of one report is one need and a warning, where sphinx-needs stopped the build
  with ``A need with ID '…' already exists``. A report two of whose suites collide at the
  default ``tr_suite_id_length`` builds now, without the later of the two.
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2162 <https://github.com/useblocks/sphinx-needs/pull/2162>`__

- 🐛 A need that sphinx-needs refuses -- typically an ID another directive holds: a
  hand-written ``test-case`` for a case ``:auto_cases:`` created already under
  ``tr_deterministic_case_ids``, one report expanded by two ``test-file`` directives, a
  ``need`` written before the ``test-file`` with one of its IDs -- is a located
  ``test_reports.need`` warning on the later directive (``Need could not be created: A
  need with ID '…' already exists.``, as sphinx-needs' own ``need`` directive says it) and
  an error box, where the ``InvalidNeedException`` stopped the build. When the ID was
  generated, the warning adds ``give the directive an :id: of its own``.
  ``test-report`` on a report it cannot find or read warns once and generates nothing
  (before: it warned, and the ``test-file`` it generated warned again, at a line the page
  does not have).
  `#2052 <https://github.com/useblocks/sphinx-needs/issues/2052>`__,
  `#2162 <https://github.com/useblocks/sphinx-needs/pull/2162>`__

- 👌 A ``tr_extra_options`` name with an upper-case letter can be written on a directive:
  docutils lowercases option names, so ``Owner`` is registered as ``:owner:`` and the
  directive's value lands in the ``Owner`` field (``:Owner:`` works too). Before, both
  spellings were ``unknown option: "owner"``. The build says, at its start, how to write
  such a name; two names that differ only in case are a configuration error, and so is a
  name the directives have as an option of their own (``Status`` would alias ``:status:``;
  ``status`` failed with ``TypeError: add_need() got multiple values for keyword argument
  'status'``). The JUnit ``<property name="Owner">`` route is unchanged.
  `#2115 <https://github.com/useblocks/sphinx-needs/issues/2115>`__,
  `#2162 <https://github.com/useblocks/sphinx-needs/pull/2162>`__

- 🐛 ``tr_link`` no longer fails with ``'NoneType' object has no attribute 'split'`` on the
  usage the documentation shows, ``:links: [[tr_link('classname', 'title')]]``: every need
  carries the test fields, and on a need that is not a test-case the compared field --
  ``classname`` in the documented call -- has no value, so the old presence check never
  fired. The function now checks the value rather than the field's presence -- on the need
  it is called for and on each candidate target. Such a need gets no links, and a ``-W``
  build no longer fails.
  `#1949 <https://github.com/useblocks/sphinx-needs/issues/1949>`__,
  `#2117 <https://github.com/useblocks/sphinx-needs/pull/2117>`__

- 🐛 A ``test-file`` expanded with ``:auto_suites:`` / ``:auto_cases:`` lost its parent
  links when its ``:links:`` merely *contained* its id: with ``:id: TF_1`` and
  ``:links: TF_10``, no suite linked ``TF_1`` and no case linked it either, because the
  "already linked" check was a substring test (the same for a suite's id in its cases'
  links). The check now compares whole link ids, so ordinary numbering schemes keep the
  file → suite → case links; a ``:links:`` that shares no such prefix is unchanged.
  `#2114 <https://github.com/useblocks/sphinx-needs/issues/2114>`__,
  `#2118 <https://github.com/useblocks/sphinx-needs/pull/2118>`__

- 🐛 ``test-report`` inserted its body into the generated ``test-file`` as a Python list:
  the need's content read ``['First line.', 'Second line.']``. The body is now the
  ``test-file``'s content line for line, each line at the indentation the template gives
  ``{content}`` -- so a body of several lines stays inside the generated directive in a
  custom template too.
  `#2051 <https://github.com/useblocks/sphinx-needs/issues/2051>`__,
  `#2125 <https://github.com/useblocks/sphinx-needs/pull/2125>`__

- 🐛 ``test-report`` handed the generated ``test-file`` the RESOLVED, absolute report path,
  so the report-path field (``file``, or the name ``tr_file_option`` gives it) of a
  ``test-report``'s file, suites and cases differed from every other ``test-file``'s and
  from one machine to the next. ``{file}`` is now the ``:file:`` option as written, which
  the ``test-file`` resolves against ``tr_rootdir`` exactly as the ``test-report`` did. The
  template's *Test file* line shows that value too.
  `#2051 <https://github.com/useblocks/sphinx-needs/issues/2051>`__,
  `#2125 <https://github.com/useblocks/sphinx-needs/pull/2125>`__

- 🐛 The shipped default ``tr_report_template`` no longer ends with a *Template* section.
  That section ``literalinclude``\ d the template itself by a path only this package's own
  documentation could resolve, so in every other project each ``test-report`` warned
  ``Include file ... not found or reading it failed`` (failing a ``-W`` build) and
  published a *Template* heading and its one sentence with no template under them.
  **This removes output**: the section never rendered whole outside this repository, and
  the template's source is now shown on the ``test-report`` documentation page instead. A
  project that copied the template to work around it keeps its copy; it can delete the
  section there, or go back to the default.
  `#1932 <https://github.com/useblocks/sphinx-needs/issues/1932>`__,
  `#2125 <https://github.com/useblocks/sphinx-needs/pull/2125>`__

- 🐛 ``test-results`` and ``test-env`` make each suite / environment a real section now,
  one level below the section the directive stands in: its heading is one level deeper
  than before (an ``<h4>`` under an ``<h3>`` heading, where it was a second ``<h3>``), it
  has an id and a permalink of its own, and ``.. contents::`` and the sidebar list it.
  Before, the heading was a stray title of the enclosing section, at that section's level
  and with that section's permalink, and either directive written inside a list item
  failed the HTML build with ``AssertionError``. Text written after the directive in the
  same section now follows the last generated section -- in a PDF (LaTeX) it is part of
  it -- so write the directive at the end of its section, or give the text that follows a
  heading of its own.

  **This can fail a** ``-W`` **build** where a suite or environment is named like a
  heading on the same page: the name is ambiguous then, and a ```Name`_`` reference to
  either is docutils' ``ERROR: Duplicate target name, cannot be used as a unique
  reference``. Under ``sphinx.ext.autosectionlabel`` the generated sections are labelled
  like authored ones, so such a name is a duplicate label -- across the whole project
  without ``autosectionlabel_prefix_document`` -- and a ``:ref:`` to it may land on the
  generated section (autosectionlabel keeps the last one read). Rename the heading -- under
  ``sphinx.ext.autosectionlabel`` the only way out on one page; without autosectionlabel an
  explicit label on the heading, referenced instead of its title, also clears the error,
  and ``autosectionlabel_prefix_document`` clears a clash with a heading on another page.
  Two suites named alike on one page are two sections with distinct ids;
  docutils reports that duplicate at INFO level, which leaves ``-W`` green only while
  nothing references the name.
  `#1959 <https://github.com/useblocks/sphinx-needs/issues/1959>`__,
  `#2148 <https://github.com/useblocks/sphinx-needs/pull/2148>`__

- 🐛 A JUnit report with a ``<testsuite>`` nested in another no longer fails the build with
  ``KeyError: 'testsuites'`` in ``test-file``'s ``:auto_suites:`` or in a ``test-suite``
  whose ``:suite:`` names a suite that holds nested suites. The expansion documents
  suites at every depth, in report order: a suite, then its own cases (``:auto_cases:``),
  then the suites nested in it. A nested suite's ID is the ID of the suite it is in, an
  underscore and the first ``tr_suite_id_length`` hex digits of the SHA1 of its name (a
  top-level suite's starts with the ``test-file``'s, as before), and it links every suite
  above it and the file; a case links its suite and that same chain. A hand-written
  ``test-suite`` / ``test-case`` finds a nested suite by its ``:suite:`` too: the first
  top-level suite of the name, else the first of that name at any depth. ``test-results``
  shows a nested suite as a section inside its parent's, and a suite that holds both cases
  and nested suites shows its own cases, where its table was empty. The IDs and links are
  the ones ubCode mints for the same report (an id collision aside, #2052).
  `#2050 <https://github.com/useblocks/sphinx-needs/issues/2050>`__,
  `#2149 <https://github.com/useblocks/sphinx-needs/pull/2149>`__

What the move costs, stated rather than left to the CI diff
............................................................

- **Sphinx-Needs is now tested at ONE version, not five.** The retired ``noxfile.py`` ran the
  suite against Sphinx-Needs 6.0.1, 6.3.0, 7.0.0, 8.0.0 and 8.5.0; in the workspace the
  suite runs against the sibling in the tree, across Sphinx 7.4, 8.2 and 9.1 instead. With
  it, **the declared floor narrows from** ``sphinx-needs>=6.0.1`` **to**
  ``sphinx-needs>=9.0.0,<10`` (and from ``>=6`` in ``docs``, to the same). That is
  the workspace's tight-tracking policy for a dependency on a sibling, and it is enforced;
  it means this release supports a narrower range of Sphinx-Needs than 2.0.0 did.
- **Five ruff rule families are no longer enforced here** -- ``FURB``, ``PERF``, ``PGH``,
  ``PIE`` and ``SLF`` -- because the workspace has one shared rule set and they are not in
  it. All five were at zero violations, so nothing changed in the code; what changed is that
  a new violation would no longer be caught.
- **Both retired nox lanes have CI jobs**, now that the plugin is ub-test-reports': the
  ``toolchain_free`` lane is a job that installs ub-test-reports with no documentation
  toolchain at all, asserts it, and runs that package's whole suite; the ``plugin_floor``
  lane runs the same suite on pytest 7.0.1 (Python 3.11) and 7.3.2 (Python 3.12).
- **mypy is replaced by ty**, which checks the whole package -- the mypy configuration
  excluded fifteen modules.
- **Beyond those five families, four rules this package enabled are now ignored**
  (``B904``, ``ICN001``, ``ISC004``, ``N818``) because the shared set ignores them. All
  four are at zero violations, so nothing in the code changed.
- **The documentation is no longer link-checked.** The retired CI ran ``linkcheck``; the
  workspace's link-check job is scoped to Sphinx-Needs' own documentation. Tracked as a
  follow-up.
- **Three formatting hooks retired with the old pre-commit configuration**:
  ``end-of-file-fixer``, ``trailing-whitespace`` and ``pretty-format-json``.

.. _`release:2.0.0`:

2.0.0
-----
:Released: 11.09.2026

A major release. ``pip install sphinx-test-reports`` no longer installs Sphinx
and Sphinx-Needs, Python 3.10 is no longer supported, Sphinx-Needs 6.0.1 and
Sphinx 7.4 are the oldest supported versions, and a failed test case's
``result`` is spelled ``failed`` rather than ``failure``. What the bare package
gains in return is a life outside a documentation build: a ``test-reports``
command that turns test-result XML into a ``needs.json`` without running
Sphinx, and a pytest plugin that writes the XML shape this extension reads. A
project can also be described once, declaratively, in the ``[test_reports]``
section of ``ubproject.toml`` instead of being restated in ``conf.py``.

Upgrading a documentation project means adding the extra to its install line:
``pip install "sphinx-test-reports[sphinx]"``. Beyond that, only a project that
names the old ``failure`` result has to change anything: a filter on the value,
a custom ``tr_report_template`` copied from the shipped one, and custom CSS on
the ``tr_failure`` class.

* Breaking: ``pip install sphinx-test-reports`` no longer installs Sphinx and
  Sphinx-Needs. They are the new ``sphinx`` extra, so the install line of a
  documentation project becomes ``pip install "sphinx-test-reports[sphinx]"``.
  The bare package brings only ``lxml``, the dependency of the ``test-reports``
  command, which runs in test runners and build actions that have no
  documentation toolchain; the pytest plugin, the ``pytest`` extra, runs there
  too. An extra is opt-in, so the extension now checks the installed toolchain
  against the versions the extra declares when Sphinx loads it: a missing or
  older Sphinx or Sphinx-Needs stops the build with a message naming the
  install line, instead of a traceback from inside a directive.
  `#159 <https://github.com/useblocks/sphinx-test-reports/pull/159>`_
* Breaking: Python 3.10 is no longer supported. It reached the end of upstream
  support, and dropping it lets the package read TOML with ``tomllib`` from the
  standard library instead of carrying a backport.
  `#147 <https://github.com/useblocks/sphinx-test-reports/pull/147>`_
* Breaking: sphinx-needs 6.0.1 and Sphinx 7.4 are the oldest supported
  versions. 6.0.1 is the first release whose ``add_extra_option`` takes a
  schema, which this extension registers its fields with; sphinx-needs 6 itself
  requires Sphinx 7.4. The compatibility branches for older releases are gone.
  `#150 <https://github.com/useblocks/sphinx-test-reports/pull/150>`_
* Breaking: a failed test case now carries the ``result`` value ``failed``
  instead of ``failure``, so that every state is spelled the same way -- as a
  participle, like the ``passed``, ``skipped`` and ``disabled`` beside it, and
  like the ``failed`` count on a test-file and test-suite need. ``failure`` was
  never a chosen name: it was the name of the JUnit ``<failure>`` element,
  passed through by the parser. The full vocabulary is now ``passed``,
  ``failed``, ``error``, ``skipped``, ``disabled``; ``error`` is unchanged,
  because it agrees with the ``errors`` count beside it. **Three things in a
  project have to be updated:** a filter naming the value
  (``'failure' == result`` becomes ``'failed' == result``), a custom
  ``tr_report_template``, which contains two such filters in the shipped
  template it was copied from, and custom CSS targeting the generated
  ``tr_failure`` class, which is now ``tr_failed`` (the stylesheet still
  carries rules for both, so the colours survive either way). The value is also
  what ``test-reports build needs`` writes into ``needs.json``, so a consumer
  of that file -- a schema, a metamodel validator -- has to be updated with it.
  `#161 <https://github.com/useblocks/sphinx-test-reports/pull/161>`_
* Feature: New ``test-reports build needs`` command line interface, converting
  test-result XML into a ``needs.json`` without running Sphinx, so the
  conversion can run as a cacheable build action and the documentation build
  only imports the result. Its settings come from the
  ``[test_reports.build.needs]`` table of ``ubproject.toml``, with flags for
  per-invocation overrides. See :ref:`cli`.
  `#148 <https://github.com/useblocks/sphinx-test-reports/pull/148>`_
* Feature: A pytest plugin (``-p sphinxcontrib.test_reports.pytest_plugin``)
  gives every test case the source location an editor shows -- pytest's
  ``file``/``line`` counted from 1, Bazel's runfiles prefix cut, a runtime
  override for file-driven tests -- and requirement-link ``<properties>`` from
  an ``add_test_properties`` decorator or an ``apply_test_metadata`` runtime
  helper, for cases skipped at setup and under pytest-xdist too. Which
  properties exist, their XML names and which take lists is the
  ``test_reports_properties`` pytest ini option; S-CORE's model, which the
  plugin was ported from, is the documented example. The plugin is the
  ``pytest`` extra: ``pip install "sphinx-test-reports[pytest]"`` installs it
  and pytest, without the documentation toolchain. See :ref:`pytest_plugin`.
  `#151 <https://github.com/useblocks/sphinx-test-reports/pull/151>`_
* Feature: Declarative configuration in the ``[test_reports]`` section of
  ``ubproject.toml``, the file shared with the other useblocks tooling, so a
  project is described once instead of being restated in ``conf.py``. The file
  is searched for upwards from the ``confdir``, stopping at the repository
  root; the new ``tr_config_from_toml`` names or disables it. Precedence is
  ``-D`` > ``ubproject.toml`` > ``conf.py`` > default. See
  :ref:`tr_config_from_toml`.
  `#145 <https://github.com/useblocks/sphinx-test-reports/pull/145>`_
* Feature: The produced ``needs.json`` declares every field it uses in a
  ``needs_schema``, as Sphinx-Needs does for the files a build writes, so a
  consumer can read the type of a field from the artifact instead of from a
  Sphinx build with the extension loaded. The declarations and the fields the
  extension registers come from one table, so the two cannot drift apart.
  `#148 <https://github.com/useblocks/sphinx-test-reports/pull/148>`_
* Feature: Support the googletest XML dialect: ``status="notrun"`` is reported
  as ``disabled`` instead of ``passed``, all ``<failure>``/``<skipped>`` parts
  of a test case are kept instead of only the first, ``RecordProperty`` values
  in attribute form are read (on ``<testcase>`` for googletest < 1.8.1 and on
  ``<testsuite>`` for suite-level properties up to 1.15.x), and ``timestamp``,
  ``value_param`` and ``type_param`` are parsed. ``<system-err>`` is captured.
  `#141 <https://github.com/useblocks/sphinx-test-reports/pull/141>`_
* Feature: The source location of a test case is available as Sphinx-Needs
  fields, configurable via the new ``tr_source_file_option`` and
  ``tr_source_line_option``.
  `#142 <https://github.com/useblocks/sphinx-test-reports/pull/142>`_
* Feature: New ``tr_deterministic_case_ids`` option derives test-case IDs from
  the source location instead of the need content, so an ID no longer changes
  when a test starts failing differently.
  `#143 <https://github.com/useblocks/sphinx-test-reports/pull/143>`_
* Improvement: both parsers now map their input onto the one ``result``
  vocabulary instead of each passing its own through, so a JSON report written
  against the JUnit dialect no longer produces a different ``result`` than the
  XML it mirrors. A state this package does not know is still passed through
  untouched, so a ``tr_json_mapping`` pointing at a report with a vocabulary of
  its own keeps working.
  `#161 <https://github.com/useblocks/sphinx-test-reports/pull/161>`_
* Bugfix: ``tr_file_option`` is now honoured by the directives, not only by the
  field registration. Renaming the field previously produced needs carrying an
  unregistered field.
  `#142 <https://github.com/useblocks/sphinx-test-reports/pull/142>`_
* Bugfix: ``tr_file_option``, ``tr_source_file_option`` and
  ``tr_source_line_option`` may no longer name a fixed field such as ``case``
  or ``result``, in ``conf.py`` or in the declarative file. The build
  previously stopped with a bare ``TypeError`` from inside a directive.
  `#148 <https://github.com/useblocks/sphinx-test-reports/pull/148>`_
* Support: ``result_text`` and ``remote_url`` are registered as need fields by
  the extension, so a ``needs.json`` the ``build needs`` command produced
  imports without dropping them. A project that registered ``remote_url``
  itself keeps its own registration.
  `#148 <https://github.com/useblocks/sphinx-test-reports/pull/148>`_
* Support: ``packaging`` is no longer a runtime dependency. The last import of
  it under ``sphinxcontrib/`` is gone, so the ``docs`` and ``test`` extras,
  whose ``conf.py`` files still use it, declare it instead.
  `#154 <https://github.com/useblocks/sphinx-test-reports/pull/154>`_
* Testing: CI installs the package with the ``pytest`` extra alone and runs the
  converter's and the pytest plugin's tests without Sphinx -- on the newest
  pytest and on the oldest the plugin supports -- so a toolchain import
  creeping into either import chain, or Sphinx creeping back into a dependency
  list, fails the build.
  `#159 <https://github.com/useblocks/sphinx-test-reports/pull/159>`_
* Testing: Run the test suite against sphinx-needs 8.5.0. The matrix
  previously topped out at 8.0.0, so the release a fresh install resolves to
  was untested.
  `#158 <https://github.com/useblocks/sphinx-test-reports/pull/158>`_
* Known: Sphinx 9 renders a configuration error raised from the declarative
  file -- a wrong type, a rename onto a fixed field, a disagreeing need type
  -- as its crash report rather than as a one-line message; the message is in
  the report. A typo in ``[test_reports.build.needs]`` is reported the same
  way, and so is a missing or outdated toolchain refused when the extension
  loads.
  `#148 <https://github.com/useblocks/sphinx-test-reports/pull/148>`_

.. _`release:1.4.0`:

1.4.0
-----
:Released: 16.06.2026

This release adds Sphinx-Needs 8 support and the ability to map JUnit XML
``<properties>`` onto Sphinx-Needs fields and links. It also registers every
field that Sphinx-Test-Reports adds with a typed schema, so unset fields no
longer trigger false-positive ``unevaluatedProperties: false`` schema-validation
warnings, and it fixes JUnit ``<error>`` test cases being reported as passed.

* Feature: Map JUnit XML ``<properties>`` to Sphinx-Needs fields and links via
  the new ``tr_property_link_types`` and ``tr_extra_options`` options.
  `#135 <https://github.com/useblocks/sphinx-test-reports/pull/135>`_
* Improvement: Support Sphinx-Needs 8 by registering fields through the new
  ``add_field`` API, falling back to ``add_extra_option`` on older versions.
  `#133 <https://github.com/useblocks/sphinx-test-reports/pull/133>`_
* Bugfix: Register ``file``, ``suite``, ``case``, ``case_name``,
  ``case_parameter`` and ``classname`` with a typed (string) schema so they
  default to an unset/``None`` value and are stripped before schema validation.
  Previously they were registered untyped and defaulted to ``""``, which caused
  false-positive ``Unevaluated properties are not allowed`` warnings on needs
  that did not set them when a schema used ``unevaluatedProperties: false``.
  `#133 <https://github.com/useblocks/sphinx-test-reports/pull/133>`_
* Bugfix: Handle the JUnit ``<error>`` result state in ``parse_testcase()``;
  ``<error>`` test cases were previously misclassified as ``passed``.
  `#134 <https://github.com/useblocks/sphinx-test-reports/pull/134>`_
* Testing: Run the test suite against Sphinx-Needs 6.3.0.
  `#130 <https://github.com/useblocks/sphinx-test-reports/pull/130>`_
* Testing: Add a regression test that a strict schema ignores unpopulated
  Sphinx-Test-Reports fields.
  `#137 <https://github.com/useblocks/sphinx-test-reports/pull/137>`_
* Docs: Clarify the Sphinx-Needs type names (``testfile``, ``testsuite``,
  ``testcase``) versus the hyphenated directives.
  `#136 <https://github.com/useblocks/sphinx-test-reports/pull/136>`_
* Docs: Note that numeric ``cases`` filtering requires Sphinx-Needs >= 6.
  `#139 <https://github.com/useblocks/sphinx-test-reports/pull/139>`_

.. _`release:1.3.2`:

1.3.2
-----
:Released: 13.11.2025

This release improves Sphinx-Test-Reports compatibility with Sphinx and
fixes some Sphinx related deprecation warnings.

* Bugfix: Fix deprecation warnings with Sphinx 8.
  `#128 <https://github.com/useblocks/sphinx-test-reports/pull/128>`_

.. _`release:1.3.1`:

1.3.1
-----
:Released: 02.10.2025
:Full Changelog: `v1.3.0...v1.3.1 <https://github.com/useblocks/sphinx-test-reports/compare/1.3.0...ac4d771777b0af46919acf31f7cd34178d0b46d5>`__

* Support Sphinx-Needs 6 schema validation
  `#122 <https://github.com/useblocks/sphinx-test-reports/pull/122>`_

1.3.0
-----
:Released: 28.09.2025

This release makes Sphinx-Test-Reports compatible with Sphinx-Needs 5.1 and
introduces several maintenance improvements.

* Improvement: Support for Sphinx-Needs 5.1.
  `#119 <https://github.com/useblocks/sphinx-test-reports/pull/119>`_
* Bugfix: Fix plantuml on RTD.
  `#115 <https://github.com/useblocks/sphinx-test-reports/pull/115>`_
* Maintenance: Removed py38 from classifiers.
  `#116 <https://github.com/useblocks/sphinx-test-reports/pull/116>`_
* Maintenance: Activate mypy.
  `#113 <https://github.com/useblocks/sphinx-test-reports/pull/113>`_
* Maintenance: Remove baumpfleger.
  `#112 <https://github.com/useblocks/sphinx-test-reports/pull/112>`_
* Maintenance: Clean makefile.
  `#111 <https://github.com/useblocks/sphinx-test-reports/pull/111>`_
* Maintenance: Use flit.
  `#110 <https://github.com/useblocks/sphinx-test-reports/pull/110>`_
* Maintenance: Added all_good job.
  `#109 <https://github.com/useblocks/sphinx-test-reports/pull/109>`_
* Maintenance: Add standard hooks.
  `#106 <https://github.com/useblocks/sphinx-test-reports/pull/106>`_
* Maintenance: Add yamlfmt.
  `#105 <https://github.com/useblocks/sphinx-test-reports/pull/105>`_
* Maintenance: Introduce ruff.
  `#104 <https://github.com/useblocks/sphinx-test-reports/pull/104>`_
* Maintenance: Add taplo pre-commit.
  `#103 <https://github.com/useblocks/sphinx-test-reports/pull/103>`_


1.2.0
-----
:Released: 27.03.2025

* Improvement: Introducing :ref:`tr_extra_options` for setting custom options in all derrived
  test-cases from ``test-file`` and co.
  `#96 <https://github.com/useblocks/sphinx-test-reports/issues/96>`_
* Improvement: JSON-Parser allows to set custom options in test-cases, like ``status`` or even ``id``.
  See :ref:`tr_json_mapping` for examples. `#99 <https://github.com/useblocks/sphinx-test-reports/issues/99>`_

1.1.0
-----
:Released: 17.01.2025

* Bugfix: Compatible with Sphinx-Needs >= 4.0.
* Bugfix: Path handling is os independent.
* Improvement: Referenced target_option in `tr_link` can contain a comma separated list.
* Improvement: The new :ref:`json_parser` is introduced.
* Improvement: Template file encoding could be configured. See :ref:`tr_import_encoding`.
  `#60 <https://github.com/useblocks/sphinx-test-reports/issues/60>`_
*  Improvement: Supporting JSON files containing test results: :ref:`json_parser`.
*  Improvement: Implemented :ref:`tr_json_mapping` config option for JSON mapping.

1.0.2
-----
:Released: 21.12.2022 🎄

* Bugfix: Links in `test-suite` and co. do not raise error.
  `#51 <https://github.com/useblocks/sphinx-test-reports/issues/51>`_
* Improvement: Allows empty text and message fields, which allows integration of ctest junit files
  `#49 <https://github.com/useblocks/sphinx-test-reports/issues/49>`_

1.0.1
-----
:Released: 04.11.2022

* Improvement: ID length can be configured to avoid conflicts. See :ref:`tr_suite_id_length` and :ref:`tr_case_id_length`.
  `#45 <https://github.com/useblocks/sphinx-test-reports/issues/45>`_
* Bugfix: Multiple testsuites get documented correctly.
  `#40 <https://github.com/useblocks/sphinx-test-reports/issues/40>`_

1.0.0
-----
:Released: 26.09.2022

* Improvement: Supporting `Sphinx-Needs <https://sphinx-needs.readthedocs.io/en/latest/>`__ ``>= 1.01`` only.
* Improvement: Migrated nosetests to pytest.

0.3.7
-----
:Released: 09.06.2022

* Improvement: Nested test suites are supported (like in Robot Framework 5.0)
  `#30 <https://github.com/useblocks/sphinx-test-reports/issues/30>`_

0.3.6
-----
:Released: 12.11.2021

* Improvement: Added support for parallel modes.
  `#20 <https://github.com/useblocks/sphinx-test-reports/issues/20>`_
* Improvement: Support getting skipped tests.
  `#18 <https://github.com/useblocks/sphinx-test-reports/issues/18>`_

0.3.5
-----
:Released: 18.06.2021

* Bugfix: Minor bugfixes

0.3.4
-----
:Released: 30.04.2021 (Recalled, contains major bugs)

* Bugfix: Removed Sphinx 4 deprecation warnings

0.3.3
-----
* Improvement: Added :ref:`test-report` directive.
* Improvement: Introduces :ref:`tr_file`, :ref:`tr_suite` and :ref:`tr_case` options to customize names.
* Improvement: Not found files will throw warning instead of exception so that build goes on.
* Improvement: Provides css_classes ``tr_passed``, ``tr_failure``, ``tr_skipped`` to colorize needs and their rows in tables.
* Bugfix: Stabilised extension initialisation phase.


0.3.1
-----
* Improvement: Support of case and table colors based on ``result``.
* Bugfix: Hash-Id for autogenerated test-cases size was increased.


0.3.0
-----
* Improvement: Using `sphinx-needs <https://sphinx-needs.readthedocs.io/en/latest/>`_ for data representation
  and filtering.
* Improvement: New directives :ref:`test-file`, :ref:`test-suite` and :ref:`test-case`.
* Improvement: New possibilities to :ref:`filter test data <filter>`.
* Improvement: Much better documentation.

0.2.1
-----
* Skipped support für Python < 3.5.
* Bugfix: junit-file-format of pytest > 5.1.0 supported. `#8 <https://github.com/useblocks/sphinx-test-reports/issues/8>`_


0.2.0
-----

**Initial start for the changelog**

* Improvement: added directive ``:test-env:`` to take tox-envreport.json as input and create a table.
