.. _changelog:

Changelog
=========

Unreleased
----------

New and Improved
................

- ✨ C/C++: a comment directly above an ``#if`` that wraps one declaration documents that declaration
  (rule 7 of :ref:`attachment`). A one-line need, a multi-line need or a ``@need-ids:`` reference directly above an
  ``#if``, ``#ifdef`` or ``#ifndef`` whose first arm holds one function, type, ``typedef``, variable or ``#define``,
  and whose ``#elif`` and ``#else`` arms declare nothing else, is attached to it, as if the ``#`` line were not there.
  **This changes what existing projects record**: such a marker was attached to no entity, with a
  ``codelinks.marker_above_conditional`` warning. The warning is gone, and its ``scope``, its ``tagged_scope`` and its
  need's code location now name the declaration. Above one data member or enumerator, they name the class, struct,
  union or enum around it, as without the ``#if``. The need's ID, title, type, links and URL fields do not change.
  To keep a comment off the declaration, leave a blank line between it and the ``#if``: it is then about the namespace
  or class around it, or about none, as before.
  Above an include guard (or a flag's default written as one, ``#ifndef X`` then ``#define X`` with no value), a
  condition that names ``__cplusplus``, several declarations, a nested ``#if`` or ``#include``, or an ``#else`` that
  declares something else, a marker is still attached to nothing, with the warning. So is one above a declaration the
  grammar cannot read, with one exception: a function prototype with one macro the grammar does not know between its
  parameters and the ``;``, on the same row or the next (``void f(int a) EXPORT;``, FreeRTOS's
  ``... PRIVILEGED_FUNCTION;``), is one declaration, and the marker is attached to it, unless the function's name and
  parameters take at most ten characters and the macro is longer, or the function has a trailing return type. Two such
  macros, a macro with arguments, or a macro after a variable are still refused. The libclang engine attaches no
  marker to any entity, as before. An environment of an earlier version is read again once after the upgrade.

- ✨ C/C++: a marker above a macro, a ``typedef`` or ``using`` alias, a variable or a type nested in a class is
  attached to it (rule 9 of :ref:`attachment`). A one-line need, a multi-line need or a ``@need-ids:`` reference
  directly above (or after it on its line) a ``#define``, a ``typedef``, a ``using`` alias,
  a variable outside every function body
  (``extern``, ``static``, ``const``, an array, a function pointer, a variable template, a static member's definition),
  or a struct, class, union or enum nested in a class now records that entity as its ``scope``:
  kind ``macro``, ``typedef``, ``variable``, or the nested type's own kind,
  named as its declaration writes it, inside its namespaces and classes (a macro by its name alone).
  **This changes what existing projects record**: such a marker used to be attached to nothing (at file level)
  or to the namespace or class around it,
  so its ``scope``, its ``tagged_scope`` and its need's code location
  (the entity a need's source names, ``semantic``) now name the variable, macro or typedef instead -- for example
  ``variable ns::counter`` where it read ``namespace ns``. The need's ID, title, type, links and URL fields do not
  change, and nor does any reference's target need. A marker on a data member (a static one too), a member
  ``typedef`` or ``using`` alias or an enumerator stays with the class, struct or enum around it, as before, and so
  does one inside a function's body. The libclang engine attaches no marker to any entity, as before. An environment
  of an earlier version is read again once after the upgrade.

- ✨ C/C++: a bare-metal GNU toolchain's C library is found with no configuration
  (:ref:`preprocessor_sysroot_derived`). An entry of ``compile_commands.json`` whose compiler is named with a
  directory (``/opt/gcc-arm/bin/arm-none-eabi-gcc``, or a path relative to the entry's ``directory``), with no
  ``[preprocessor] sysroot`` setting, is now read with the C library beside its compiler, where GCC finds it:
  ``<bin>/../<triple>`` (Arm's GNU toolchain) or ``<bin>/../lib/<triple>`` (Debian's and Ubuntu's
  ``gcc-arm-none-eabi``), the compiler's links resolved, the first that holds ``include/stdio.h``. On upgrade, such
  a project sees more ``#if`` branches decided: an ``#ifdef __NEWLIB__`` that read the ``#else`` branch (no
  ``<stdio.h>`` found) now reads the branch the build compiles. Only for a bare-metal target (its name's last part
  starts with ``eabi`` or ``elf``, and the loaded libclang reads a bare-metal sysroot for it: ``arm-none-eabi``,
  ``aarch64-none-elf``, ``riscv64-unknown-elf``, ``powerpc-eabi``; not generic ELF such as ``x86_64-elf``) and a GNU
  driver (``<triple>-gcc``, ``-g++``, ``-c++`` or ``-cpp``, with a version or ``.exe``; not ``<triple>-clang``, which
  reads another directory); never for a compiler named without a directory (``PATH`` is not read), an entry passing
  a word before the compiler other than ``ccache``, ``sccache`` or ``distcc`` (``env CPATH=<dir>``, ``time``, a
  wrapper), a word after it that selects other headers, each word judged on its own, also as another option's value
  (one starting with ``-specs``, ``-B``, ``-iwithprefix`` but not ``-iwithprefixbefore``, or
  ``-no-canonical-prefixes``; a response file, ``@file``, in any position; any long option but ``--std``,
  ``--param``, ``--coverage``, ``--pedantic``, ``--pedantic-errors``, ``--sysroot``, ``--target`` and ``--``, since
  GCC reads ``--spec`` as ``--specs`` and ``--include-with-prefix`` as ``-iwithprefix``; the items of a ``-Wp,``
  list read alike), an entry whose target is not its compiler's (its own ``--target``), a header no entry includes
  or a file no entry applies to; such an entry is read as before. The
  ``sysroot`` setting, when set, and an entry's own ``--sysroot`` always win. An entry's ``--specs`` words are read
  as the next entry says. What a build's environment selects (``CPATH``,
  ``C_INCLUDE_PATH``, ``COMPILER_PATH``, ``GCC_EXEC_PREFIX``) is not seen.
  ``sphinx-build -v`` (``codelinks analyse --verbose``) logs each one derived, at least once per build (each
  parallel worker may repeat it). A
  toolchain installed, removed or moved there reads the documents it changes again. Not found still: the C++
  standard library, Linux cross and MinGW toolchains' headers.

- ✨ C/C++: an entry with ``--specs=NAME`` (or ``-specs=NAME``) words derives its C library as above when each spec
  file ships with the toolchain and does not change which headers GCC reads, or changes them only as
  ``nano.specs`` does (:ref:`preprocessor_sysroot_derived`), for an Arm EABI toolchain (``arm-none-eabi``) only:
  GCC's own spec names were measured for that target with GCC 13. The file is read from the directories GCC 13.2
  searches for it (``<sysroot>/lib``, ``<bin>/../lib/gcc``, ``<bin>/../lib/gcc/<triple>/<version>``, ...), every
  copy there the same, with exactly one ``<version>`` directory, never from the project. ``nosys.specs``,
  ``rdimon.specs`` and the other link-time files of the Arm GNU toolchain and of Debian derive as an entry without
  them; with ``nano.specs`` the toolchain's ``include/newlib-nano`` is read first, as GCC reads it, so an STM32
  project built with ``--specs=nano.specs --specs=nosys.specs`` now sees newlib-nano's ``newlib.h``
  (``_NANO_FORMATTED_IO``, ``_NANO_MALLOC``). Anything else in a spec file (``%include``, a compile-time spec such
  as ``cpp`` or ``cc1``, ``picolibc.specs``), a spec file found only in the project, the two-word spelling
  ``--specs nano.specs``, a ``nano.specs`` word right after an option that may take it as its value
  (``-Xlinker --specs=nano.specs``), a ``nano.specs`` entry that also names an ``-isysroot``, and a second spec file
  that defines or renames ``nano.specs``' own names still derive nothing. A spec file edited between builds reads the documents it
  changes again.

- ‼️ A reference marker's ids are read by one ID-list grammar (:ref:`need_id_refs_ids`), the one ubCode is to read
  them by, in every language and comment form, where the text after the marker was split on commas and whitespace alone.
  Brackets separate the ids: ``\satisfies [REQ_1, REQ_2]`` gives ``REQ_1`` and ``REQ_2``, where it gave ``[REQ_1`` and
  ``REQ_2]``, two unknown needs. A span in parentheses or braces is no id: Doxygen's ``(short description)``
  (``\satisfies REQ_1 (stops the motor)``) and a ``{type}`` after a space were read as ids and warned as unknown needs.
  Braces right after the marker hold the ids, a Doxygen alias's arguments: ``@implements{REQ_1,REQ_2} REQ_3`` gives
  ``REQ_1`` and ``REQ_2``, where it gave ``{REQ_1``, ``REQ_2}`` and ``REQ_3``. Fewer ids than before: nothing after an
  alias's ``}`` is read; a ``(``, or a ``{`` after a space, that is never closed hides every id after it
  (``REQ_1 (stops REQ_2`` and ``REQ_1 {see REQ_2`` give ``REQ_1``); a whole list in parentheses, or in braces after a
  space, is no reference and warns of nothing (``\satisfies (REQ_1, REQ_2)``); an id that holds a ``(`` is cut there --
  write it in braces right after the marker, ``@need-ids:{REQ(1)}`` -- and one that holds a ``[`` or ``]``, or a
  ``{`` and the ``}`` that closes it, can no longer be referenced at all (``@need-ids:{REQ_{1}}`` gives ``REQ_{1``). A
  one-line need written after the ids on the same line is still read as ids, but without its brackets:
  ``\verifies REQ_2 [[A title, IMPL_1]]`` now gives ``IMPL_1`` rather than ``IMPL_1]]``, so the one-line need's own id
  (or a need of that id) gets the marker's reference, flagged only by the warning below, while ``A`` and ``title``
  still warn; write the one-line need on a line of its own.
  A ``)`` or ``}`` that closes no span, a namespaced ``ns::REQ_1`` and a part
  ``REQ_1.p1`` are still one id each. ``env_version`` is 21, so the first build after the upgrade reads every document
  again.

  Each marker whose ids are now read differently warns at its line, for each analysis that reads its file, naming
  the ids read now and the ids read before (``codelinks.id_list_changed``; ``codelinks analyse`` prints it too),
  including a marker that now gives no id: ``reference ids now read as REQ_1 (before: REQ_1, (stops, REQ_2; see how
  the ids are read in the codelinks documentation)``. Only text holding a parenthesis, a bracket or a brace can read
  differently, and only that text is read the old way too. It is a migration aid: a line written for the grammar
  (``[REQ_1, REQ_2]``, a ``(description)``) warns too, so check each warned line,
  rewrite those whose ids are not the ones meant, and then add ``codelinks.id_list_changed`` to ``suppress_warnings``.
  Under ``-W`` it fails the build until then. It is to be removed in a later release, with the old reading.

- 👌 ``comment_type = "csharp"`` is accepted for C#, as ubCode writes it, and is the same as ``"cs"``
  (:ref:`discover_config`): one ``ubproject.toml`` with a C# project serves both tools, where it stopped the build and
  ``codelinks analyse``. ``codelinks discover --comment-type csharp`` is accepted too. Any other spelling is still
  refused, by a message whose list of accepted values now holds ``csharp``.

- 👌 Importing ``sphinx_codelinks`` no longer imports Sphinx, Sphinx-Needs, typer or jsonschema: the extension's
  ``setup`` is loaded when Sphinx asks for it, so ``extensions = ["sphinx_codelinks"]`` and
  ``from sphinx_codelinks import setup`` work as before. The ``codelinks`` command starts faster: ``codelinks --help``
  took 0.42 s and takes 0.19 s, and importing the libclang engine 0.46 s and 0.09 s (one Linux machine, medians of three).

Fixes
.....

- 🐛 ``tree-sitter-c-sharp`` is capped below 0.25 and ``tree-sitter-swift`` below 0.7.5. An environment that
  installed tree-sitter-c-sharp 0.25 lost every marker in a ``///`` comment (0.25 reads a run of them as a node the
  C# comment query does not capture) and in the ``#elif`` and ``#else`` arms of an ``#if`` (0.25 parses only the
  first arm), without a warning. tree-sitter-swift 0.7.5 and later lift limits of the grammar that :ref:`analyse`
  lists, so they would read those files differently from ubCode; they are admitted once ubCode reads Swift with
  them too.

- 🐛 A traced file's remote link names the repository the file is in (:ref:`nested_repositories`). A file of a
  submodule, a nested clone or a linked work tree below ``src_dir`` was linked with the enclosing repository's commit
  and a path below it (``vendor/lib/src/lib.c``), which that commit does not hold, so the link was dead, and nothing
  said so. **Is this breaking for you?** Only if a project traces such files with remote links on, two projects
  trace one file, or a git file is a device:

  - ``remote_url_pattern`` links to the commits of the project's own repository, so the files of another repository or
    clone nested below ``src_dir`` now get no remote link from it, and the project one ``codelinks.nested_repository``
    warning per nested repository, which fails a ``-W`` build. Trace the nested repository as a project of its own,
    with its own pattern, and ``exclude`` it from the first, or add the code to ``suppress_warnings``. With local URLs
    on, the references in these files fall back to the local link. Where the enclosing repository itself tracks the
    files (somebody ran ``git init`` over them), their old link worked, and it is gone too. A ``.git`` directory that
    git does not take for a git directory, an empty one for example, is no repository, and changes nothing.
  - The files of a linked work tree of the project's own repository are linked with that work tree's commit and their
    path in it.
  - Where ``codelinks analyse`` derives the link from the remote, it is the nested repository's own ``origin``, commit
    and root; one without an ``origin``, or on a host no link is derived for, is one warning naming it
    (``codelinks.git_remote``, ``codelinks.git_config``, ``codelinks.git_host``). The ``source`` of a multi-line record
    (``path``, ``root``, ``commit``) describes that repository, with or without a link.
  - A nested repository without a commit, or whose git files cannot be read, gives its files no remote link, with one
    warning naming it and the reason (``codelinks.git_head``, ``codelinks.git_ref``), which suppressing
    ``codelinks.nested_repository`` does not silence.
  - A configured :ref:`git_root` still says which repository ``src_dir`` is in, and no longer covers one nested below.
  - Where two projects under different roots trace one file, a reference still gets the link of each, but one entry
    where both are the same text, and no local link where the other project gives a remote one. Under one root it still
    gets one, but of the first project by name that gives a remote link (else a local one), not of the first by name
    whatever it gives.
  - A git file (``HEAD``, a ref, ``commondir``, ``config``) that is a pipe or a device is refused, not opened, in the
    project's own repository too, where a pipe made the build hang. A ``config`` that is ``/dev/null``, as a sandbox
    may mask it, is then a ``codelinks.git_config`` warning rather than ``codelinks.git_remote``; the links from a
    pattern stay.

  Any other project, with no repository, no ``.git`` file and no unreadable ``.git`` directory below its ``src_dir`` and
  no second project that traces its files, sees no change.
  ``env_version`` is 29, so the first build after the upgrade reads every document again.
  (`#2735 <https://github.com/useblocks/sphinx-needs/issues/2735>`__)

- 🐛 C/C++: a marker directly above a stray ``#endif`` or ``#else`` is no longer attached to the one declaration
  wrapped by the ``#if`` after it, but to nothing, with the ``codelinks.marker_above_conditional`` warning (rule 7 of
  :ref:`attachment`), where the grammar leaves that line as a bare token, as it can in unfinished source. Only a
  development version with the ``#if`` rule above attached it so; no release did.

- 🐛 ``get_oneline_needs = false`` is honoured (:ref:`get_oneline_needs`). **A project that wrote** ``false`` **and still
  relied on its one-line needs loses them**: the value was overwritten with ``true`` on every path, so its needs were
  created all the same; remove the key, or set ``true``, to keep them. A project that does not set the key, or sets
  ``true``, sees no change: one-line needs are read, as they were (the documentation gave ``False`` as the default).
  With ``false``, in ``ubproject.toml`` or in ``conf.py``, ``codelinks analyse`` and a build read no one-line need and
  give none of the one-line parser's warnings (``codelinks.oneline``), nor any other warning about a one-line marker
  (``codelinks.duplicate_need``, ``codelinks.marker_above_conditional``), while multi-line needs and ``@need-ids:``
  references are read as before. The rules of ``oneline_comment_style`` are then not checked, and its start and end
  sequences are no markers of the project. The first build after the upgrade reads the documents of a project that
  wrote ``false`` again, by itself (#1889).

  **A value that is no boolean** (``"false"``, ``0``, ``1``), which was overwritten unread, **now stops the build and**
  ``codelinks analyse`` (exit code 2) with a configuration error, as for ``get_need_id_refs`` and
  ``get_multiline_needs``: ``Schema validation error in field 'get_oneline_needs': 0 is not of type 'boolean'``.
  Write ``true`` or ``false``.

  **A project that wrote** ``false`` **for both** ``get_need_id_refs`` **and** ``get_oneline_needs`` had its one-line
  needs traced all the same, and now traces nothing (unless ``get_multiline_needs`` is on), without a warning.

- 🐛 No list is written into a references field that a project declares as something else. Where a project declares
  the field of its ``@need-ids:`` references itself, its declaration wins, and ``needs_fields = {"code_url": {}}``
  makes ``code_url`` a string field: the list of links was written into it all the same, and every referenced need
  failed the schema validation (an ``ERROR`` each). Nothing is written now into a field that is not a list of strings
  on the need's type, such as a string or a list of integers. The need keeps the value it has, its references do not
  count as attached, and one ``codelinks.config`` warning per need type and field says so, beside the one that names
  the cure (:ref:`need_id_refs_in_build`). **Is this breaking for you?** Only if a project declares the field as
  anything but a list of strings and reads the links from it all the same, in ``needs.json``, in a filter or on the
  need's card: they are no longer there. Remove your declaration of the field, and the extension's own, a list of
  strings, holds them.
  (`#2730 <https://github.com/useblocks/sphinx-needs/issues/2730>`__)

- 🐛 A ``src-trace`` whose ``:directory:`` names no directory below ``src_dir``, or whose project's ``src_dir``
  does not exist, now warns once at the directive, where it traced nothing and said nothing, so every need of that
  scope was lost without a finding (:ref:`directive`): ``codelinks.missing_directory`` ("src-trace: :directory:
  '<directory>' does not exist below the src_dir of project '<project>'") and ``codelinks.src_dir`` ("src-trace:
  project '<project>': src_dir '<src_dir>' (in ubproject.toml) does not exist"), each naming the path as it is
  written. A ``:file:`` scope under a missing ``src_dir`` gets the ``codelinks.src_dir`` warning too, where it named
  the file below the missing directory (``codelinks.missing_file``). A build with ``-W`` that has one fails until
  the path is fixed or ``suppress_warnings`` lists the code. A project no directive traces already warned when its
  references are scanned, a URL setting on (``codelinks.need_id_ref``). The remote links play no part: neither case
  warns about git.

- 🐛 The git root of a ``src_dir`` that is itself the root of a work tree inside another repository's -- a
  submodule, a nested repository, a linked worktree placed inside the main checkout -- is that work tree
  (:ref:`git_root`). The search for the nearest ``.git`` tested ``src_dir`` itself after all its parents, so the
  enclosing repository won: every remote link of such a project named the outer repository's commit and a path
  relative to it (``ext/src/lib.cpp``), which the submodule does not have, and its references' root was the outer
  work tree. A ``src_dir`` below the nested root was already right. A ``.git`` directory with no ``HEAD`` at
  ``src_dir`` (an interrupted ``git init``) is now that project's git root too, so it gets no remote links, warned
  as a ``HEAD`` (``codelinks.git_head``) and a ``config`` (``codelinks.git_config``) that do not exist, where the
  enclosing repository's commit used to be taken: a directory with a
  ``.git`` but no ``HEAD`` is no work tree, never the enclosing repository's, as Sphinx-Needs' own git reader rules.
  ``env_version`` is 22, so the first build after the upgrade reads every document again.
  (`#2706 <https://github.com/useblocks/sphinx-needs/issues/2706>`__)
- 🐛 A ``remote_url_pattern`` that cannot be filled -- an unknown placeholder (``{rev}``, ``{end_line}``), an
  unbalanced brace, or a format specification the values do not take (``{commit:d}``) -- is a
  ``codelinks.remote_url_pattern`` warning when the configuration is read, naming the project and the placeholder or
  the error, and the project's remote links are left out, as without a commit: its references fall back to the local
  URL, where ``local_url_field`` is a field of its own (:ref:`remote_url_pattern`). It used to stop the Sphinx build at the first link with a ``KeyError`` crash
  report, and ``codelinks analyse`` with a traceback; ``codelinks analyse`` now warns the same way and writes
  ``remote_url`` as ``null`` for the project, with :ref:`set_remote_url` on or off (no link derived from ``origin``
  in its place). Every other pattern is filled as before, except one whose fill depends on the line's type:
  ``{line}`` is text in a created need's link (``3``, or ``3-L5`` for a marker spanning lines) and a number in a
  reference's, so ``{line:d}`` (which failed for every created need), ``{commit:{line}}`` (for a spanning one) and
  ``{line:03}`` (which wrote ``#L300`` for a need and ``#L003`` for a reference) are flagged now.
  (`#2707 <https://github.com/useblocks/sphinx-needs/issues/2707>`__)
- 🐛 A git file the build cannot read -- the git directory, a ``.git`` file, ``commondir``, ``HEAD``, a branch ref or
  ``packed-refs``, at a mode the user may not read, or a directory where a file belongs -- is one warning naming it and
  the error (``codelinks.git_head``, or ``codelinks.git_ref`` for the ref), and the project gets no remote links, as an
  unreadable ``config`` already was a warning (:ref:`git_root`). It stopped the Sphinx build and ``codelinks analyse``
  with a ``PermissionError``; with ``src_dir`` at or above the repository's root, discovery stopped first, at the
  unreadable ``.git``. Discovery now never descends into a ``.git`` directory (:ref:`src_dir <source_dir>`), so it
  stops nothing, and a source-suffixed file git keeps there is no longer traced. One case still stops discovery: a
  ``.git`` FILE that cannot be read (a linked worktree's or a submodule's) above ``src_dir``, that is for a
  ``src_dir`` below that work tree's root, with ``gitignore`` on. Each project's git warning, ``git root is not
  found`` included, is made once per project in a build rather than once per ``src-trace`` directive (under
  ``-j N``, once per reading process that analyses the project).
  (`#2708 <https://github.com/useblocks/sphinx-needs/issues/2708>`__)
- 🐛 ``remote_url_field`` equal to ``local_url_field`` with both URL kinds on is one ``codelinks.config`` warning naming
  both settings, and the field holds the remote URL; the local URL is not written (``local_url_field``). The build
  used to stop at start-up with Sphinx-Needs' "Duplicate need field" error, which named neither setting;
  ``codelinks analyse`` now gives the warning too.
  (`#2709 <https://github.com/useblocks/sphinx-needs/issues/2709>`__)
- 🐛 C++: a marker before a ``friend`` declaration or definition of a function documents that function, as Doxygen
  documents a friend (:ref:`attachment`). A one-line need, a multi-line need or a need-id reference directly above
  a friend function, operator or template whose name is a plain identifier or operator name
  (``friend void swap(Widget&, Widget&);``, a hidden friend defined in its class, ``friend bool operator==(…)``,
  ``friend std::ostream& operator<<(std::ostream&, const Widget&);``,
  ``template <typename T> friend void visit(Widget&, T);``), or after it on its line, is now attached to that
  function, named as the compiler names it: in its namespace, whatever classes are around it (``ns::swap``,
  ``ns::operator==``). Such a marker was attached to the class around the friend, and a marker before any other
  friend still is: a friend class (``friend class Other;``), which is no entity; a friend whose name is qualified
  (``friend void ns2::q(int);``, ``friend void ::g(int);``, a member of another class such as
  ``friend void Other::g();``), whose lookup is not resolved; a friend whose name carries an attribute or
  parentheses (``friend void f [[maybe_unused]] (W&);``, ``friend void (f)(W&);``); a friend whose head the grammar
  misreads (a conversion operator, constructor or destructor of another class such as
  ``friend X::operator int() const;``, a macro before the return type; a parse error in a hidden friend's body does
  not count while the grammar still reads a body); a hidden friend whose body is only macro statements without
  ``;`` (``{ M(w) }``), which the grammar reads as a declaration running on to the next ``;``, so a marker after it,
  before the next member, stays with the class too; a defaulted or deleted friend operator (``= default``,
  ``= delete``); a specialisation (``friend void f<>(W);``, ``operator== <>`` in a class template); and a friend
  returning a pointer to a function or to a member function.
  ``env_version`` is 23, so the first build after the upgrade reads every document again.
  After lennard-ub's prototype in `#2600 <https://github.com/useblocks/sphinx-needs/pull/2600>`__.
- 🐛 Multi-line needs: a ``*`` followed by a tab is a block comment's line leader, as a ``*`` followed by a space is
  (:ref:`multiline_needs`). A ``/* … */``, ``/** … */`` or ``/*! … */`` comment whose lines start with a star and a
  tab, as tab-indented C writes them, kept its leaders, so its open word sat behind a star and drew a
  ``multiline_need_header`` warning instead of producing the need. Such a block, and one mixing the two leaders line
  by line, now produces the need, each leader taking the star and one tab (a second tab is the line's indentation).
  A block in which one line lacks the leader still keeps every leader, and its ``multiline_need_unterminated``
  message now names the missing leader as the likely cause when its other lines carry tab leaders. One-line needs
  and ``@need-ids:`` references in such comments are found as before. ``env_version`` is 24, so the first build
  after the upgrade reads every document again. After lennard-ub's prototype in
  `#2600 <https://github.com/useblocks/sphinx-needs/pull/2600>`__.

- 🐛 C, C++, C# and Go: a Doxygen command line holding a comma in a ``/**``, ``/*!``, ``///`` or ``//!`` comment
  (``* @param a First operand, the augend``) is a ``doxygen_tag`` warning rather than a need with the id
  ``the augend``, under the default start sequence ``@``: the rule ``--!`` comments in VHDL follow, with the same
  command list (:ref:`oneline_invalid`). So a marker whose title starts with a Doxygen command in such a comment
  is now that warning, and no need: ``@brief Does a, IMPL_1``, and also ``@test the parser, TEST_1`` or
  ``@todo …, ID``, since ``test``, ``todo``, ``note`` and the one-letter ``a``, ``b``, ``c``, ``e``, ``n`` and ``p``
  are Doxygen commands. The commands are matched with their case, so a title that starts with a capital letter
  (``@Test the parser, TEST_1``) is still a need, as is the marker in a ``//`` or ``/* */`` comment or under
  another start sequence (``[[``): those, Go's ``//`` documentation comment included, are read as before.
  (`#2171 <https://github.com/useblocks/sphinx-needs/issues/2171>`__)

- 🐛 C/C++: a ``compile_commands.json`` entry in the ``command`` form written on Windows is read with its
  backslashes. Its ``command`` string was split by POSIX shell rules, which remove every backslash, so a
  compiler's path such as ``C:\gnu\bin\arm-none-eabi-gcc.exe`` lost the target its name carries and every
  ``-I``, ``-isystem`` or ``-include`` path holding one named a directory that does not exist. The string is now
  split by one rule on every machine: words are separated by ASCII space, tab, line feed and carriage return
  only, and a backslash escapes a quote, a backslash or one of those four and is kept before any
  other character. A command written by a POSIX shell splits as before, but in these ways: a backslash before any
  other character is kept (``a\b`` stays ``a\b``, was ``ab``); inside double quotes a backslash before a single
  quote or whitespace escapes it (``"a\ b"`` is ``a b``, was ``a\ b``); a word made only of empty quotes (``''``)
  is no argument (was an empty one); and a trailing backslash or an unclosed quote is read rather than making the
  whole database unreadable.
  (`#2692 <https://github.com/useblocks/sphinx-needs/issues/2692>`__)

- 🐛 C/C++: which parses take the ``[preprocessor] sysroot`` setting
  (:ref:`preprocessor_sysroot`). Two corrections, measured with libclang 18.1.1 and against GCC:

  - On a glibc (``gnu``) Linux machine, a Linux triple with no environment, of the machine's own architecture, is the
    machine itself, as libclang reads it (measured on an x86-64 Linux machine: the same search list and the same
    ``__GLIBC__`` as no target): on such a machine a compiler named for one (``x86_64-redhat-linux-gcc``, ``x86_64-suse-linux-gcc``,
    ``x86_64-amazon-linux-gcc``), an entry's own ``--target=x86_64-redhat-linux`` and a
    ``[preprocessor] target = "x86_64-redhat-linux"`` setting no longer take the ``sysroot`` setting, and read the
    machine's own headers rather than the sysroot's. The cost: a cross toolchain for the machine's own architecture
    whose name names no environment (``x86_64-poky-linux-gcc``) and whose entry passes no ``--sysroot`` is read as
    the machine too, and no longer takes the setting.
  - An entry's ``-isysroot`` no longer keeps the setting out where libclang reads the setting's sysroot beside it:
    measured, ``arm-none-eabi``, ``aarch64-none-elf``, ``riscv64-unknown-elf``, ``powerpc-eabi``, Linux with the GNU
    and musl environments (``aarch64-linux-gnu``, ``x86_64-redhat-linux``, ``x86_64-linux-musl``), Android
    (``aarch64-linux-android21``), MinGW, FreeBSD and WASI. GCC keeps reading its own C library with ``-isysroot`` given, and libclang found none
    in it, so such an entry found no C library for a bare-metal target, and for a Linux one the machine's
    ``<stdio.h>``, then missed ``<bits/libc-header-start.h>`` on a multiarch machine. The setting is now passed
    beside it, and its ``-isysroot`` still places its ``=``-prefixed directories (``-I=/inc``). Where libclang does
    not read the setting beside it (macOS, iOS, DriverKit and the ``*-darwin`` spellings, where it is the SDK;
    Cygwin; generic ELF such as ``x86_64-elf``; ``aarch64-unknown-none``; PS4, PS5; MSVC; ``ve-unknown-linux-gnu``
    and ``aarch64-unknown-linux-ohos``), and for a target it
    cannot answer for, ``-isysroot`` stays the entry's own, as before. Which it is, is asked of the loaded libclang,
    once per target, by a parse in memory.

  A project with a ``sysroot`` setting whose entries pass ``-isysroot``, or whose compilers are named
  ``x86_64-redhat-linux-gcc`` and the like, may see other ``#if`` branches traced. The docs now also say that
  Debian's and Ubuntu's ``arm-none-eabi-gcc -print-sysroot`` prints an empty line (the setting is
  ``/usr/lib/arm-none-eabi`` there). ``env_version`` is 17, so the first build after the upgrade reads every
  document again.

- 🐛 C/C++: a file an entry read as written did not find is read once it appears. An entry a header is read
  through whose target is unknown (a target libclang does not model, or one refused while a parse without it was
  not), or whose every parse was refused, reads the project files it includes as written, but recorded none of the
  files it did not find: a file that appeared later, a generated header included through it, stayed unread, and so
  did the headers only that file includes, until something else changed or the build was clean. Such an entry now
  records every place where its read looked for a file and did not find it: for each ``#include`` and
  ``#include_next`` line, in any ``#if`` branch, and each forced include that its lexical closure could not resolve,
  the places that lookup searched (an angled name on the include path only), unless its parse, when it had one,
  found a file for that line; and what that parse did not find (:ref:`preprocessor_missing_includes`). As for an
  entry whose target is known, a file appearing at a place searched before the one the parse found (a project
  ``inc/stddef.h`` in front of the system one) is not watched. These places also join the one record kept for the
  whole analysis, which past 1,024 places watches directories instead: then a file added to or removed from any of
  them, such as a generated-header directory on the include path, reads the ``src-trace`` document again and runs its
  analysis again (for a project no directive traces, analyses that project again), without parsing any entry again. ``env_version`` is 16, so the first build after the upgrade reads
  every document again.
  (`#2654 <https://github.com/useblocks/sphinx-needs/issues/2654>`__)

- 🐛 C/C++: the libclang engine leaves out of a ``compile_commands.json`` entry every option measured to make
  its parse write, modify or delete a file or print on standard output, and hardens it against reading standard
  input. Measured with libclang 18.1.1, an entry could, through options the engine passed on: make the parse write
  a dependency file, an include graph, a header-include list, or a directory holding a copy of every header the
  parse read (``-dependency-file``, ``-dependency-dot``, ``-header-include-file`` and ``-module-dependency-dir``,
  handed on by ``-Xclang``, ``-Xclang=``, ``-Xpreprocessor`` or in a ``-Wp,`` list, also behind another
  pass-through option such as ``-Xlinker`` in clang-cl mode; ``-MD -MF`` handed to the driver by
  ``-Xopenmp-target`` or clang-cl's ``/clang:``), a diagnostic log (``-diagnostic-log-file``) or a
  compilation-database fragment (``-gen-cdb-fragment-path``, a relative one under the entry's directory, or under
  the entry's own ``-working-directory``); write a module cache, beside the entry or in the user's cache
  directory, and delete old modules from it (``-fmodules``); apply whatever a ``--config`` file, or a default
  configuration file in a ``--config-user-dir=`` or ``--config-system-dir=``, holds, writers included; print on
  standard output (``-Xclang -dependency-dot -Xclang -``, ``-Xclang -fdump-record-layouts-complete``, ``-Xclang
  --show-includes``, the driver's ``-print-…`` queries, ``--version``, ``--autocomplete=``, clang-cl's
  ``/showIncludes`` and ``/?``); read the translation unit from standard input instead of its own file
  (``-mcpu=help``, ``-mtune=help``, ``-print-supported-cpus``); and read standard input, or wait on a pipe,
  through an option naming one. What is claimed now comes in three levels, in the driver modes the filter
  models (``gcc``, ``g++``, ``cpp`` and ``cl``; an entry with another ``--driver-mode=`` is read in the GNU mode):

  1. **Guaranteed**: for every option the filter's design note audits (every option of clang 18.1.1 that hands
     an argument on, the driver's queries and its actions) and every route measured before, the parse writes
     no file and prints nothing on standard output. Every word read as an option goes through the same rules,
     wherever it comes from, and an option waiting for its value at the end of the command line or of a
     configuration file is left out rather than take the next one's first word.
  2. **Hardening, not a guarantee**, on Linux and macOS (on Windows no path is examined): an option naming
     standard input, a pipe or a device (``/dev/null`` excepted; a macro definition such as ``-DTTY=/dev/tty``
     is text, and is kept), and an ``-include`` whose relative file is one in a folder the entry names, are left
     out, so the parse does not read standard input or wait on a pipe for an option of the entry; a source file
     or a header can still ``#include`` such a path itself.
  3. **Out**: anything the source text asks for, which is read as named.

  Behind ``-Xclang`` and ``-Xpreprocessor``, and in a ``-Wp,`` list, only what changes what the parse reads is
  now kept (:ref:`preprocessor_compile_db` lists it), a ``-Wp,`` list keeps those values and loses the others,
  a ``--config`` file named by a path is read in its place, as clang 18 reads it (a byte that is not UTF-8
  passed on unchanged, at most 256 files and 100 000 words for an entry), and filtered like the command line,
  and every parse is given ``--no-default-config``. What changes, **on
  upgrade**:

  - read now, where the parse was refused and the file read as written: an entry using a CMake precompiled
    header this libclang cannot load (``-Xclang -include-pch``), one with Chromium's ``-Xclang -add-plugin``
    and ``-plugin-arg-…``, and one naming a C++20 module (``-fmodule-file=``) this libclang cannot load;
  - ``-include-pch`` is left out in both spellings: CMake's form, which pairs it with ``-include
    <header>``, reads the header as text; an entry with a precompiled header and no paired ``-include``
    loses what the header defined;
  - a modular build is read with textual inclusion, so a macro a module does not export can be visible to a
    file, and one a module's header undefines can be hidden;
  - a ``--config`` file named without a directory, which clang looks for in its own folders, is left out,
    and so is one clang would not read; one named by a path is read in its place and filtered like the
    command line;
  - a carried option that changes what is read but is not on the list (``-Xclang -ffast-math``) is left out,
    so its arm is read as without it;
  - ``-Wp,-DX,-MD,dep.d``, which a compile refuses, is read with ``X`` defined.
  - an entry whose ``--driver-mode=`` is ``flang``, ``dxc`` or an unknown value is read in the GNU mode, and an
    option waiting for its value at the end of the command line (``-Xlinker``, ``-mllvm``) is left out rather
    than passed on alone.

  ``env_version`` is 15, so the first build after the upgrade reads every document again.

- 🐛 ``src-trace`` written in the content of a need that Sphinx-Needs' ``needimport`` creates is not run, and draws
  nothing: it creates needs, and Sphinx-Needs runs no such directive in an imported need's content, where the
  needs.json's records are the needs. Sphinx-Needs reports it once (``needs.import_nested``), whether the imported
  need is drawn or hidden, so a ``-W`` build that imports such a file fails where it passed; add
  ``"needs.import_nested"`` to ``suppress_warnings`` to silence it. It takes the Sphinx-Needs release that adds
  ``generative_directive``; with an earlier one ``src-trace`` runs there as before.
  (`#1320 <https://github.com/useblocks/sphinx-needs/issues/1320>`__,
  `#2658 <https://github.com/useblocks/sphinx-needs/issues/2658>`__)

- 🐛 C/C++: a file outside the compilation database is read in the language its suffix names. The libclang engine
  read every file it reads with the ``[preprocessor]`` table (a file no compilation database applies to, a header no
  entry includes, every file when the database cannot be read) in the language of the ``[analyse.preprocessor]`` ``std`` setting alone, and its default, ``c++17``,
  read every ``.c`` file as C++: ``#ifdef __cplusplus`` took the C++ branch and ``__STDC_VERSION__`` was undefined,
  so a C project's markers in the other branch were lost, silently. With a C++ ``std``, a ``.c`` file is now read as C
  with a new ``c_std`` setting (default ``c17``), a ``.cpp``, ``.cc``, ``.cxx``, ``.hpp``, ``.hh``, ``.hxx``, ``.C`` or
  ``.H`` file as C++ with ``std``, and a ``.h`` header (or a ``.ci`` or ``.ihl`` file) in a new ``header_language``
  setting, ``"c"`` or ``"c++"`` (default ``"c++"``, as before). A C ``std`` reads every such file as C, as before. A
  file an entry lists keeps the entry's own language and standard (:ref:`preprocessor_language`; the twin of
  useblocks/ubcode#4863). **On upgrade**, a ``.c`` file no compilation database applies to (in a project without one, in a
  directory no ``compile_commands.json`` is found from, or when the database cannot be read) is read as C, while a
  ``.c`` file a readable database does not list is still read through the entry that includes it, or skipped, as
  before; so markers in ``#ifdef __cplusplus``, ``__STDC_VERSION__``, ``#if true`` or ``<stdbool.h>`` (``#ifdef bool``) branches
  can move; its ``.h`` headers stay C++ unless it sets ``header_language = "c"``. A header no entry includes in a
  project with a database keeps both branches of a condition on ``__cplusplus`` or ``__STDC_VERSION__`` whatever its
  language (:ref:`preprocessor_no_includer`), so ``header_language`` changes a header's markers only in a project
  without a database, or where the header's own database cannot be read. ``env_version`` is 13, so the first build after the upgrade reads every document again.

- 🐛 The git remote URL and the current branch are read as git writes them. Two kinds of repository were read wrongly,
  in the Sphinx build and ``codelinks analyse`` alike, remote URLs on or off: one whose remote URL holds a ``%`` (a
  percent-escaped path, ``.../Department%20Name/_git/repo``, stopped the analysis with ``InterpolationSyntaxError``, and
  a ``%%`` was read as ``%``), and, under a locale whose encoding is not UTF-8 (as on Windows), one whose
  ``.git/config`` or branch name holds a non-ASCII character: some, such as ``Ł`` or ``Á``, stopped the analysis
  (``UnicodeDecodeError``); others, such as ``é``, were misread, giving a wrong remote URL, or no commit for the remote
  URLs.
  (`#2617 <https://github.com/useblocks/sphinx-needs/issues/2617>`__)

- 🐛 C/C++: a file the libclang engine did not find is read once it appears. A parse made while a file it includes
  did not exist yet (a generated ``autoconf.h`` or ``config.h`` the first build writes, an ``-imacros`` configuration
  header) stayed in use when the file appeared, so the markers behind the macros it defines stayed hidden until
  something else changed. Each parse now records every place the compiler would have found each file it did not find,
  in the compiler's search order, and an incremental build reads the ``src-trace`` document again, analyses a project
  no directive traces again, or parses a header's entry again, as soon as a file is at one of them
  (:ref:`preprocessor_missing_includes`; the twin of useblocks/ubcode#4971). ``env_version`` is 14, so the first
  build after the upgrade reads every document again.
  (`#2584 <https://github.com/useblocks/sphinx-needs/issues/2584>`__)

- 🐛 ``codelinks analyse`` no longer writes links to the wrong host, nor a remote URL in place of a link, and no build
  warns once per marker about the git host. The ``remote_url`` it derived from the git remote pointed at gitlab.com
  for a self-hosted GitLab, and for an Azure DevOps remote, which giturlparse reads as GitLab; it is now derived only
  for github.com, gitlab.com and a self-hosted GitLab whose host name's first label is ``gitlab``
  (``gitlab.example.com``), each linking to the remote's own host, with a GitLab subgroup kept in the path
  (:ref:`remote_url_in_analyse`). A github.com or gitlab.com remote given as an ``https``, ``git@host:path``,
  ``ssh://`` (also spelled ``git+ssh://``, or ``ssh+git://`` on gitlab.com) or ``git://`` URL, with or without
  ``.git`` or a trailing ``/``, gets the same link as before; so does ``https://gitlab.com:443/...``;
  ``https://github.com:443/...`` and ``ssh+git://`` on github.com now get their github.com link where they got the
  remote URL itself, and a github.com remote spelled ``GitHub.com`` or with user information
  (``https://user@github.com/...``) now gets its github.com link where it got a gitlab.com one. For any other host --
  Bitbucket, Azure DevOps, ``www.github.com``, any other server -- and for a remote URL whose form no link is derived
  from -- a remote whose scheme is not ``https``, ``ssh`` or ``git`` (``http://``, with or without user information),
  a github.com remote that names a port other than ``https``'s ``443``, a ``git@host:path`` remote whose path starts
  with digits the URL parser takes for a port (it built ``https://gitlab.com/5/r/...`` for
  ``git@gitlab.com:12345/r.git``), a port that is not a number, a URL whose host cannot be read
  (``https://[gitlab.example.com]/...``) -- ``remote_url`` is ``null`` where it was a wrong link or the remote URL
  itself, and the analysis warns once per project, ``codelinks.git_host``, naming the host where it can read one. **On
  upgrade**, in a repository without a commit, ``remote_url`` is ``null`` too where it was the remote URL as
  configured, which can carry a credential (``https://oauth2:<token>@...``); and no derived link carries any part of
  the user information, where an ``ssh://``, ``git://`` or ``git+ssh://`` remote whose user name holds an ``@``
  (``user@corp.example:<token>@gitlab.com``) put the token into the link's path. ``codelinks write rst`` reads a
  ``null`` ``remote_url``, which it refused (exit 2) for a record outside a git repository, and writes no
  ``needextend`` for a need none of whose references has one. With :ref:`set_remote_url` on, ``codelinks analyse``
  fills the project's :ref:`remote_url_pattern <remote_url_pattern>` instead, as the Sphinx build does, so any host
  can be linked. The Sphinx build, whose links come from ``remote_url_pattern`` alone, no longer derives a link from
  the remote URL at all: a repository whose ``origin`` is on Bitbucket warned ``codelinks.git_host`` once per marker,
  remote URLs on or off, and failed a ``-W`` build.
  (`#2653 <https://github.com/useblocks/sphinx-needs/issues/2653>`__)

Internal changes
................

- 🧪 With :ref:`set_local_url` on, the extension names its local-link field to Sphinx-Needs, through a private call
  that a Sphinx-Needs without it (9.4.0) is left alone by, so that Sphinx-Needs' unreleased needs.json draft
  ``"2a3"`` leaves the field out of every record it writes: its value is a path into the writing project's own
  output. Nothing a released build writes changes. A project that imports such a file and declares no field of that
  name no longer sees the field in its ``needs.unknown_import_keys`` warning.
  (`#2717 <https://github.com/useblocks/sphinx-needs/pull/2717>`__)

.. _`release:2.3.0`:

2.3.0
-----

:Released: 07.12.2026

Swift is read, through a new ``tree-sitter-swift`` dependency, and a cross build's C library headers through a new
``[analyse.preprocessor]`` ``sysroot`` setting. ``[codelinks]`` follows ``extend``, through ub-project, and is taken
whole from the nearest file, as ubCode takes it. The tree-sitter floor moves to 0.26.1 (``<0.28``), whose core
attaches more markers near a syntax error. The libclang engine no longer writes a compile command's dependency file,
and a header no compilation-database entry includes keeps the branches its build may compile, so its markers can now
clash as ``codelinks.duplicate_need``; a source file that is not UTF-8 is still skipped, now with a
``codelinks.not_text`` warning, where it was skipped without a word or stopped the build. Both warnings fail a ``-W``
build that passed, and ``codelinks analyse`` now refuses a ``[codelinks]`` key of the wrong type (the ‼️ entry).
This release requires Sphinx-Needs 9.4.0 (``>=9.4.0,<10``) and ub-project 1.4.0 (``>=1.4.0,<2``).

New and Improved
................

- ✨ ``[codelinks]`` follows ``extend``: a ``ubproject.toml`` (or any :ref:`src_trace_config_from_toml` file) whose top-level
  ``extend`` names a base file is read with the base, and every file the base extends in turn, through ub-project, by the
  Sphinx extension and ``codelinks analyse`` alike. The ``[codelinks]`` table is taken whole from the nearest file of the
  chain that has one, as ubCode takes it, so a table kept in a shared base is used, and a project's own table replaces the
  base's rather than adding to it. Its relative paths (``src_dir``, ``git_root``, the preprocessor paths) are resolved at the
  directory of the file the table came from (:ref:`a file that extends another <src_trace_config_extend>`). ``extend`` is
  followed from the directory the file is named in, a symlinked ``ubproject.toml`` included, as ubCode follows it. A chain
  that cannot be followed (a cycle, a missing or invalid base) is reported as an unreadable file is. It requires
  ub-project 1.4.0.
  (`#2469 <https://github.com/useblocks/sphinx-needs/issues/2469>`__)
- 👌 Every file of an ``extend`` chain is held, on its own, to the type of each ``[codelinks]`` key (``set_local_url`` a
  boolean, ``outdir`` a string, ``projects`` a table, ...), as ubCode reads every file before it merges them: a base's key
  of the wrong type stops the Sphinx build, naming the base, even where the project's own table replaces it -- as such a
  key in the project's own file always did.
- ‼️ ``codelinks analyse`` refuses a ``[codelinks]`` key of the wrong type as a usage error, naming the file, in a
  project without ``extend`` too, where it accepted it (or, for ``projects``, failed with a traceback).
- ✨ C/C++: a cross build's C library headers. The ``[analyse.preprocessor]`` table takes a
  ``sysroot`` setting, the system root of the cross toolchain (``arm-none-eabi-gcc
  -print-sysroot``); a relative path resolves against the TOML file. A GCC cross compiler
  finds its C library itself and ``compile_commands.json`` does not say where, so the
  libclang engine read a file for a bare-metal target (``arm-none-eabi``) with no
  ``<stdio.h>``, and one for a Linux target (``aarch64-linux-gnu``) with the machine's own
  ``/usr/include``, and an ``#if`` on what the C library defines (``__NEWLIB__``) could take
  the branch the build does not compile. The setting is passed as ``--sysroot`` to each
  parse read for a target other than the machine the analysis runs on, beside an entry's
  own ``-isystem`` directories (still searched first), and never overrides an entry that
  replaces or removes its system directories (``--sysroot``, ``-isysroot``, ``-nostdinc``,
  ``--no-standard-includes``, ``-nostdlibinc``) (:ref:`preprocessor_sysroot`; the twin of
  useblocks/ubcode#5207). Without the setting nothing changes.
- ✨ Swift: ``comment_type = "swift"`` discovers ``.swift`` files and reads markers from
  their ``//``, ``///``, ``/* */`` and ``/** */`` comments (a nested block comment is one
  comment), parsed with the ``tree-sitter-swift`` grammar, a new dependency (``>=0.7.4``).
  A ``/*`` the grammar reads inside a string literal is string content, never a marker. A
  marker is attached to the declaration next to it, by the rules every language follows
  (:ref:`attachment`): a class, struct, enum, actor, extension or protocol, a function
  (free, local or member), an operator function, an initializer, ``deinit``, a subscript, a
  property of a type, a ``typealias``, an ``associatedtype`` or a macro; a marker in the
  accessor of a type's property documents that property. A declaration's attributes and modifiers are its head,
  a shebang line is no item before a file header, and a marker directly above an ``#if``
  line among declarations is attached to no entity, with the
  ``codelinks.marker_above_conditional`` warning C and C++ give. Each declaration is named
  by Swift's full name, its base name and argument labels (``Widget.greet(name:_:)``,
  ``init(x:)``, ``subscript(_:)``, ``==(_:_:)``), so overloads that differ by label are
  different entities, with the existing kinds: an actor is a ``class``, an extension an
  ``impl`` named after the type it extends (``extension Outer.Inner`` is ``scope Outer``,
  ``impl Inner``), a protocol an ``interface``, a subscript an ``indexer``. Under the start
  sequence ``@``, a comment line holding an attribute's shape
  (``// @available(iOS 15, macOS 12, *)``, ``/// @Available(Swift, introduced: 6.3)``) is a
  new ``swift_attribute`` warning rather than a need. The grammar reads a block comment
  followed by code on its line at statement level (``/* @T, ID_1, impl */ func f() {}``)
  as a syntax error, which can cost it and the markers around it their entity: put the
  comment on a line of its own. A string whose text opens ``/*`` hides the code up to
  the next ``*/``: silently when that ``*/`` is in another string (``"/*"`` … ``"*/"``),
  and as a syntax error losing the code after it too when it is anywhere else. Close the
  ``/*`` in the same string (:need:`FE_SWIFT`).
- 👌 What may not precede a one-line start sequence, or the start sequence of a tag line
  (``docstring_tag``, ``jsdoc_tag``, ``doxygen_tag``, ``swift_attribute``), is now one
  named rule, :ref:`alphanumeric <oneline_alphanumeric>`: a letter or a number of any
  script by Unicode general category. A combining mark or a circled letter is neither.
  New shared test cases pin it; nothing extracted changes.
- 👌 The ``tree-sitter`` requirement is now ``>=0.26.1,<0.28`` (it was ``~=0.25.1``): its
  newer core recovers better from a syntax error, so a marker near one is attached to its
  entity more often, mostly in C++, where a marker the error had cut off from its entity was
  attached to none. Code without a syntax error extracts as before. 0.26.0 is left out: past
  line 256 it can crash the analysis or report a wrong line. Swift's documented block-comment
  limit changes shape: after a statement that ends in an expression (``let x = 1``), a block
  comment followed by code on its line is read into that expression, with the code after it,
  so a declaration there is no entity, where the older core kept it. Put such a comment on a
  line of its own.

Fixes
.....

- 🐛 The libclang engine no longer writes the dependency file or the compilation-database fragment a
  ``compile_commands.json`` entry asks for, or prints its dependency rule. An entry carrying ``-Wp,-MD,<file>`` or
  ``-Wp,-MMD,<file>`` (as a Kbuild-style build gives every compile command), ``-MJ <file>``, ``--write-dependencies``
  or ``--write-user-dependencies`` made the analysis write such a file where its path names, a relative path (and
  the ``<source stem>.d`` the last two write) from the directory ``sphinx-build`` or ``codelinks analyse`` was started
  in: over the build's own file when the path is absolute or that directory is the build's. One carrying ``-M``,
  ``-MM``, ``--dependencies`` or ``--user-dependencies`` printed the dependency rule on standard output. These
  options are now left out of the parse, with ``-MV``, ``--print-missing-file-dependencies`` and any other ``-Wp,``
  whose first non-empty value is ``-MD`` or ``-MMD`` (clang skips a ``-Wp,`` list's empty values, so
  ``-Wp,,-MD,dep.d`` is one) (:ref:`preprocessor_compile_db`); every other ``-Wp,`` is kept. Nothing
  extracted changes for a command a compiler accepts. (the twin of useblocks/ubcode#4861)
- 🐛 A ``src-trace`` directive naming a project no configuration declares (a typo, or a project only a base file
  declared while the project's own ``[codelinks]`` replaces the base's) is one ``codelinks.config`` warning at the
  directive, naming the project and the file read, and the build goes on; it stopped the build with a ``KeyError``.
- 🐛 A source file is decoded as UTF-8 whole, where only its first 2048 bytes were checked:
  a UTF-8 file whose 2048th byte starts a multi-byte character (an ``ü`` near the 2 KiB mark)
  was taken for a binary file and skipped without a word, and a byte that is not UTF-8 after
  the first 2048 bytes stopped the whole analysis, and with it the Sphinx build,
  with a ``UnicodeDecodeError``. A file that is
  not UTF-8 (saved as Latin-1 or UTF-16, for example), or that holds a NUL byte in its first
  2048 bytes, is still skipped, now with a new ``codelinks.not_text`` warning naming it and the
  position and line of the first byte that stops it, and every other file keeps its needs.
  Both engines apply the rule, so the libclang engine now skips a file it read with the
  invalid bytes replaced when they came after the first 2048. The new warning fails a ``-W``
  build until the file is saved as UTF-8 or the warning type suppressed.
- 🐛 The libclang engine no longer spends minutes on one macro-heavy header: reading a file
  its translation unit entered once, or telling whether an included file is a system
  header, no longer asks libclang for a location lookup, which for Zephyr's ``ctf_top.h``
  took about two minutes, on every build that read it. Nothing extracted changes. A file
  entered more than once, and every file of a unit that loaded a precompiled header, is
  looked up as before (the twin of useblocks/ubcode#4982).
- 🐛 A C/C++ header no ``compile_commands.json`` entry includes no longer hides the branches
  its build may compile (:ref:`preprocessor_no_includer`). It is still parsed with the
  ``[analyse.preprocessor]`` ``defines``, ``includes`` and ``target``, but of the ``#if``
  branches that parse skips, only one whose whole chain they decide is left out: a branch on
  a macro ``defines`` states, on a literal, on ``__has_include`` of a header name, or, with
  ``target`` set, on the target's architecture, operating system or byte order (and on
  whether a data-model macro such as ``__LP64__`` is defined). Every other branch is read
  as written: one on a macro the entries pass (``#ifdef CONFIG_X``), on a target with no
  ``target`` set (``#if defined(__arm__)``), on the compiler (``__GNUC__``), on a macro the
  header defines itself, or on another flag (``__thumb__``). A build, or a
  ``codelinks analyse`` run, prints one information line per compilation database naming
  such headers (``codelinks.preprocessor_no_includer``), which does not fail a ``-W``
  build; it names each header once per build. More markers can be extracted from such
  headers than before, those of branches the build does not compile among them, and they
  are checked as any other: the same id in two exclusive branches (``#ifdef BOARD_A`` …
  ``#else`` …) is now a ``codelinks.duplicate_need`` warning, which fails a ``-W`` build
  that passed, and the need is made from the first of its markers in the file, which can be
  the branch the build does not compile. To leave such branches out, state the macros in ``defines`` and the
  build's target in ``target`` (or give the markers distinct ids). ubCode reads the same
  branches (the twin of useblocks/ubcode#4866).

The first build after upgrading reads every document again (the extension's
``env_version`` is now 12, was 10).

A known limitation, of the libclang engine as 2.2.0 shipped it: an incremental build can miss
a change to a header a C/C++ source includes, when the header appears only after the source
was read (`#2584 <https://github.com/useblocks/sphinx-needs/issues/2584>`__), and when it is
edited and the source has its own ``compile_commands.json`` entry or the header lies outside
the project root (`#2593 <https://github.com/useblocks/sphinx-needs/issues/2593>`__); a full
build reads it right.

.. _`release:2.2.0`:

2.2.0
-----

:Released: 19.11.2026

Two more languages, and a C/C++ engine that reads code as the build compiles it. PowerShell and VHDL are read,
each through a new tree-sitter grammar dependency, and a reference marker can name the field its references go to.
The libclang engine now reads each file for the target its compilation database declares, a header through every
entry that includes it, a unity build's included source through its includer, and with clang's builtin headers,
which the package now ships (its licence expression is ``MIT AND Apache-2.0 WITH LLVM-exception``); a file whose
target it cannot read, or whose every parse clang refuses, is read as written instead of skipped. What is extracted
changes with these fixes, five more C++ shapes are named as clang names them, and five new warnings
(``codelinks.not_in_compile_database``, ``codelinks.builtin_header``, ``codelinks.marker_above_conditional``,
``codelinks.preprocessor_target_unknown`` and ``codelinks.preprocessor_parse_refused``) fail a ``-W`` build until
the cause is fixed or the warning type suppressed. Among them, a compiled source the project traces that its
``compile_commands.json`` does not list, and that no entry includes, is still skipped but now warned about
(``codelinks.not_in_compile_database``), where 2.1.0 skipped it silently: a compilation database written with the
absolute paths of another checkout, for one, now fails a ``-W`` build that passed. The first build after upgrading
reads every document again. This release requires Sphinx-Needs 9.3.0 (``>=9.3.0,<10``).

New and Improved
................

- ✨ A reference marker can name its own field (:ref:`need_id_refs_config`): an entry of
  ``[analyse.need_id_refs] markers`` is a string, as before, or a table
  ``{ marker = "\\satisfies", field = "impl_url" }`` (a dict in ``conf.py``), whose
  references go to ``field`` instead of the project's ``ref_url_field``, so one tree fills
  ``impl_url`` and ``test_url`` on the requirements it references. With ``field = ""``
  the marker's references are not attached: ``codelinks analyse`` still lists them, and in
  a build they make no record. Every field a marker can write is registered, and
  ``ref_url_field`` only when a plain-string marker exists. A field is checked where it
  can be written -- URLs on, and ``ref_url_field`` while a plain-string marker exists, or
  a table's non-empty ``field`` -- and may now name no need link type there, nor a link
  type's back links: a ``ref_url_field`` naming ``links``, ``parent_needs``, a
  ``needs_links`` / ``needs_extra_links`` entry, or the ``<link type>_back`` of any of
  them, accepted before (a back-link name made Sphinx-Needs ignore a declared link type,
  every link of it with it), is now a configuration error when it is written. (A ``ref_url_field`` equal to a URL field in a project with no marker at all,
  refused before, now loads: nothing writes it.) A malformed table (a missing or unknown
  key) is refused, and so is a marker listed twice, in any form.
  The documentation gains :ref:`codelinks_doxygen`.
- 👌 A C++ marker's entity is named as clang names it in five more shapes, so that its name
  can be joined with what a compiler reports, and two spellings of one function meet
  (:ref:`cpp_names`): an inline namespace adds nothing to the names of what it holds
  (``lib::f``, not ``lib::v1::f``), nor to a reopening of it without ``inline``, nor to a
  function, a class or a conversion operator written out of line through one the file
  declares; a ``friend`` function is named in its namespace (``ns::operator==``, not
  ``ns::A::operator==``); a partial specialisation keeps its arguments
  (``P<T,4>::fill``, not ``P::fill``), in its class and out of line, where a qualifier is
  spelled as the one specialisation with a body the file defines for it; and a namespace
  macro the file defines itself is read (``json.hpp``'s ``NLOHMANN_JSON_NAMESPACE_BEGIN``),
  where the error recovery around the macro could lose every namespace and class of the
  file. Where leaving an inline namespace or a friend's classes out would give two
  definitions of a file one name and parameters, each keeps its full chain, and so does
  everything but a friend that a class or namespace kept that way holds. The names of these
  shapes change, in ``marked_content.json`` and on the needs' source: a ``c.source.symbol``
  filter, or a name stored elsewhere, that selects one of them needs updating once.
- ✨ PowerShell: ``comment_type = "powershell"`` discovers ``.ps1``, ``.psm1`` and
  ``.psd1`` files and reads markers from their ``#`` and ``<# #>`` comments, parsed with the
  ``tree-sitter-powershell`` grammar, a new dependency. A marker is attached to the
  function, filter, workflow, class, method, constructor, property or enum it annotates, and
  to Pester's blocks, named by their path (``px.starts``): an ``It`` is an entity of the new
  kind ``test``, a ``Describe`` or a ``Context`` a ``namespace``. Comment-based help first
  in a function's body documents the function (:ref:`attachment`). A ``#`` inside a
  string, and a hashtable or array literal (``@{ }``, ``@( )``) opening a comment line, are
  no markers, so in a PowerShell file a one-line need's title cannot start with ``(`` or
  ``{``: ``# @(Draft) Login, ID_1, impl`` is dropped without a warning. The grammar cannot read an attribute before a class or an enum
  (``[DscResource()]``), so a marker above one is attached to no entity, and a UTF-16 file
  is skipped as a binary one (:need:`FE_POWERSHELL`).
- ✨ VHDL: ``comment_type = "vhdl"`` discovers ``.vhd`` and ``.vhdl`` files and reads
  markers from their ``--`` and VHDL-2008 ``/* */`` comments, parsed with the
  ``tree-sitter-vhdl`` grammar, a new dependency (``>=1.4.0``). A marker is attached to the
  design element next to it -- the entity, architecture, package, subprogram, type,
  component, process, block, generate, instance or concurrent statement it stands above or
  trails, and the port, generic, signal, constant, variable, file or alias too: unlike in
  other languages, VHDL's data elements are entities, since a hardware design traces its
  ports and signals -- and otherwise to the one enclosing it, by the rules every language
  follows (:ref:`attachment`): a marker in the licence banner before the first design
  unit, a blank line after it, is the file's, and so is one in a run of ``--!`` lines there
  that holds ``@file``. Each element is named as VHDL's expanded names are written, an architecture
  under its entity (``counter.rtl.p_main``), with the existing kinds where one fits: an
  entity is a ``module``, an architecture an ``impl``, a package a ``namespace``, a
  component an ``interface``, a function or procedure a ``function``, a type an ``enum``,
  ``record``, ``class`` or ``type``; a process, a statement or a data element has no kind
  (``entity_kind`` ``null``), its name's last part a ``scope``. Multi-line needs are read
  from runs of ``--``, ``---`` and ``--!`` comments. A Doxygen command line in a ``--!``
  comment (``--! @brief Counter with enable, reset and load``) is a ``doxygen_tag``
  warning rather than a need with the id ``reset and load``; the command list is Doxygen
  1.19.0's, ``@satisfies`` and ``@verifies`` included, and a ``--!!`` comment is a plain
  comment (:need:`FE_VHDL`).

- ✨ ``[analyse.preprocessor] resource_dir`` names the clang resource directory the
  libclang engine passes to every parse (:ref:`preprocessor_builtin_headers`), such as the
  output of ``clang -print-resource-dir``: for code that includes compiler intrinsics
  (``immintrin.h``, ``arm_neon.h``), which **Sphinx-CodeLinks** does not ship. A relative
  path resolves against the configuration file. It is passed even when a
  ``compile_commands.json`` entry chooses its own builtin headers.
- ✨ The libclang engine reads a C/C++ header the ``compile_commands.json`` does not list
  through **every entry that includes it** (:ref:`preprocessor_headers`), where it was
  parsed standalone, with the ``[analyse.preprocessor]`` ``defines`` alone, for the
  machine the analysis runs on. Each such entry reads the header with its own flags, its
  own target and what its source defines before the ``#include``, in the header's first
  inclusion into it, and a branch of the header is left out only when every one of them
  leaves it out: a header both an Arm and an x86 entry include keeps the branches of both,
  and a branch an ``-imacros`` or a ``#define`` before the ``#include`` selects is read.
  An entry whose target is unknown, or whose every parse is refused, counts every file its
  forced includes and its ``#include`` and ``#include_next`` lines name as included, and
  keeps all of their branches. A header no entry includes keeps its standalone parse.
  What each entry contributes is kept in the Sphinx environment, and an edit to the source
  of an including entry, or to a project file it includes, reads the header again in an
  incremental build.

Fixes
.....

- 🐛 The libclang engine reads each C/C++ file for the target its
  ``compile_commands.json`` entry declares (:ref:`preprocessor_target`), where it read
  every file for the machine the analysis runs on: a cross build's
  ``#if defined(__ARM_ARCH_7M__)`` branches were left out, their markers lost, and its
  x86 branches read instead. The target is the entry's own ``--target`` or ``-target``;
  else the triple its compiler's name carries, read as clang's driver reads it
  (``arm-none-eabi-gcc``, ``aarch64-linux-gnu-g++``, with a version or ``.exe``, behind a
  launcher such as ``ccache``), when its first part is an architecture the loaded
  libclang has; else the new ``target`` setting of :ref:`analyse.preprocessor
  <preprocessor_config>` (``target = "thumbv7em-none-eabihf"``), which a header no entry
  includes and a file no entry applies to are read for too; else, as before, the machine
  the analysis runs on. A parse clang refuses for a target with the entry's ``-mcpu=``,
  ``-march=``, ``-mtune=`` or ``-mabi=`` is made again without them, and the file is
  warned about once (``codelinks.preprocessor_target_unknown``, naming the flags left
  out), which fails a ``-W`` build.
- 🐛 A C/C++ file whose target the loaded libclang cannot read is read **as written**,
  every ``#if`` branch kept, so nothing is hidden (:ref:`preprocessor_target`): an
  entry's own ``--target`` naming an architecture libclang does not model
  (``xtensa-esp32-elf``), whose every parse failed and whose file was skipped; a
  compiler's name doing so (``xtensa-esp32-elf-gcc``, ``tricore-elf-gcc``); a ``target``
  setting doing so; and a declared target clang refuses even without the entry's CPU
  flags (``-mcmse`` with ``arm-none-eabi``). It is less precise: a definition written once
  in each of two exclusive branches carries the markers of both. Each such file is warned
  about once, at its first line (``codelinks.preprocessor_target_unknown``), naming the
  target and where it came from; the warning fails a ``-W`` build until the target is
  fixed, ``target`` is set where the file takes the setting, or
  ``codelinks.preprocessor_target_unknown`` is added to ``suppress_warnings``.
- 🐛 A C/C++ file whose target is known but whose every libclang parse is refused is read
  as written, every ``#if`` branch kept, where it was skipped with a "could not load it as
  a translation unit" warning and its markers lost (:ref:`preprocessor_target`): a flag
  clang does not take for the target (``-mfpmath=vfp``), or arguments it does not take (a
  second input file, as in ``gcc main.c util.c -o app``, a ``-std`` it does not know, a
  ``-fprofile-use=`` profile that has moved). It is warned about once, at its first line
  (``codelinks.preprocessor_parse_refused``), naming what clang refused; the warning fails
  a ``-W`` build until the compilation database is corrected or
  ``codelinks.preprocessor_parse_refused`` is added to ``suppress_warnings``. A source
  with no entry of its own that such an entry ``#include``\ s is read as written through
  it, with the same warning naming that includer.
- 🐛 A ``compile_commands.json`` entry whose arguments end their options with ``--``
  (``-c -- src/a.cpp``, as CMake writes it for clang-cl) is read correctly; before,
  the libclang engine's own arguments landed after the ``--`` as inputs, no ``#if`` arm
  was known to be inactive, and the markers of every arm were extracted. A ``--`` that is
  the value of ``-Xlinker``, ``-I`` or another option listed under
  :ref:`preprocessor_compile_db` ends nothing: such an entry, which libclang could not load, is read with the options
  after it.
- 🐛 The libclang engine passes clang's builtin headers to every parse
  (:ref:`preprocessor_builtin_headers`). The ``libclang`` wheel carries none, so
  ``stddef.h``, ``stdarg.h``, ``stdbool.h``, ``float.h``, ``stdatomic.h``, the compiler's
  half of ``limits.h`` and, on a bare-metal target, ``stdint.h`` were never found, without
  a word, and an ``#if`` on what they define (``UINT32_MAX``, ``INT_MAX``,
  ``__has_include(<stdatomic.h>)``, ``bool``) took the branch the compiler does not take,
  so a marker in it was dropped and one in the other kept. **Sphinx-CodeLinks** now ships
  clang 18.1.1's 30 portable builtin headers (105 KB, Apache-2.0 WITH LLVM-exception: the
  package's licence expression is now ``MIT AND Apache-2.0 WITH LLVM-exception``) and
  passes them as ``-resource-dir``, unless the new ``resource_dir`` setting names another
  directory or a ``compile_commands.json`` entry chooses its own (``-resource-dir``,
  ``-nostdinc``, ``-nobuiltininc``). A builtin header a parse still cannot find, such as
  an intrinsics header, is warned about once per file and build
  (``codelinks.builtin_header``, which fails a ``-W`` build). Markers in such arms move.
- 🐛 The libclang engine reads a C/C++ source that a unity (jumbo) build compiles by
  ``#include``\ -ing it, which has no ``compile_commands.json`` entry of its own, through
  the entry that includes it (:ref:`preprocessor_compile_db`). Such a source was
  skipped without a word, so none of its markers were extracted; its markers now follow
  the including entry's flags, and an ``#if`` branch is inactive when the source's first
  inclusion skips it. The includer is the first entry, by path, whose own source directly
  includes the file and whose parse confirms it, so an ``#include`` in an ``#if 0``
  branch or a comment is none. A compiled source that no entry includes is still
  skipped, now with a ``codelinks.not_in_compile_database`` warning naming it and the
  database, which fails a ``-W`` build: list it in ``exclude``, or add
  ``codelinks.not_in_compile_database`` to ``suppress_warnings``. A header is read
  through the entries that include it (:ref:`preprocessor_headers`). An edit to the including entry's source, or to a header it includes,
  reads the source again in an incremental build.
- 🐛 A ``compile_commands.json`` entry is parsed in its ``directory``, so a relative
  ``-I``, ``-iquote``, ``-isystem``, ``-include`` or ``-imacros`` resolves as the build
  resolved it. It resolved against the directory the analysis ran in, which, for a
  database in a build directory, found no header, and the branches guarded by its macros
  were dropped as inactive. A relative ``directory`` is taken against the database's own
  directory.
- 🐛 A reference marker's ids end at the next marker on the line, and a marker that ends in
  a letter, a digit or ``_`` (any Unicode letter or number) matches a whole word only
  (:ref:`need_id_refs_matching`). ``\satisfies REQ_1 \verifies REQ_2`` gave
  ``\satisfies`` the ids ``REQ_1``, ``\verifies`` and ``REQ_2``, and now gives it
  ``REQ_1`` alone, as the same marker twice on a line gives each its own ids; with the
  marker ``\verifies``, ``\verifiesall REQ_2`` gave the ids ``all`` and ``REQ_2``, and is
  now no reference. A line extracts as before when exactly one configured marker occurs
  in its text, once, and that marker does not end in a letter, digit or ``_`` that a
  letter, digit or ``_`` directly follows. Other lines may extract differently, in
  ``marked_content.json`` and in the build: two markers on a line; the same marker twice;
  a marker that is the start of a longer word; overlapping markers (``@need-ids`` and
  ``@need-ids:``), where the longest now wins; and an empty marker string, which matched
  every line and now matches nothing. Which lines are reference lines, never one-line
  needs, follows the same rule.
- 🐛 A C or C++ marker directly above the line of a preprocessor conditional belongs to
  no entity anywhere outside a function's body (at file level, in a namespace, class,
  struct, union or enum body, or in an ``extern "C"`` block), as clang reads it
  (:ref:`attachment`). It belonged to the namespace, class, struct, union or enum around
  it, so one marker above an ``#if`` in a namespace or class traced every function of
  it, whichever arm was compiled; at file level it already belonged to none. The line is
  any of ``#if``, ``#ifdef``, ``#ifndef``, ``#elif``, ``#elifdef``, ``#elifndef``,
  ``#else`` and ``#endif``, with only comments and no blank line between it and the
  marker. Such a marker's record loses its ``tagged_scope`` and ``scope`` in
  ``marked_content.json``, and the need ``src-trace`` creates from it records no entity.
  Each such marker now warns at its line (``codelinks.marker_above_conditional``), so a
  ``-W`` build fails on it until the marker moves or
  ``suppress_warnings = ["codelinks.marker_above_conditional"]`` is set.
  To trace one arm's definition, move the marker into the arm, directly above the
  definition; to keep the namespace or class, leave a blank line between the marker and
  the directive. A marker in a function's body, a trailing marker and a marker above any
  other directive (``#define``, ``#include``, ``#pragma``) keep their entity.
- 🐛 A one-line marker whose ``full_title`` is not a string (a ``list[str]`` marker field)
  no longer aborts the build
  (`#2479 <https://github.com/useblocks/sphinx-needs/issues/2479>`__,
  `#2491 <https://github.com/useblocks/sphinx-needs/pull/2491>`__): it is no full
  title, so the need is created with the id of its title, the one the duplicate check and
  the ``[docs]`` link name; a field the project declares as an array holds the list, and a ``full_title`` the
  project does not declare is dropped, without a warning.
- 🐛 A one-line marker that sets a link type named ``full_title`` no longer aborts the build
  (`#2466 <https://github.com/useblocks/sphinx-needs/issues/2466>`__,
  `#2477 <https://github.com/useblocks/sphinx-needs/pull/2477>`__): the link is the need's
  link, never the full title a need without an id has its id hashed from, so the id is the
  one the duplicate check and the ``[docs]`` link name.
- 🐛 A multi-line need with no body keeps a ``:description:`` the project declares as a
  field or link type, where it was taken as the need's content
  (`#2465 <https://github.com/useblocks/sphinx-needs/issues/2465>`__); without an id and
  with an empty title, its id is then the one the duplicate check and the ``[docs]`` link
  name. The fix is Sphinx-Needs' (its needs.json reader, ub-needs-exchange).
- 🐛 The libclang engine no longer drops the markers of a file its own includes enter
  again: a guarded header whose includes include it back, parsed standalone, as a header
  no entry includes is, or a guarded file that includes itself.
  The second pass through the preprocessor skips the guarded body, and the engine dropped
  every comment of the file inside what either pass skipped, so it extracted none; only
  the file's own pass decides now.

The first build after upgrading reads every document again (the extension's
``env_version`` is now 10), so no record extracted by 2.1.0's rules is kept.

.. _`release:2.1.0`:

2.1.0
-----

:Released: 04.11.2026

A marker now knows the code it documents. The analysis names the entity each marker is attached to -- its
language, kind and qualified name (``ns::Widget::draw``, ``Shape.area``) -- and a marker attaches only to an
adjacent entity, where it could bind a later one: against compiler ground truth 2.0.1 bound 24 of 98 markers of a
measured corpus to the wrong entity, and this release none. Existing markers can re-bind, which changes
``tagged_scope`` in ``marked_content.json`` but nothing in the needs ``src-trace`` creates. Every such need records
where it comes from, its file, lines, entity and language, so Sphinx-Needs' ``c.source`` filters select the needs
traced from a file or a symbol; its ``lineno`` is the line its directive is written on. Needs are created through
Sphinx-Needs' ``create_need``, so a marker field named like ``state`` is an ordinary field where it ended the build.
This release requires Sphinx-Needs 9.2.0 (``>=9.2.0,<10``).

New and Improved
................

- 🔧 A one-line need is created through Sphinx-Needs' ``create_need``, its fields and
  links as two mappings, so a marker field named like a parameter of Sphinx-Needs'
  creation call (``state``, ``app``, ...) is an ordinary field where it ended the build
  (`#2392 <https://github.com/useblocks/sphinx-needs/issues/2392>`__). Requires
  Sphinx-Needs 9.2.0, which adds ``create_need``.
- 👌 A marker field named ``content``, ``doctype``, ``jinja_content``, ``full_title`` or
  ``allow_type_coercion`` is still the need's argument of that name, as Sphinx-Needs'
  ``add_need`` took it: ``content`` the need's content, ``jinja_content`` its Jinja switch,
  and so on. A ``full_title`` the project declares as a field is that field too, and still
  the full title a need without an id has its id hashed from, so the id is the one it had
  and the one the duplicate check and the ``[docs]`` link name.
- 👌 A marker field named like another Sphinx-Needs core field that the project cannot
  declare as a field (``external_url``, ``external_css``, ``is_external``, ``sections``,
  ...) refuses its need, with the ``codelinks.oneline`` warning naming it. ``add_need``
  took such a field as its own keyword: ``external_css`` set the need's css class,
  ``is_external`` made the need external, and the others were ignored.
- 🔧 The needs of a ``src-trace`` directive take their location as Sphinx-Needs' one
  ``NeedItemSource``, where they used its deprecated ``NeedItemSourceUnknown`` (what they
  now record is below: their code hop, and their ``lineno``). Requires Sphinx-Needs
  9.2.0, which adds ``NeedItemSource``.
- 🔧 The id the duplicate check and the ``[docs]`` link name for a need without an id is
  derived through Sphinx-Needs' public ``generate_need_id``, where it imported the private
  ``_make_hashed_id``; every id is the one it was
  (`#2407 <https://github.com/useblocks/sphinx-needs/issues/2407>`__).
- 🔧 The guard that let a Sphinx-Needs without ``ingest_need_record`` (before 9.0.0) import
  this package, and the warning a directive with multi-line needs gave there, are gone:
  the floor has been Sphinx-Needs 9.0.0 or later since 2.0.0
  (`#2408 <https://github.com/useblocks/sphinx-needs/issues/2408>`__).
- ✨ The analysis names the code entity each marker is attached to.

  Every record of ``codelinks analyse`` -- a one-line need, a reference, a multi-line
  need -- says which entity its marker belongs to: a one-line need and a reference gain
  a ``scope`` object, right after ``tagged_scope``, and a multi-line need's
  ``source.scope`` gains the same keys.
  Besides the syntax node and its lines, ``language``, the language's name (``c``,
  ``cpp``, ``csharp``, ``python``, ``typescript``, ``javascript``, ...),
  ``entity_kind`` (``function``, ``method``, ``class``, ``namespace``,
  ...), ``qualified_name``, the entity's name within its file (``ns::Widget::draw``,
  ``Shape.area``, ``<Widget as Shape>::area``), ``semantic``, that name in its parts
  (``namespace ns``, ``class Widget``, ``method draw``), and ``mechanism``, how the
  marker was attached (``doc_comment``, ``leading``, ``trailing`` or ``enclosing``).
  ``tagged_scope`` keeps its meaning (the fix below changes which entity it holds), and
  ``codelinks write rst`` accepts (and ignores) the new key.
  The needs ``src-trace`` creates carry no field for the entity yet.
  See :ref:`attachment`.
- ✨ Each need records where it comes from: its source file, lines, entity and language.

  Every need ``src-trace`` creates, one-line and multi-line, records the marker it was
  made from, before the page the directive is written on, for Sphinx-Needs' source
  model (a ``code`` hop). The record holds:

  - the file, relative to the Sphinx source directory, with ``..`` for a file outside it;
  - the marker's lines: a one-line need's own line, and a multi-line need's ``@need`` to
    ``@endneed`` lines;
  - the entity the marker is attached to, in the analysis' parts (``class Shape``,
    ``method area``), with a Rust trait impl's trait, and the entity's qualified name
    as the analysis renders it (``Shape.area``, ``ns::Widget::draw``,
    ``<Widget as Shape>::area``), a rendering that ``name_chain`` leaves out of an
    entity's identity;
  - the file's language (``python``, ``cpp``, ``c``, ``rust``, ...).

  The record is provisional, as Sphinx-Needs' hops are: it reaches no ``needs.json`` and
  adds no field. The first build after upgrading reads every page once (the extension's
  ``env_version`` is now 3).

Fixes
.....

- 🐛 A multi-line need without an id whose ``:full_title:`` the project declares as a
  field is checked for duplicates, and linked from its source page, by the id it is
  actually given (`#2410 <https://github.com/useblocks/sphinx-needs/issues/2410>`__).
  Its id is hashed from its title, the full title being only the field, but the
  duplicate check and the link used the id hashed from the full title: a need of that id
  elsewhere skipped the block as a duplicate, a need of its real id made Sphinx-Needs
  refuse the block instead of codelinks reporting a duplicate (a skip the next
  incremental build did not remember), and the ``[docs]`` link named an id no need has.
  No need's id moves, and one-line needs are unchanged: a declared ``full_title`` there
  is still the full title their id is hashed from.
- 🐛 A ``src-trace`` need's ``lineno`` is the line the directive is written on, as a
  Sphinx-Needs ``need`` directive's is. After ``rst_prolog`` it counted the prolog's lines
  too, and in an included file it was the line in the expanded input, a line neither file
  has the directive on; it is now the line in the file the directive is written in (the
  included file's, for an included one), and so is the ``lineno`` in ``needs.json``. No id
  moves: no id depends on a line.
- 🐛 A marker attaches only to an adjacent code entity.

  A marker used to bind the next function, class or struct at its level however much
  code stood in between: a template, a decorated definition, a prototype, an in-class
  method declaration, a constructor, a macro call or a statement was walked past, so the
  marker landed on a later entity.
  Against compiler ground truth, 2.0.1 attached 24 of the 98 markers of a measured corpus
  in six languages to the wrong entity; now none.
  A leading marker now belongs to the entity right after it when only comments, blank
  lines, attributes and decorators stand between; a trailing marker to the entity on its
  line (an attribute, a decorator or a template header before it is not code); a Rust
  ``//!`` comment to what it is inside; the comments before a file's first item, a blank
  line after the last, to the file, unless it is a documentation comment, which documents
  the next item (one with ``@file`` or ``@fileoverview`` keeps the file); anything else
  to the entity it is inside, or the file.
  More declarations are entities:
  C and C++ prototypes, in-class method and conversion operator declarations, unions and
  enums with a body, and namespaces;
  Rust required trait methods, unions, type aliases and ``macro_rules!`` definitions;
  C# constructors, destructors, structs, records, interfaces, enums, operators,
  conversion operators, indexers, events, delegates, local functions and namespaces;
  Go interface methods.
  See :ref:`attachment`.

  **Existing markers re-bind**, which changes ``tagged_scope`` (and the new ``scope``) in
  ``marked_content.json``; nothing changes in the needs ``src-trace`` creates.
  In TypeScript and JavaScript, a marker above a plain ``const``, ``let`` or ``var``, a
  class field without a function, an assignment of a value or an ``export default`` of a
  value used to skip it and bind the next function; it now binds the enclosing class, or
  nothing, as in every other language.
  A marker after code on its line (``int x = 1; // @...``) at file level now binds
  nothing, where it bound the next function.
  In C and C++, a class or struct forward declaration (``struct Foo;``) is no longer an
  entity: a marker right above one binds the entity it is inside, or nothing at file
  level, where it bound the declaration.

.. _`release:2.0.1`:

2.0.1
-----

:Released: 22.10.2026

A compatibility release beside sphinx-needs 9.1.0, which this version requires: its schema checks follow the
fields schema's two tiers and a need that refuses a write to a derived field, its copy of ``measure_time`` takes
the same fix as sphinx-needs', and the package ships ``py.typed``. Nothing changes in how source links are traced
or rendered.

New and Improved
................

- 🏷️ With time measurement on, a measured callable with no ``__name__`` or no readable
  source no longer raises; the same fix as Sphinx-Needs' copy of ``measure_time``.
  Nothing in sphinx-codelinks measures such a callable today, so nothing changes in use;
  two ``# ty: ignore`` comments go
  (`#1835 <https://github.com/useblocks/sphinx-needs/issues/1835>`__)
- 🏷️ A configuration's ``check_schema`` skips a field that has no schema, as
  ``SourceAnalyseConfig``'s already did, where it would have ended in a ``TypeError`` from
  ``jsonschema.validate``. Every field has a schema today, so nothing changes in use; five
  ``# ty: ignore`` comments go (`#1835 <https://github.com/useblocks/sphinx-needs/issues/1835>`__)
- 🏷️ sphinx-codelinks ships a ``py.typed`` marker (:pep:`561`) and the ``Typing :: Typed``
  classifier, so a type checker reads its annotations instead of treating the package as
  untyped (`#2241 <https://github.com/useblocks/sphinx-needs/pull/2241>`__).
- ⬆️ The ``docs`` extra now requires furo 2025.12.19 or newer (previously 2024.5.6), the
  first release of that theme that supports Sphinx 9: every earlier one caps Sphinx below
  9.0. It is the floor Sphinx-Needs' ``theme-furo`` extra already declares.

.. _`release:2.0.0`:

2.0.0
-----

:Released: 14.10.2026

The first release from the Sphinx-Needs repository, and a major one: it requires
Sphinx-Needs 9.0 or newer, and the never-rendered ``@rst`` blocks and ``get_rst`` are
removed in favour of **multi-line needs** (``@need`` … ``@endneed``), which ``src-trace`` now
renders in the markup each declares
(`#2152 <https://github.com/useblocks/sphinx-needs/pull/2152>`__,
`#2168 <https://github.com/useblocks/sphinx-needs/pull/2168>`__). ``@need-ids:`` references
are attached to the needs they name during the build
(`#2049 <https://github.com/useblocks/sphinx-needs/pull/2049>`__), TypeScript and JavaScript
join the supported languages (`#2166 <https://github.com/useblocks/sphinx-needs/pull/2166>`__),
and incremental and parallel builds, symbolic links and overlapping directives no longer
abort or go stale.

New and Improved
................

- 🔧 Sphinx-CodeLinks now lives in the Sphinx-Needs repository, as
  `packages/sphinx-codelinks <https://github.com/useblocks/sphinx-needs/tree/master/packages/sphinx-codelinks>`__.

  The whole of ``useblocks/sphinx-codelinks``' history came with it, rewritten so that
  every historical commit already places its files under that directory: ``git log`` and
  ``git blame`` read the full history there with no ``--follow``, and
  ``packages/sphinx-codelinks/design/import-commit-map.txt`` maps every hash the old
  repository had to its hash in the new one.

  Some of the move is mechanical and already true; the rest is a checklist being worked
  through, and this bullet says which is which.

  - **The repository** (done): https://github.com/useblocks/sphinx-needs. Pull requests
    and branches are opened there, under ``packages/sphinx-codelinks/``.
  - **The issue tracker** (in progress): https://github.com/useblocks/sphinx-needs/issues.
    The open issues are being transferred, keeping their labels; the issue form has a
    *Package* dropdown with ``sphinx-codelinks`` among its options, and issues and pull
    requests concerning this package get a ``pkg: sphinx-codelinks`` label. Old issue URLs
    redirect.
  - **The documentation** (done): https://codelinks.useblocks.com stays the address, and
    is now served by Read the Docs, under ``/en/latest/``. A link into the old GitHub Pages
    layout (``…/components/analyse.html``) needs that prefix
    (``…/en/latest/components/analyse.html``); ``/en/stable/`` does not show this
    package's documentation yet.
  - **The old repository** will be archived rather than deleted, so every permalink and
    every ``git+https://…/sphinx-codelinks.git@<sha>`` pin keeps resolving. Repositories
    pinning ``@main`` will stop receiving updates and should re-point at PyPI or at
    ``git+https://github.com/useblocks/sphinx-needs.git@…#subdirectory=packages/sphinx-codelinks``.
  - **Release tags** are prefixed: ``sphinx-codelinks-v1.4.0`` rather than ``1.4.0``. The
    bare namespace in that repository is Sphinx-Needs' own, and three of this project's
    seven released version numbers name existing Sphinx-Needs releases.
  - **An open pull request** can be moved across without losing its commits or their
    authorship: clone the old repository, fetch your branch, run the same
    ``git filter-repo --to-subdirectory-filter packages/sphinx-codelinks`` the import ran,
    and cherry-pick the range onto ``master`` in the monorepo. The import pull request's
    description carries the exact recipe.

- ✨ ``@need-ids:`` references are attached during the build to the needs they name, under each
  project's ``ref_url_field`` (default ``code_url``, ubCode's key), as a list of links; a
  reference to an unknown need warns ``codelinks.need_id_ref``; ``codelinks write rst`` is
  deprecated (`#2041 <https://github.com/useblocks/sphinx-needs/issues/2041>`__).

  The ``src-trace`` directive analysed every ``@need-ids:`` marker in its files and threw
  the result away: reaching the needs took ``codelinks analyse``, ``codelinks write rst``
  and an ``include`` of the generated ``needextend`` file. The references are now kept with
  the document hosting the directive and attached once every need is known, wherever it is
  defined. Each referenced need gets one entry per reference, in source order -- once,
  even when two directives or two projects scan the same file (files under different
  roots are different files, each kept): the project's
  ``remote_url_pattern`` filled in for the marker's line, or the local link when remote
  URLs are off. With local URLs only, a file referenced by ``@need-ids:`` is copied into
  the output and gets a source page, as a file with a one-line need is. ``needs.json``
  declares the field as a list; a need nothing references carries ``null``, which a
  strict ``unevaluatedProperties: false`` schema never sees. The references replace a
  value the need's own directive or a default gave the field; a user's ``needextend`` of
  the field wins. The unknown-id warning points at the source line (``src/refs.cpp:5``),
  and each project reports ``N references attached, M unknown``. The attach is on when
  local or remote URLs are, as in ubCode; ``ref_url_field = ""`` switches it off for a
  project. A changed source file updates ``needs.json`` and the referenced needs' cards on
  the next build.
  A comment that starts with a configured ``@need-ids:`` marker is a reference and never a
  one-line need, as in ubCode: on the default one-line style, whose start sequence ``@``
  matched it too, ``// @need-ids: A, B`` used to become a need with the id ``B`` (or stop
  the build with ``duplicate_id``).

  ``ref_url_field`` in ``[codelinks.projects.*]`` is accepted, where a shared
  ``ubproject.toml`` that set it for ubCode stopped the build with
  ``Additional properties are not allowed ('ref_url_field' was unexpected)``.

  ``codelinks write rst`` still works and prints a deprecation notice on stderr; it will
  be removed in 3.0.0. Its ``-r`` default stays ``remote_url`` -- not the extension's
  ``remote-url`` -- since changing what an existing invocation writes is not worth it for
  a command that is going away. A project that keeps including the generated file gets
  both the attached field and the ``needextend``'d one: remove the include, and any
  ``needs_fields`` declaration of the field made for that route.

- ✨ Multi-line needs: a need written across the lines of a comment, from an
  ``@need[<markup>] <type>: <title>`` line with ``:key: value`` options to an ``@endneed``
  line, its body in reStructuredText or Markdown
  (`#2152 <https://github.com/useblocks/sphinx-needs/pull/2152>`__,
  `#1885 <https://github.com/useblocks/sphinx-needs/issues/1885>`__,
  `#1898 <https://github.com/useblocks/sphinx-needs/issues/1898>`__).

  ``get_multiline_needs = true`` switches them on for a project, and
  ``[analyse.multiline_needs]`` sets the two words, the default markup and the markups
  table. A block lives in one comment, docstring or run of consecutive line comments, in
  every supported language (C/C++, C#, Rust, Go, TypeScript and JavaScript, JSONC, Python,
  YAML, Bash; ``<!--`` comments hold none); comment prefixes are stripped by the comment's
  kind, the doxygen ``*`` leader only when every line carries one, so ``*emphasis*`` in a
  body is kept. A block's lines are never read as one-line needs or ``@need-ids:``
  references. ``codelinks analyse`` writes each need to ``marked_content.json`` as a
  ``"type": "multiline-need"`` record -- the need with its option values as written, its
  ``doctype``, and a source with a root-relative path and the open, close and body lines
  -- and prints a malformed block as an analyse warning at its source line. The
  ``src-trace`` directive renders them (the next bullet). A need type and an option key
  are ASCII letters, digits, ``_`` and ``-``: ``@need réq:`` is refused and
  ``:prïority: 3`` starts the body, as in ubCode. A ``markups`` value must be a non-empty
  suffix.

  **Removed:** the ``@rst`` … ``@endrst`` blocks, ``get_rst`` and
  ``[analyse.marked_rst]``. Nothing ever rendered those blocks (#1885), so no project loses
  output; a configuration still naming either key is refused with a message naming its
  replacement -- except ``get_rst = false`` with nothing else removed, which asks for
  nothing: it is ignored, with one warning per project, naming it, saying it can be removed
  (configuration scaffolds wrote it into ``ubproject.toml`` files ubCode reads too).
  The ``"type": "rst"`` entries of ``marked_content.json`` are gone, ``codelinks write rst``
  ignores the new records, and the CLI prints every analyse warning as
  ``Analyse warning in <file>:<line> - <kind>: <message>`` (it said ``Oneline parser
  warning``). ``SourceAnalyse.oneline_warnings`` is now ``SourceAnalyse.warnings``, which
  holds the multi-line kinds too; the old name stays as a read-only alias for one release.
  The row fix for marked-rst blocks below (#1982) landed days before this change replaced
  them; multi-line needs keep its rule, a block reported at the row of its open line.

- ✨ The ``src-trace`` directive renders multi-line needs, each body parsed in the markup
  it declares (`#1885 <https://github.com/useblocks/sphinx-needs/issues/1885>`__).

  ``get_rst`` blocks were extracted and never rendered; their replacement was, until now,
  extracted and dropped the same way. Every multi-line need of a directive's files is now a
  need, created with the one-line needs in one order -- a block by its open line -- and by
  their rules: one need per id (the earlier line keeps it, whatever the kinds), the
  ``docname`` and ``lineno`` of the directive, local and remote URLs and the source page's
  ``[docs]`` link at the open line. The body is parsed in its declared markup whatever the
  page's, so a Markdown body renders its roles and lists in a reStructuredText page and the
  reverse; a docutils or Sphinx warning about it names the source file and line (except in a
  body rendered through a template or with ``jinja_content``, anchored at the need, and for
  myst-parser's own warnings, which name the page). A block's options are a need directive's,
  converted as ``.. req::`` converts them; any other key is ignored with a warning at its line.
  A block rendered through a template, or in a project whose ``template`` field has a default
  or a predicate, is parsed as the page's markup, and a markup no parser claims falls back to
  the page's with one warning per directive, as ``needimport`` does. Every warning about a
  block's own content or options, the analyser's included, is ``codelinks.multiline_need``; a
  skipped duplicate shares ``codelinks.duplicate_need`` with one-line needs. What a body should
  not contain is listed on the analyse page. Rendering uses Sphinx-Needs' ``ingest_need_record``, new in 9.0.0, the release this one
  requires.

- ✨ TypeScript and JavaScript comment type: ``comment_type = "ts"`` analyses the whole
  family, and source discovery picks up ``.ts``, ``.tsx``, ``.mts``, ``.cts``, ``.js``,
  ``.jsx``, ``.mjs`` and ``.cjs`` files for it
  (`#2166 <https://github.com/useblocks/sphinx-needs/pull/2166>`__,
  `#1890 <https://github.com/useblocks/sphinx-needs/issues/1890>`__).

  The grammar is chosen per file: ``.ts``, ``.mts`` and ``.cts`` are parsed as TypeScript,
  where a ``<T>value`` type assertion is legal, and every other suffix as TSX, which also
  reads JSX; a JSX comment, ``{/* … */}``, is a block comment like any other. Legacy
  ``<!--`` comments, valid in classic scripts only, are read as one-line comments: they
  hold one-line markers, never a multi-line need. For this comment type ``exclude``
  defaults to ``["**/node_modules/**", "**/dist/**", "**/build/**", "**/out/**",
  "**/coverage/**"]``, so checked-in build output (any directory of those five names,
  wherever it sits) is not scanned beside the sources it was built from (which would
  define every need twice); an explicit ``exclude``, ``[]`` included, replaces the
  default, and ``lib/`` is deliberately not in it, being hand-written source in many
  packages. Under the default ``@``, a JSDoc comment's tag lines are read by the one-line
  parser like any other line: one that it would turn into a marker (a comma, say, as in
  ``@param a the first, thing``) is a ``jsdoc_tag`` warning instead of a need with the id
  ``thing``, and a tag line it would ignore stays silent; choose a start sequence other
  than ``@``, ``[[`` for example, and the check never runs: a JSDoc line is then read as
  any other line, a marker only where it holds ``[[``.

- 🐛 A source file added to a ``src-trace`` directive's scope is seen by the next
  incremental build, with no ``-E`` (`#2040 <https://github.com/useblocks/sphinx-needs/issues/2040>`__).

  Sphinx re-read the document hosting the directive when a file it had analysed was edited
  or removed, but a file added to its ``:directory:`` (or to the project, for a directive
  with neither option) was a dependency of nothing: its one-line needs and references
  appeared only once the document changed. Each directive now records its scope, and every
  build walks each recorded scope again -- one directory walk per scope, no parsing -- and
  re-reads the documents whose files changed. A ``:file:`` scope is that one file, so a new
  file beside it costs nothing. The build's output and doctree directories are never
  traced, nor is any builder's output elsewhere (the ``.ignore`` bullet below). The
  walk costs roughly 0.1 s per
  2,000 discovered files on an Apple M2 Pro laptop, whatever their size -- the
  directive's own discovery plus a ``stat`` per file -- while parsing them costs tens of
  times more (2,000 200-line C++ files: ~0.1 s of walk against ~9 s of analysis).

- ✨ A project that no ``src-trace`` directive traces has its ``@need-ids:`` references
  attached anyway (ubCode's config-only mode), behind the same gate as a directive's. Its
  whole source directory is analysed, in the main process and so under ``-j N`` too, and
  no need is created from it -- its line counts the one-line needs it did not create.
  Every build walks the directory and analyses it again only when its files or the
  configuration changed (and keeps the result, writing the root document if it must); a
  failing scan warns ``codelinks.need_id_ref`` and the build goes on.

- 🐛 A need's card is rewritten when its code references change, whichever document it is
  in: a source-only edit used to update ``needs.json`` but leave the card in a document
  that was not read again showing the old references. Such a document is now written
  again (not read again). A ``needtable`` in a third document that filters on the field is
  still rewritten only when that document is.

- 🐛 A source file reached through a symbolic link inside the traced directory is analysed
  once, not once per path to it (its one-line needs used to abort the build with
  ``duplicate_id``): it is listed under its resolved path, though two spellings of one file
  on a case-insensitive file system are still two entries.

- 🐛 Two ``src-trace`` directives whose scopes overlap no longer abort the build
  (``duplicate_id``): the first directive in document order defines a one-line need found
  by both, the other skips it with a ``codelinks.duplicate_need`` warning naming both
  documents, and takes it over when the first no longer traces it (in a serial build; with
  ``-j N`` the other document takes it over only when it is next read). The id is the
  marker's or, for a one-line style without ``id``, the one Sphinx-Needs generates. A
  directive moved to another document no longer aborts the next build either. Overlapping
  directives still analyse the shared files once each
  (`#2042 <https://github.com/useblocks/sphinx-needs/issues/2042>`__).

- 🐛 A ``git_root`` that does not contain ``src_dir``, and a source file that resolves to
  outside ``src_dir``, are diagnosed instead of producing ``../`` reference paths or a
  traceback (`#2062 <https://github.com/useblocks/sphinx-needs/issues/2062>`__).

  A configured ``git_root`` that does not exist, cannot be read, or is neither ``src_dir``
  nor a directory above it, is ignored with one ``codelinks.git_root`` warning, and the
  repository root is detected from ``src_dir`` as when none is set: the remote URLs, the
  ``@need-ids:`` records and the attach all follow the detected root. It used to give
  records whose ``path`` began with ``../`` (with local URLs), or a ``ValueError``
  traceback (with remote URLs). ``codelinks analyse`` applies the same rule, warning on
  stderr, where such a ``git_root`` with a remote used to end it with a ``ValueError``.

  A file that discovery reaches through a symbolic link but whose target lies outside
  ``src_dir`` -- a file link, or a file below a followed directory link -- is skipped with
  one ``codelinks.outside_src_dir`` warning naming the link and its target, in a
  ``src-trace`` directive, a ``:file:`` scope, the scan of a project no directive traces,
  ``codelinks discover`` and ``codelinks analyse`` alike (the latter's
  ``marked_content.json`` no longer holds the file's markers). **This changes
  behaviour:** such a file used to be listed by discovery and analysed, and a build
  aborted with
  ``ValueError: … is not in the subpath of …`` as soon as it held a one-line need (URL
  fields on or off) or, with a URL field on, an ``@need-ids:`` reference; it is now never
  traced. Widen ``src_dir`` to cover the target, or exclude the link.

- 🐛 A ``src-trace`` directive whose ``:file:`` names no file -- a missing path, or a
  directory -- warns once at the directive (``codelinks.missing_file``: "src-trace:
  <target> is not a file below <src_dir>") and the build goes on, where it used to abort
  (``FileNotFoundError``, or ``IsADirectoryError`` for a directory) -- in a fresh build,
  or when the file was removed since the last; re-created, the file is traced again by
  the next build. ubCode errors the directive
  instead ("src-trace :file: … not found"); codelinks warns for every recoverable
  configuration problem
  (`#2069 <https://github.com/useblocks/sphinx-needs/issues/2069>`__).

- 🐛 Malformed one-line markers are now reported in the build, at the source line, as
  ``codelinks.oneline`` warnings; a build with ``-W`` that has one fails until the marker
  is fixed or ``suppress_warnings = ["codelinks.oneline"]`` is set. On a one-character
  start sequence such as the default ``@``, a line without the field separator is not a
  marker (ubCode's rule), so documentation tags like ``@param`` and ``@brief`` do not
  warn; an empty marker is not a marker, as in ubCode; a marker Sphinx-Needs refuses (an
  id ``needs_id_regex`` rejects, say) warns too, instead of stopping the build; and the
  messages are ubCode's (``1 given fields, minimum is 2``). The never-written warnings
  file under ``src_trace_cache`` and its reader are gone, a file nothing had written
  since at least 1.4.0 (:ref:`oneline_invalid`,
  `#2076 <https://github.com/useblocks/sphinx-needs/issues/2076>`__).

- 🐛 A one-line need whose style has no ``id`` field no longer aborts the build with
  ``KeyError: 'id'`` when local URLs are on; its source page links back to the generated
  id, and the page's back-link is a POSIX path on Windows too
  (`#2082 <https://github.com/useblocks/sphinx-needs/issues/2082>`__).

- 🐛 The source copies and pages are build state: kept up to date by every HTML build
  whether or not the directive's document is read again, under ``-j N`` too, and by HTML
  builders only (`#2070 <https://github.com/useblocks/sphinx-needs/issues/2070>`__, and the missing
  pages of `#2044 <https://github.com/useblocks/sphinx-needs/issues/2044>`__).

  With local URLs, each source file a need is created from or a reference names is copied
  into the output (``<outdir>/<src_dir name>/<path>``) and paged beside the copy -- the
  target of every local link. Both were side effects of the analysis, made only by a build
  that read the directive's document, from a registry that a ``-j N`` worker never handed
  back: a removed output directory, a second builder sharing the doctrees (``html`` then
  ``dirhtml``) or a parallel build left dead local links. What to copy and page is now kept
  in the environment, with the document (or the scanned project) it came from, and every
  HTML build writes those its output lacks or holds out of date; each page's ``[docs]`` link
  is the builder's own relative URI, so a ``dirhtml`` page links back correctly too. An
  unchanged build rewrites no copy or page; a page is written again when its source
  changed, a document tracing it -- now or before -- was read again, added or removed, or
  the output lacks it; a copy carries its source's modification time, so a source replaced
  by an older file is copied again too. A LaTeX build no longer drops source copies into
  its output; a source removed before the pages are written, or a second source copied to
  the same place (two projects whose source directories share a name), warns
  ``codelinks.source_page``. The first build after upgrading reads every document once:
  an environment from an earlier release holds no page records.

- 🐛 On Sphinx 7.4 with ``show_warning_types = True`` the ``[codelinks.*]`` type of a
  warning is shown once, not twice
  (`#2091 <https://github.com/useblocks/sphinx-needs/issues/2091>`__).

  Before Sphinx 8, Sphinx-CodeLinks appends the type to the warnings of its analysis
  itself, as Sphinx 8 does by default; it also did so when ``show_warning_types`` had
  Sphinx 7.4 append it, so the line ended in
  ``[codelinks.outside_src_dir] [codelinks.outside_src_dir]``. It is now appended only
  where Sphinx does not append it.

- 🔧 Every builder writes an ``.ignore`` file (``*``) at the root of its output and doctree
  directories, so with ``gitignore = true`` nothing any builder writes is traced --
  the extension's source copies, Sphinx's ``_downloads/`` copies of a traced source,
  another builder's whole tree -- wherever the output sits
  (`#2071 <https://github.com/useblocks/sphinx-needs/issues/2071>`__): two output trees
  inside ``src_dir`` but outside the documentation source directory
  (``sphinx-build docs build/html`` beside ``build/dirhtml``) no longer copy each other's
  copies, one level deeper per build. The directory containing the output and doctree
  directories is now skipped only for ``gitignore = false`` projects, which read no ignore
  file -- so with the default, an output directory placed directly inside a traced source
  directory no longer hides the sources beside it.

- ⬆️ ``typer`` is no longer capped below 0.26.8. The cap protected the documentation build,
  whose ``sphinxcontrib-typer`` imported a ``typer.rich_utils`` name that 0.26.8 removed;
  the ``docs`` extra now requires ``sphinxcontrib-typer`` 0.9.1 or newer, which tracks
  the new typer and declares its own floor on it.
- ⬆️ ``click`` is no longer a dependency. The line existed only to cap it below 8.2, working
  around click 8.2.0 printing an empty error when ``codelinks`` ran with no arguments -- an
  incompatibility in the typer of the time. This package never imported click itself, and
  the typer it requires no longer depends on click at all, so the cap was pinning a package
  nothing used; dropping it removes click from the environment.
- ⬆️ docutils 0.21 or newer is now required. The line was a bare ``docutils`` that left the
  floor to Sphinx, which accepts 0.20; it is now ``docutils>=0.21``, the floor the whole
  Sphinx-Needs workspace declares and type-checks against. There is no upper bound: Sphinx
  caps docutils per series itself.

- 🐛 A marked-rst block with text before its start marker on the same line was reported
  one row too low
  (`#1982 <https://github.com/useblocks/sphinx-needs/issues/1982>`__).

  The row of ``@rst`` was taken as the number of lines before it, and ``splitlines()``
  counts a partial line too -- so a one-line block such as ``// @rst … @endrst``, or an
  ``@rst`` behind a doxygen ``*`` prefix, landed on the row below. The row is now the
  number of newlines before the marker. The source maps in ``marked_content.json`` and the
  blob links built from them move up by one row for such blocks; a block whose ``@rst``
  starts its own line is unaffected.

- 🐛 ``src_trace_projects`` declared directly in ``conf.py`` are normalised before
  ``src-trace`` reads them.

  Projects configured without ``ubproject.toml`` now get the same typed
  ``source_discover_config`` and ``analyse_config`` objects as TOML-backed projects, so a
  ``src-trace`` directive no longer fails with ``KeyError: 'source_discover_config'``.

- 🐛 ``sphinx_codelinks.__version__`` reported ``"0.1.0"``.

  It had said so since the first commit, through seven releases, while the distribution
  metadata said otherwise -- so ``import sphinx_codelinks; sphinx_codelinks.__version__``
  on an installed 1.4.0 returned the wrong string. It is exported in ``__all__``, so this
  is a public-API fix rather than a cosmetic one. From now on the two move together: the
  workspace's ``bump`` command writes both, and its ``check_workspace`` fence fails when
  they disagree.

- 🐛 ``locate_git_root`` found no git root in a linked git worktree, where ``.git`` is a
  file rather than a directory
  (`#106 <https://github.com/useblocks/sphinx-codelinks/issues/106>`__).

  ``locate_git_root`` required ``.git`` to be a directory, and ``get_remote_url`` and
  ``get_current_rev`` then read ``<root>/.git/config`` and ``<root>/.git/HEAD`` directly.
  In a linked worktree ``.git`` is a file holding ``gitdir: <path>``, the remotes live in
  the main repository's git directory named by ``commondir``, and only per-worktree state
  is local -- so every ``remote-url`` and every source link was missing, and a
  documentation build with ``-nW`` failed outright. Both shapes are now handled, with a
  regression test that builds a real worktree.

- 🐛 ``get_current_rev`` reads the current commit from ``packed-refs`` when the branch's
  loose ref is gone (`#1871 <https://github.com/useblocks/sphinx-needs/pull/1871>`__).

  After ``git gc`` or ``git pack-refs --all`` -- which runs unattended on any long-lived
  checkout -- the checked-out branch has no loose ref file, so no rev was found: every
  ``remote-url`` link was missing and the build warned ``refs/heads/<x> does not exist``,
  which fails a documentation build with ``-nW``. CI and Read the Docs check out a
  detached ``HEAD`` and never took that path.

- 🐛 The ``local-url`` and ``remote-url`` links render under ``sphinx-build -j N``, and each
  project's ``remote-url`` links with that project's ``remote_url_pattern``
  (`#2039 <https://github.com/useblocks/sphinx-needs/issues/2039>`__).

  The ``src-trace`` directive wrote the two fields' ``needs_string_links`` entries into the
  configuration while it was read. A parallel worker never hands such a write back, so
  under ``-j N`` both fields rendered as plain text; every rebuild reported
  ``The configuration has changed (… 'needs_string_links' …)``; and with two projects
  whose ``remote_url_pattern`` differed, the project read last decided every need's link.
  The entries are now registered once, at ``config-inited``.

  ``remote-url`` now holds the URL it is named for. In ``needs.json`` its value is the
  project's ``remote_url_pattern`` filled in for the marker
  (``https://github.com/org/repo/blob/<commit>/src/a.cpp#L3``), where it used to be the
  fragment ``src/a.cpp#L3``. The card links to the same URL; its name is now the part of
  the URL after the commit (``src/a.cpp#L3`` for GitHub and GitLab patterns,
  ``src/a.cpp#lines-3`` for Bitbucket), or the whole URL when the pattern has no commit in
  its path. A value that is not a URL renders as text -- including a ``path#Lline`` value
  from a ``needs.json`` built by an earlier release, which used to be linked through the
  pattern. ``local-url`` is unchanged. A ``needextend`` that sets ``remote-url`` to full URLs, as
  ``codelinks write rst -r remote-url`` generates, now links to each URL as given instead
  of to the URL appended to itself.

  A ``remote_url_pattern`` containing ``,`` or ``;`` (gitweb's
  ``?p=repo.git;a=blob;f={path}``, for one) is not supported for rendering: Sphinx-Needs
  splits a string-linked value on those characters, so its link renders as several broken
  ones. The build warns about such a pattern (``codelinks.remote_url_pattern``;
  ``suppress_warnings`` silences it, which a ``-W`` build needs).

- 🐛 A project outside a git repository, or in one without a commit yet, gets no remote
  URL (`#2045 <https://github.com/useblocks/sphinx-needs/issues/2045>`__).

  Its ``remote_url_pattern`` was filled with ``None`` for the commit and the build
  machine's absolute path for ``{path}`` (``…/blob/None//home/me/project/src/a.cpp#L1``),
  and that reached ``needs.json`` as a URL. Now a created need's ``remote-url`` stays
  unset, and an ``@need-ids:`` reference falls back to its local link (or to nothing,
  without local URLs) -- as in ubCode. The ``codelinks.git_root`` warning is unchanged.

- 🔧 ``libclang`` is now genuinely optional for the test suite.

  It has always been an optional extra at runtime, and three test modules guarded it with
  ``pytest.importorskip``; a fourth imported ``sphinx_codelinks.analyse.preproc`` without
  a guard, and that package imports the libclang loader eagerly, so an environment without
  the wheel failed during collection rather than skipping. It now degrades honestly: the
  56 test cases that need the engine stop running, and the other 303 run -- the summary
  reads ``303 passed, 26 skipped``, because a module-level ``importorskip`` is one skip
  per module and never collects the tests inside it.

- 🔧 Lint and type checking now use the Sphinx-Needs workspace's configuration.

  The ``[tool.ruff]`` tables are the workspace root's, and the one per-file-ignore entry
  this package still needs went to the root with them, scoped to
  ``packages/sphinx-codelinks/tests/*`` (``E402``, ``SIM300`` -- 2 findings if it were
  dropped). It is scoped rather than ``**/tests/*`` because at the root that glob would
  silently loosen the other packages' suites too. Linting and formatting are now
  ``uv run poe lint``, which runs the whole workspace's hook set. Type checking moves from
  mypy to `ty <https://github.com/astral-sh/ty>`__ -- ``uv run poe typecheck`` -- the
  ``mypy`` dependency group becomes a ``typing`` one that pins the oldest supported Sphinx
  and docutils, and the 61 ``# type: ignore`` comments become 17 ``# ty: ignore`` ones.
  The dead ``pydantic.mypy`` plugin -- nothing in the package imports pydantic -- and the
  unused ``pytest-docker``, ``moto`` and ``psutil`` test dependencies go with it. No
  behaviour changed; the whole diff is import order, suppressions and configuration.

- ‼️ Sphinx-Needs 9.0 or newer is now required (previously 5.0 or newer).

  Sphinx-CodeLinks is being imported into the Sphinx-Needs repository as a package of its
  uv workspace, where there is exactly one Sphinx-Needs and the manifest is required to
  track it tightly — ``sphinx-needs>=9.0.0,<10`` — so a wheel can never claim compatibility
  with a release it was not tested against. The per-Sphinx-Needs test factor is gone with
  it, and the two compatibility shims the old floor needed have been deleted: the
  ``add_field`` import fallback for Sphinx-Needs < 8, and the ``add_extra_option``
  signature probe that chose between a schema-aware and a schema-less registration. Both
  already took the modern branch on Sphinx-Needs 8.5, so behaviour there is unchanged.

- ✨ Python 3.11 is now supported; the floor moves down from 3.12.

  The full test suite passes on 3.11 unchanged, and the floor now equals the one the
  Sphinx-Needs workspace declares. The test matrix runs ``py{311,312,313,314}`` against
  ``sphinx{7,8,9}``, with one corner left out: ``py311-sphinx9`` is deliberately not a
  valid environment. Not because Sphinx 9 needs Python 3.12 -- Sphinx 9.0.x declares
  ``requires-python >=3.11`` and is exactly what a Python 3.11 user resolves by default,
  since 9.1 excludes itself for them -- but to align with the Sphinx-Needs workspace this
  package is being imported into, whose ``sphinx-9`` dependency group is
  ``sphinx~=9.1; python_version >= '3.12'`` and is therefore empty on 3.11. No package in
  that workspace is tested on 3.11 against Sphinx 9, and this matrix is replaced by that
  one at import, so the combination is left unexercised here too, deliberately.

- 📚 The documentation sources moved up beside ``conf.py``, so Read the Docs can build them.

  ``docs/source/*`` is now ``docs/*``, and the docs build no longer passes ``-c``:
  ``sphinx-build -nW --keep-going -b html docs docs/_build/html`` is what
  ``uv run poe docs-codelinks`` runs and what Read the Docs runs by itself. A
  ``.readthedocs.yaml`` comes with it, and the ``docs`` requirements move from a dependency
  group to a ``docs`` extra, which is the only form Read the Docs can install. The
  rendered site is unchanged; only the "edit this page" links point at the new paths.

- ✨ The default configuration file is now ``ubproject.toml``.

  :ref:`src_trace_config_from_toml` now defaults to ``"ubproject.toml"`` and the
  documentation recommends this file name throughout. ``ubproject.toml`` is the shared
  ubCode project file, which other useblocks tools — e.g. Sphinx-Needs via
  ``needs_from_toml`` or the ubCode checker in VS Code — read as well. Keeping the
  ``[codelinks]`` configuration in this single file makes all tools aware of the
  configured codelinks projects, which previously required a separate file per tool
  (e.g. ``src_trace.toml``) and left tools like the ubCode checker reporting
  ``Unknown codelinks project`` (ubcode-pub#75).

  A default file that does not exist or contains no ``[codelinks]`` table is silently
  ignored, so existing projects without ``ubproject.toml`` keep building without new
  warnings. The default is the value ``ubproject.toml`` exactly -- left unset, or
  written in :file:`conf.py` as that string -- so a 1.4.0 project that wrote
  ``src_trace_config_from_toml = "ubproject.toml"`` no longer gets a warning for a
  missing file or a missing table. Any other value, ``./ubproject.toml`` included, is an
  explicit file and warns when missing or without the table. A file that exists but
  cannot be read or parsed -- invalid TOML, not UTF-8, a directory, a ``codelinks`` key
  that is not a table -- warns (``codelinks.config``) either way, as any configured file
  did at 1.4.0. The
  documentation project itself now stores its codelinks configuration in
  ``ubproject.toml``.

- 🐛 A value given on the command line with ``-D`` now overrides the TOML file.

  ``sphinx-build -D src_trace_set_local_url=0`` was silently overwritten by a
  ``set_local_url`` in the ``[codelinks]`` table. The order is now ``-D`` > TOML >
  :file:`conf.py` > default, as in Sphinx-Needs. Only the full ``src_trace_<key>`` name
  counts: a bare ``-D set_local_url=0``, which Sphinx rejects as an unknown setting,
  leaves the TOML value alone. ``src_trace_projects`` always comes from :file:`conf.py`
  or the TOML: Sphinx refuses to override a dictionary setting with ``-D``, and the
  dotted ``-D src_trace_projects.<name>=...`` form is not supported. Sphinx refuses
  ``-D src_trace_outdir`` too, whose default is a path, and the TOML value then stands.
  A ``-D`` value Sphinx cannot convert (``-D src_trace_set_local_url=yes`` on
  Sphinx 8.2 or newer) is now reported by Sphinx instead of being silently replaced by
  the TOML, as it already was without a TOML.

- 👌 ``ubproject.toml`` is read through `ub-project <https://pypi.org/project/ub-project/>`__,
  the shared reader of the Sphinx-Needs family, which is now a dependency
  (``ub-project>=1.1.0,<2``).

  Both the Sphinx extension and ``codelinks analyse`` parse the file and select the
  ``[codelinks]`` table through it, and relative paths are anchored through its
  ``anchor``, at the same directories as before. What changes is what a broken file
  says: every message names the file and the problem (``invalid TOML``,
  ``not valid UTF-8``, ``[codelinks] must be a table, got str``), an explicitly
  configured file without a ``[codelinks]`` table says so instead of printing
  ``'codelinks'``, and ``codelinks analyse`` shows why a file could not be loaded rather
  than only that it could not -- a ``codelinks`` key that is ``0``, ``false`` or ``[]``
  is now reported as not a table instead of as a missing section. The extension's
  warnings about its configuration file carry the type ``codelinks.config``, so
  ``suppress_warnings = ["codelinks.config"]`` silences them.

- 🐛 A one-line need or ``@need-ids`` reference inside a C++ class or struct body, with no
  function after it, is associated with that class or struct.

  The C/C++ scope table named ``class_definition``, a node kind tree-sitter-cpp never
  emits, so such a marker had no ``tagged_scope``; it now names ``class_specifier`` and
  ``struct_specifier``, the kinds the grammar does emit.

- 🐛 Marker positions are physical (changed output): a one-line need's or ``@need-ids``
  reference's ``source_map`` columns in ``marked_content.json``, and a reference's
  ``NeedIdRef`` span, count the characters before it on its line.

  They counted from the start of the comment, so an indented marker, a comment after code,
  or a comment after a non-ASCII character reported a column that was not its column in the
  file, to any tool that reads those columns (an editor jumping to a marker, say). In a
  build, whose links are line-based, only the order in which unknown ids on one line are
  reported changes. A reference's span also started at the
  whitespace after ``@need-ids:`` rather than at its first id, and ended that many
  characters early. A comment's rows are split on line breaks only: a form feed no longer
  starts a row.

  A block comment's closing ``*/`` is not marker text: ``/* @need-ids: REQ_1 */`` no longer
  names ``*/`` as a need id, and ``/* @T, IMPL_1, impl */`` no longer has the type
  ``impl */``. A one-line need on a comment's last line -- the row of a block comment's
  ``*/`` or of a docstring's closing quotes -- is no longer dropped, and a ``@need-ids:``
  with no id after it is no longer a reference without ids.

- 🐛 A Python docstring is read as its content, without its prefix letters and quotes: a
  marker on a one-row docstring, ``"""@T, IMPL_1, impl"""``, no longer has the type
  ``impl"""`` (`#2154 <https://github.com/useblocks/sphinx-needs/issues/2154>`__).

  A field-shaped tag line in a docstring is no longer a need: with the default ``@`` start
  sequence, ``@param a: the first, thing`` became a need with the id ``thing``. A line of a
  docstring -- any bare string statement directly in a module, class or function body --
  with nothing alphanumeric before its start sequence, which is directly followed by a
  docstring tag (``@param``, ``@return``, ``@raises`` and the other Epydoc, Doxygen and
  Sphinx field names) in the Epydoc field shape ``:|[ \t]+[^ \t:]+:`` (``:`` directly, or
  spaces or tabs, one word without space, tab or ``:``, and ``:``), is now a
  ``docstring_tag`` warning that says to choose a start sequence the docstrings do not
  use. ``#`` comments are not affected, nor is a tag word that opens an ordinary marker
  title, ``@todo fix the parser, IMPL_1, impl``. Whether anything alphanumeric precedes
  the start sequence is Python's own notion of alphanumeric, which ubCode's differs from
  on a few characters (combining marks, for one): a documented non-goal.

- 🐛 tree-sitter reads the whole source file, so non-ASCII text no longer breaks its parse
  (`#2155 <https://github.com/useblocks/sphinx-needs/issues/2155>`__).

  The analysis fed tree-sitter one byte per read, and a multi-byte UTF-8 character inside
  a token the grammar reads -- a YAML scalar, an identifier, a Rust, Go or C# character
  literal -- was lexed as invalid. A non-ASCII character in a YAML value lost every
  comment after it in the file -- the one-line needs, ``@need-ids:`` references and
  multi-line needs they held (``key: "é"  # @Title, ID_1, impl`` found nothing). A bash
  function name or a YAML key with a non-ASCII character lost the scope of the marker
  above it, and a Go rune literal with a non-ASCII character lost the scope of a marker
  after it. Non-ASCII identifiers in C, C++, Python, C#, Rust and Go parsed into an error
  tree as well, with unchanged output in every case measured.

- 🐛 The marked content of one row is listed in source order, by column (changed output),
  so ``marked_content.json`` is the same on every run
  (`#2150 <https://github.com/useblocks/sphinx-needs/issues/2150>`__).

  It was sorted by file and row only: two entries on one row -- two ``@need-ids:``
  comments, two one-line needs -- came out in the order tree-sitter handed the comments
  over, which differs between runs, and a need and a reference on one row always listed
  the reference first. Of two one-line needs with one id on one row of one file,
  ``src-trace`` now creates the leftmost and skips the other with a
  ``codelinks.duplicate_need`` warning; which of the two it created differed between
  builds. The order across files is unchanged: on one row, the needs of two files are
  created in the order the files are discovered.

- 🐛 Two ``codelinks analyse`` runs started together in one directory no longer race on
  creating the output directory: the second used to fail with ``FileExistsError``;
  ``SourceAnalyse.dump_marked_content`` had the same check-then-create, and no longer does.

.. _`release:1.4.0`:

1.4.0
-----

:Released: 30.07.2026

New and Improved
................

- ✨ Added Bash language support for the ``analyse`` module.

  Comments in shell scripts are now parsed for need ID references and one-line need
  definitions. ``.sh``, ``.bash``, ``.zsh``, and ``.ksh`` files are discovered when
  ``comment_type = "bash"``. The supported comment style is ``#``. Fish shell is not
  supported (no ``tree-sitter-fish`` grammar is published for the Python package).

- ✨ Added an opt-in preprocessor-aware C/C++ extraction engine, powered by libclang.

  The default tree-sitter engine sees every comment in a file, regardless of conditional
  compilation. Configuring the new :ref:`analyse.preprocessor <preprocessor_config>` table
  switches C/C++ extraction to libclang, which evaluates the preprocessor and emits only
  the markers in **active** branches — a need behind an inactive ``#if`` / ``#else`` is
  dropped. Compiler flags are resolved per file from a ``compile_commands.json``
  compilation database, with an explicit ``defines`` list for headers, which are not
  listed in such a database. Active markers keep their original line numbers.

  The engine requires the optional ``libclang`` dependency
  (``pip install 'sphinx-codelinks[libclang]'``). Plain tree-sitter C/C++ extraction is
  unaffected when it is not installed. See :ref:`preprocessor_engine` for details.

- 📚 Traced the preprocessor-aware C/C++ engine in the feature documentation.

  ``features.rst`` now declares the engine as a feature with its fault children, and the
  implementation carries the one-line markers that link back to it. The engine is therefore
  covered by the project's own traceability report, like every supported language.

- 🧪 Added a declarative fixture and snapshot test layer for marker extraction.

  Extraction cases are now data (a YAML fixture plus a captured JSON snapshot) instead of
  bespoke test functions, covering the one-line, need-ID-reference and ``@rst`` block
  surfaces across all supported languages.

Fixes
.....

- 🐛 Anchor newline-terminated one-line markers to the start of the comment.

  A start sequence (default ``@``) that appeared in free-form prose was matched anywhere in
  a comment, so a line such as ``// See @author, check the example`` was parsed as a need
  definition and the bogus ID raised ``InvalidNeedException`` in Sphinx-Needs. Markers that
  run to the end of the line now only match when nothing but comment decoration (``//``,
  ``#``, ``*``, ``///``, ``//!``, …) and whitespace precedes the start sequence. Markers
  with an explicit ``end_sequence`` (e.g. ``[[ … ]]``) are self-delimiting and remain
  position-independent, so they may still follow prose.

- 🐛 Pinned ``typer`` and ``sphinxcontrib-typer`` to keep the documentation build working.

  ``typer 0.26.8`` removed ``rich_utils.STYLE_METAVAR`` and ``sphinxcontrib-typer 0.9.1``
  requires ``rich_utils.STYLE_TYPES``; either combination broke ``sphinx-build``. The
  dependencies are now capped at ``typer<0.26.8`` and ``sphinxcontrib-typer<0.9.1``.

.. _`release:1.3.0`:

1.3.0
-----

:Released: 20.06.2026

New and Improved
................

- ✨ Added Go parser for the ``analyse`` module.

  Need ID references and one-line need definitions can now be extracted from Go source files.
  The supported comment styles are ``//`` and ``/* */``.

- ✨ Added JSONC language support for the ``analyse`` module.

  Comments in JSONC files are now parsed for need ID references and one-line need definitions.
  ``.json`` files are also checked when they begin with a comment (see jsonc.org).

- 👌 Replaced ``gitignore-parser`` with ``ignore-python`` for source discovery.

  This adds native nested ``.gitignore`` support, improves performance, and brings behavioral
  parity with ubCode. A per-project ``follow_links`` configuration option was also added.

- ⬆️ Support and test Sphinx-Needs v5-8.
- ⬆️ Allow Sphinx 9.
- 📚 Documented C# language support in ``features.rst``.
- 🧪 Added a Sphinx integration test for C# source files.

Fixes
.....

- 🐛 Register Sphinx-Needs fields with a typed schema.

  The ``project``, ``file``, ``directory`` and URL fields are now registered with a typed
  (string) schema, so they no longer trigger schema violations on needs that do not set them
  when strict Sphinx-Needs schema validation is enabled.

- 🐛 Do not mutate the ``rebuild='env'`` ``src_trace_projects`` configuration during builds.

  Incremental Sphinx builds no longer re-read every document on each run.

- 🐛 Route ``analyse`` logging through the active environment instead of installing a stderr
  handler at import time.

  Routine INFO progress no longer goes to stderr unconditionally, and importing the package no
  longer forces a logging handler onto consumers.

- 🐛 Validate field default ordering in the oneline configuration.

  A required field defined after a field with a default is now reported as an error instead of
  being silently skipped.

.. _`release:1.2.0`:

1.2.0
-----

:Released: 18.02.2026

New and Improved
................

- ✨ Added Rust parser for the ``analyse`` module.

  Need ID references and one-line need definitions can now be extracted from Rust source files.

- 👌 Added explicit ``git_root`` configuration option.

  Users can now explicitly specify the Git root directory instead of relying on automatic detection.

- 👌 Enhanced warning logging in the oneline parser.

  Warning messages now include more context to help diagnose parsing issues.

- 📚 Added traceability page to the documentation.
- 📚 Added ``features.rst`` page documenting the full feature set with source tracing.

Fixes
.....

- 🐛 Fixed space handling in marker extraction.

  Leading and trailing spaces in extracted marker content are now correctly stripped.

.. _`release:1.1.0`:

1.1.0
-----

:Released: 02.10.2025

New and Improved
................

- ✨ Added C# parser for ``analyse`` module.

  Need ID references and marked RST blocks can be extracted from C# source files.
  The comments styles supported are:(``//``, ``/* */``, ``///``)

- ✨ Added YAML parser for ``analyse`` module.

  Need ID references can be extracted from YAML files.
  The supported comment style is ``#`` as well as inline comment style, e.g. ``key: value # comment``.

- 👌 Directive ``src-trace`` itself does not create need items anymore and only generate need items from the one-line need definition in the given source.

  The need item is removed because:

  - It has no use cases so far.
  - It creates extra need items users may not actually want in their documentation
  - It creates errors with some Sphinx-Needs configurations, e.g., when ``need_id_required`` or ``needs_statuses`` is defined.

Fixes
.....

- 🐛 Replace absolute path with relative path to fix ``local-url`` not working on the non-local environment
- 🐛 Add more file extensions of C/C++ for SourceDiscover

.. _`release:1.0.0`:

1.0.0
-----

:Released: 22.08.2025

New and Improved
................

- ✨ Added a new ``analyse`` CLI command and corresponding API.

  The ``analyse`` command parses source files (Python, C/C++) and extracts markers from comments.
  It can extract three types of markers, as documented in the :ref:`analyse <analyse>` section:

  - One-line need definitions
  - Need ID references
  - Marked RST blocks

  The extracted markers and their metadata are saved to a JSON file for further processing.

- ✨ Added a new ``write rst`` CLI command.

  The ``write rst`` command writes a reStructuredText file with :external+needs:ref:`needextend <needextend>` directive from the extracted markers generated by ``analyse``.
  The generated RST can be included in the Sphinx documentation to create the source code links in the existing needs

- 👌 Replaced ``virtual_docs`` with the new ``analyse`` module.

  The ``virtual_docs`` feature, which handled one-line need definitions (:ref:`OneLineCommentStyle <oneline>`),
  has been migrated into the new ``analyse`` module and removed from the core.
  The caching feature of ``virtual_docs`` is temporarily removed and may be reintroduced later.

- 👌 Updated the ``src-trace`` Sphinx directive.

  The ``src-trace`` directive now uses the new ``analyse`` API instead of the old ``virtual_docs`` one.

- 👌 Unified configuration in TOML

  The configuration for ``src-trace`` directive defined in TOML is now compatible with the new ``analyse`` module.

.. _`release:0.1.2`:

0.1.2
-----

:Released: 16.07.2025

Fixes
.....

- 🐛 Apply default configuration values when not given

  When a user does not specify certain configuration options, the extension will automatically use predefined default
  values, allowing users to get started quickly without needing to customize every option.
  Users can override these defaults by explicitly providing their own configuration values.

- 🐛 Fix local links for multi project configurations

  Local links between docs and one-line need definitions work correctly, when :ref:`src_dir <source_dir>` in multiple
  project configurations point at different locations.

.. _`release:0.1.1`:

0.1.1
-----

:Released: 11.07.2025

Initial release of ``Sphinx-CodeLinks``

This version features:

- ✨ Sphinx Directive ``src-trace``
- ✨ Virtual Docs and Source Discovery CLI
- ✨ One-line comment to define a ``Sphinx-Needs`` need item
