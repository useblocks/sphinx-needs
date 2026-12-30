.. _needimport:

needimport
==========

.. page-summary::

   How to import the needs of a ``needs.json`` file, local or remote, with ``needimport``: path forms,
   ID prefixes and namespaces, version and filter selection, and overriding tags, layout and templates
   on import.

.. versionadded:: 0.1.33

``needimport`` allows the import of needs from a JSON file.

You can generate a valid file using the builder :ref:`needs_builder`, for example:

.. code-block:: rst

   .. needimport:: needs.json
      :id_prefix: imp_
      :version: 1.0
      :tags: imported;external
      :hide:
      :collapse:
      :filter: "test" in tags
      :template: template.rst
      :pre_template: pre_template.rst
      :post_template: post_template.rst
      :allow_type_coercion: true
      :parse_by_doctype: true

The directive argument can be one of the following formats:

- A remote URL from which to download the ``needs.json``:

  .. code-block:: rst

     .. needimport:: https://my_company.com/docs/remote-needs.json

- A ``file://`` URL, which is read as a URL (as :ref:`needs_external_needs` reads a ``json_url``):

  .. code-block:: rst

     .. needimport:: file:///absolute/path/to/needs.json

- A local path relative to the containing document:

  .. code-block:: rst

     .. needimport:: needs.json

- A local path starting with ``/`` is relative to the Sphinx source directory:

  .. code-block:: rst

     .. needimport:: /path/to/needs.json

- For an absolute path on Linux/OSX, make sure to start with two ``//``:

  .. code-block:: rst

     .. needimport:: //absolute/path/to/needs.json

- For an absolute path on Windows, just use the normal drive letters with either forward or backward slashes:

  .. code-block:: rst

     .. needimport:: c:/absolute/path/to/needs.json

     .. needimport:: c:\absolute\path\to\needs.json

.. _needimport_address:

.. rubric:: What is published of a URL

A URL can hold a user and a password (``https://user:password@host/needs.json``), or a signed link's token in its
query (``?sig=...``). The file is fetched from the URL as given, by ``needimport`` and by the ``json_url`` of
:ref:`needs_external_needs` alike. Of a URL that is not a ``file://`` one:

- a ``needs.json`` of the draft format (:ref:`needs_builder_format_draft`), and the page where a ``needimport`` that
  could not read its file says so, hold it without the user, the password, the query and the fragment. Where an ``@``
  stands after the host, the page names the URL ``url`` alone, since what stands before that ``@`` may be a password.
  A ``needs.json`` of format 1 does not hold it. But where the directive is written in the content of a need, every
  ``needs.json`` holds it there as it is written, since it holds the content;
- the build log and the warnings show the user and the password as ``****:****`` and **keep the query**, which tells
  ``?ref=dev`` from ``?ref=main``: a token in the query can be read there. They can hide more than the login: a URL with
  a ``:`` after its ``://`` (a port, a time in its query, an IPv6 host) and an ``@`` later is hidden up to its last
  ``@``, and so are the host and the path of a URL that has a login and an ``@`` after its host;
- a URL without its scheme (``user:password@host/needs.json``) or with one slash (``http:/...``) is read as a path by
  ``needimport``, and one whose ``@`` is written ``%40``, or left out, as one without a login: such a URL can be shown
  whole, by a ``needimport`` in a message and on the page, by an external source in its messages;
- a token that is part of the **path** is published and shown as given. In the log and the warnings, so is a token
  alone in front of the host that holds an unencoded ``/``, ``?``, ``#`` or ``\`` (``https://a/b@host/needs.json``), or
  that follows three slashes: it cannot be told from a path that holds an ``@``. Percent-encode it.

The reason of a failed download is the HTTP status or the kind of the error, and names no part of the URL. A file that
was downloaded and is refused for what it holds is reported in words that may quote the file. A ``file://`` URL is
written, and shown on a page, whole.

A URL written in a page is also in the page's source, which an HTML build copies into its output unless Sphinx's
``html_copy_source`` is off. Write such a URL in ``conf.py`` and name it in the page by its key
(:ref:`needs_import_keys`). Three places hold or show a URL whole, and are Sphinx's own. The pickled environment holds the
configuration, and so every URL in it: the ``json`` and ``pickle`` builders copy it into their output, and
``sphinx-build`` without ``-d`` keeps it in ``.doctrees`` inside the output directory, so do not publish that file. Sphinx
prints a directive it cannot run, a ``needimport`` with an unknown option say, with its URL. And ``sphinx-build -vv``
prints the configuration.

In a user or a password, percent-encode the characters ``/``, ``?``, ``#``, ``\``, ``[``, ``]``
and ``@`` (``p%40ss`` for ``p@ss``): with one of them written plainly the file may not be found.

The key of each need in the file is its id: a need whose ``id`` differs from its key is
imported under its key, with a ``needs.needimport`` warning. :ref:`needs_id_regex` is not
applied to imported needs. A file that cannot be read -- missing, not downloaded, not
valid JSON, or without the version asked for -- is one ``needs.needimport`` warning at the
directive, and the directive imports nothing; the build goes on. A local file that is
missing is read on the next incremental build once it exists.

A value the file leaves out (:ref:`needs_json_remove_defaults`) is restored from the
file's own ``needs_schema``, the default of the field in the project that wrote it, not
from this project's declarations: a need type's default here does not fill it. This
project's defaults fill only a field to which the file's schema gives no default.

An imported need has the :ref:`parts <need_part>` its content marks, in the order written,
then the parts its record states (its ``parts``) whose id its content does not mark, in the
record's order, each with its key in ``parts`` as its id and its text on one line: each run
of white space that holds a line break (LF, VT, FF, CR, NEL U+0085, LS U+2028 or PS U+2029)
is one space, and every other character is kept. Where both give an id, the content's part
is the part, with its text, and nothing is reported. A part whose id is not one word (it
holds white space or a control character) is not taken; a ``:hide:`` import whose content
is not read keeps it (see below). The back links a record gives a part are not read: this project computes its own.
A part's key other than ``id``, ``content`` and the back links of a link type this project
has is reported once for the need, naming each such part and its keys, as
``needs.unknown_part_keys``: for every part the record states, also one that is not taken
and one whose id the content marks. Such a key costs no part.
The parts the record states alone are shown in a block after the need's content (see
:ref:`stated parts <need_stated_parts>`), so a link or a ``:need:`` reference to one is live
and lands there.
They are parts like any other, so a view whose filter the need passes lists them too while
:ref:`needs_views_include_parts` is unset or ``True``, and while it is unset reports
``needs.views_include_parts``: set it to ``False`` to select needs alone, or to ``True`` to
keep the parts without the report.

A ``needs.json`` that Sphinx-Needs wrote states each need's parts: those its content marked,
and those it was given there (its stated parts). So where this project reads each content as
the writing project did, a need that had no stated part there has none here, and its page is
unchanged. Two cases do not: a content holding an ``.. include::`` this project cannot
resolve, or may not read (:ref:`needs_import_restrict_content`), whose parts the record
carries without their text, and a content in another markup than this project reads it in,
such as a MyST need read as reStructuredText, whose ``{np}`` role is no role there; their
parts are stated parts, and in the second the part's text is on the page twice.
:ref:`parse_by_doctype <needimport_parse_by_doctype>` reads each content in the markup its
record names, where this project has a parser for it, which removes the second. A need that
had stated parts there (imported, or given by ``create_need``) has them here, with the same
texts, in the file's order, which is by id, so its block can list them in another order than
the writing project's.
``:id_prefix:`` and ``:namespace:`` change the need's id and never a part's, and
:ref:`needs_import_restrict_content` does not change the parts a record states. A need
imported with ``:hide:``, whose content is not read (:ref:`needs_hidden_needs` unset), has
its record's parts alone, as the record gives them: a part whose id is not one word, and a
text holding a line break, included. Under ``needs_hidden_needs = "collapsed"`` its content
is read, and it has its parts as a need imported without ``:hide:`` has them.

.. versionchanged:: 9.4.0

   A part the record states that the content does not mark is kept; it was dropped, and a
   link to it was dead.

.. note::

   If you are rebuilding documentation incrementally (for example, when using ``sphinx-autobuild``), Sphinx  automatically detects changes to the *local* JSON files. However, with remote URLs or a ``file://`` URL, you must run a Sphinx build with the ``-E`` flag to rebuild the environment from scratch when the remote file changes.

Options
-------

id_prefix
~~~~~~~~~

You can set ``:id_prefix`` to add a prefix in front of all imported need ids.
This may be useful to avoid duplicated ids.

.. note::

    The ids of the file are its namespace, and the prefix is that namespace's name. The
    file owns the ids it contains: a reference to one of them -- a link field, or the id
    written in a need's content -- gets the prefix whether that need is imported or not
    (``:ids:`` and ``:filter:`` leaving it out change nothing); a link given as a string
    that holds a dynamic function or a variant is left as written. A reference to an id the
    file does **not** contain is left as it is, and may resolve to a need of the
    importing project. So the importing project references the imported needs by their
    prefixed ids, and a reference rewritten to a need that is not imported with the same
    prefix is a dead link (``needs.link_outgoing`` for a link field, ``needs.link_ref``
    for a ``:need:`` role in the content).

    The content is opaque markup: every occurrence of a file id as a whole word is
    rewritten, inside code blocks and file names too; an id inside a longer word is left
    as it is, and so is one that is one end of a longer ``::``-joined id (``REQ_1`` in
    ``other::REQ_1`` or ``REQ_1::x``). A single ``:`` beside an id does not join it, nor
    does a ``::`` followed (or preceded) by anything but a letter, a digit, ``_`` or
    ``-``: white space, punctuation, a third ``:`` or the end of the text (``see
    REQ_1::`` is rewritten). Each id of the file is tested on its own, so a shorter file
    id inside a longer one that is left as it is may be rewritten: with the file ids
    ``REQ_1.SUB_2`` and ``SUB_2``, ``x::REQ_1.SUB_2`` becomes ``x::REQ_1.imp_SUB_2``
    with the prefix ``imp_``.

.. _needimport_namespace:

namespace
~~~~~~~~~

.. versionadded:: 9.4.0

Puts the imported needs into a :ref:`namespace <namespaced_ids>`, so that a supplier's
ids cannot clash with this project's: with ``:namespace: SUP``, the file's ``REQ_1`` is
imported as ``SUP::REQ_1`` and its ``nc::REQ_2`` as ``SUP::nc::REQ_2``, and every
reference inside the file to one of its own needs (a link, a link default of the file's
schema, an id written in the content) gets the same ``SUP::`` in front, as described for
``id_prefix`` above. A namespace may have several levels: ``:namespace: sup::m2`` gives
``sup::m2::REQ_1``.

.. code-block:: rst

   .. needimport:: supplier/needs.json
      :namespace: SUP

``:namespace: SUP`` is ``:id_prefix: SUP::``, with the namespace checked: it is one or more
segments joined by ``::``, each segment one or more ASCII letters, ASCII digits, ``_`` or
``-``. A value that is not a namespace (``SUP::``, ``a b``), and ``:namespace:`` given
together with ``:id_prefix:``, are each one ``needs.needimport`` warning at the directive,
saying what to write instead, and the directive imports nothing.

The ids are read as a namespace only with :ref:`needs_namespaced_ids` on. With it off (the
default in 9.x) the prefix is added all the same, every id is a plain id, and the directive
gives one ``needs.namespaced_ids_off`` warning saying so.

With it on, a need of the file whose id cannot be joined to a namespace -- an id that
starts with ``:``, or that holds ``::`` but is not a namespaced id, such as ``a::::b`` -- is
imported all the same, as ``SUP::a::::b``: a plain id, outside the namespace, which the
links of the file still reach. The directive then gives one ``needs.import_namespace``
warning, saying how many of the needs it imports are outside the namespace and naming the
first five. Add ``"needs.import_namespace"`` to ``suppress_warnings`` to silence that
warning alone; ``"needs.namespaced_ids_off"`` silences the other, and with it the warning
of a filter that reads a namespace while namespaced ids are off, which has the same type.

A sphinx-needs older than 9.4.0 does not know the option: it reports ``unknown option:
"namespace"`` (a docutils error) and imports nothing from the directive.

version
~~~~~~~

You can specify a specific version for the import using the ``:version:`` option.
This version must exist inside the imported file.

If no version is given, we use the ``current_version`` attribute from the JSON file.
In most cases this should be the latest available version.

tags
~~~~

You can attach tags to existing tags of imported needs using the ``:tags:`` option
(as a comma-separated list).
This may be useful to mark easily imported needs and to create specialised filters for them.

ids
~~~

.. versionadded:: 4.0.0

You can use the ``:ids:`` option to import only the needs with the given ids
(as a comma-separated list).
This is useful if you want to import only a subset of the needs from the JSON file.
An id the file has no need for is named in one ``needs.needimport`` warning.

filter
~~~~~~

You can use the ``:filter:`` option to imports only the needs which pass the filter criteria.
This is a string that is evaluated as a Python expression,
it is less performant than the ``:ids:`` option, but more flexible.

Please read :ref:`filter` for more information.
A filter that fails is one ``needs.needimport`` warning for the directive.
It reads each record of the file, not a need of this build, so the ``c.source`` facets (:ref:`filter_source`)
are not available in it: a facet read there is reported as not available in a needimport filter.

hide
~~~~

You can use the ``:hide:`` option to set the **hide** tag for all imported needs.
With :ref:`needs_hidden_needs` unset they are neither read nor rendered on the page;
under ``"collapsed"`` they are read, and each is drawn as a hidden need is
(:ref:`need_hide`). Either way, a need written in their content that the file does not
hold is reported as it is without ``:hide:`` (:ref:`hidden imported needs <needimport_nested_hidden>`).

collapse
~~~~~~~~

The ``:collapse:`` will hide the meta-data information by default, if set to ``True``.
See also :ref:`need_collapse` description of :ref:`need`.

.. note::

   Imported needs support :ref:`conditional links <need_conditional_links>`.
   Link strings in the JSON file can contain conditions,
   e.g. ``"links": ["REQ_001[status==\"open\"]"]``,
   and these conditions will be evaluated against the target needs during the build.

.. warning::

    * Imported needs may use different need types as the current project.
    * The sphinx project owner is responsible for a correct configuration for internal and external needs.
    * There is no automatic type transformation during an import.

allow_type_coercion
~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.1.1

Allows to enable or disable type coercion of fields for each need, and parsing of dynamic functions.
For example if the ``tags`` need field is provided as a string like ``"tag1,tag2,[[func()]]"``, it will be parsed only if this option is set to ``True``,
otherwise will fail.

This option defaults to ``True``.

.. _needimport_parse_by_doctype:

parse_by_doctype
~~~~~~~~~~~~~~~~

.. versionadded:: 9.0.0

Parses each imported need's content in the markup its ``doctype`` names, rather than in
the markup of the page the ``needimport`` is written in. A ``needs.json`` written by
Sphinx-Needs records the suffix of the page a need was written in (or the markup its content
declared), omitting ``.rst`` under :ref:`needs_json_remove_defaults`, where the file's
schema restores it; so Markdown exported from a MyST page renders as Markdown in a
reStructuredText page, and reStructuredText exported from a reStructuredText page renders
as such in a MyST page. The suffix must be one this project's ``source_suffix`` maps to a
reStructuredText or a MyST parser (as for
:ref:`content written in another markup <api_content_markup>`); a need with no
``doctype``, or an empty one, is parsed in the page's markup (and one with none records
the page's suffix, as any need that declares none).

A need whose content is parsed in its ``doctype`` keeps that ``doctype``, and the warnings
raised while parsing it name the directive's line plus the line of the content they are
on. Content that stays in the page's markup (no or an empty ``doctype``, one this project
cannot parse, a templated need) is reported as before -- in a MyST page at about twice the
directive's line (:issue:`2144`).

``:parse_by_doctype:`` alone (or ``true``) turns this on for one import, and
``:parse_by_doctype: false`` turns it off; without the option,
:ref:`needs_import_parse_by_doctype` decides.

A need rendered through a template of THIS project -- the ``:template:`` option, or a
template the project gives through :ref:`needs_fields` (a ``default``, or any
``predicates``) -- is parsed in the page's markup, template and content together: the
template is a file of the importing project, written in its pages' markup. A predicate is
decided only when the need is created, so a project with any ``template`` predicate parses
every imported need in the page's markup, also one that no predicate matches.
``pre_template`` and ``post_template`` are always parsed in the page's markup. A record's
own ``template`` or ``jinja_content`` is never applied (see :ref:`needimport_templates`),
so such a record is parsed in its ``doctype`` like any other.

If this project cannot parse a ``doctype`` -- ``.md`` without myst-parser, or a suffix
that is not in ``source_suffix`` -- the content of those needs is parsed in the page's
markup and they are imported as before, and one ``needs.import_doctype`` warning per
directive names that ``doctype`` (none if none of those needs has content, or all of them
are hidden by their record or by ``:hide:`` and their content is not read, with
:ref:`needs_hidden_needs` unset). Register the suffix, set
``:parse_by_doctype: false``, or add ``"needs.import_doctype"`` to ``suppress_warnings``.

What :ref:`api_content_markup` says content from another markup should not contain holds
here too; :ref:`needimport_restrict_content` says what the project can switch off.

.. _needimport_restrict_content:

Imported content
----------------

An imported need's content is parsed as if it had been written on the importing page:
every directive and role in it runs in the importing build, but for the generative
directives, which never run there (:ref:`needimport_nested`). An ``include`` in a record of
the ``needs.json`` reads a file of the machine that builds the importing project, and a
``raw`` block writes its markup into the output. A ``needs.json`` is trusted input,
whatever :ref:`needs_import_restrict_content` says: import only files you trust.

.. versionadded:: 9.3.0

   Set :ref:`needs_import_restrict_content` to parse the content of every imported need
   with docutils' file insertion and raw markup switched off. It is off by default in
   9.x; its entry lists what it stops, and what it does not.

.. _needimport_nested:

Needs written inside needs
--------------------------

A need may be written inside another need. The parent's ``content`` in a ``needs.json``
then holds the child's whole directive text, and the child is a record of the file of its
own, whose ``parent_needs`` names the parent. Importing such a file, each need the
directive selects is made from its record, whatever the order of the records in the file:
the child keeps its own fields, and is drawn once.

So a **generative directive** written in the content of a need made by ``needimport`` (or
in the text its ``template``, ``pre_template`` or ``post_template`` renders) is never run,
whatever :ref:`needs_import_restrict_content` says and in whichever markup the content is
read, and nothing is drawn where it stands. A file of this project that the content
includes (``include``, with :ref:`needs_import_restrict_content` off) is part of that
content, so a generative directive there is refused the same way. The generative directives are every need type's
directive (its bare name, its ``need:<type>`` spelling, and a directive preset of either);
``list2need``; ``needimport``; ``needreport``; ``src-trace``, when sphinx-codelinks is
loaded; and ``test-file``, ``test-suite``, ``test-case`` and ``test-report``, when
sphinx-test-reports is. ``needreport`` creates no need, but generates a document of its
own. The parent's stored ``content`` is unchanged: it still holds the child's directive
text (with each id of the file prefixed under ``:id_prefix:`` or ``:namespace:``). A need
an extension makes through the API (``add_need``, ``ingest_need_record``) is not made by
``needimport``, and runs its content as written, unless the directive making it is itself
written in an imported need's content.

An imported need keeps the ``parent_needs`` its record names when the same ``needimport``
creates that parent (its id prefixed as the directive prefixes it). Otherwise -- a parent
``:ids:`` or ``:filter:`` leaves out, one refused as a duplicate, or a parent that names a
need part (``REQ_1.p1``) -- the need's parent is
the need the ``needimport`` is written in, or none, as for every other imported need. So
with a ``needimport`` written inside a need, the file's roots get that need as their
parent, and the file's children keep the parents the file gives them.

A need has at most one parent (:ref:`need_parent_needs`): of a record whose
``parent_needs`` names two or more needs the same ``needimport`` creates, the first, as the
record lists them, is kept, and the need is one ``needs.parent_needs`` warning. A parent
the import does not keep (one it does not create, or a part) is no parent and no warning.

What is reported, at the line the ``needimport`` is written on, as its other warnings are:

- a need directive whose ``:id:`` is a record of the file, selected by ``:ids:`` and
  ``:filter:`` or not: nothing, since the record is the need;
- a need directive whose ``:id:`` is no record of the file (a file edited by hand, say):
  one ``needs.import_nested`` warning naming the need, its directive and its parent, since
  the need it wrote exists nowhere else;
- a need directive written without ``:id:``: nothing, since its id would be made from
  this project's configuration, which need not be the one of the project that wrote it;
- ``list2need``, ``needreport``, ``src-trace`` and the test directives: one
  ``needs.import_nested`` warning each;
- a ``needimport``: one ``needs.needimport`` warning, and it reads no file.

A directive is judged only where it stands directly in a record's content: one written
inside the body of another refused directive (a grandchild inside a child's directive) is
never read, is lost with it, and gets no warning of its own.

.. _needimport_nested_hidden:

The same is reported for a **hidden** imported need -- one imported with ``:hide:``, or
whose record's own ``hide`` is true -- whose content is not read (:ref:`needs_hidden_needs`
unset), and for the text its ``pre_template`` and ``post_template`` render, which is not
read even under ``"collapsed"``. Each text a drawn need would read is looked through for
the generative directives: it is parsed apart from the page, with the parser a drawn need
would use, and only a generative directive's ``run`` up to its refusal runs there (its
refusal first; a directive preset sets its options and name, then its base refuses).
No other directive or role runs, nothing the text holds (a label, an equation, a glossary term, a target)
is recorded in the build, and nothing else in the text is reported (its markup is not
checked), so nothing the build stores changes. Only a directive standing directly in the
text is judged there: one inside the body of another directive that parses its body
(``note``, ``only``), or in a file the text includes, is reported by a visible import,
which runs that directive, and not by a hidden one, which runs none. (One inside a
``code-block`` or ``raw`` is reported by neither.) MyST's ``{eval-rst}`` is read where it
stands, so a directive in its body is judged hidden too.

A subclass of a generative directive is generative too: the ``run`` it has when it is
made (its own, or a mixin's) is refused first, in a drawn or a hidden need's content,
unless it is marked with :func:`~sphinx_needs.api.calls_generative_run` as calling its
base's ``run``, whose refusal then decides (a directive preset's is). A ``run`` set on
the class after it is made is not supported: the class is then not generative to a
hidden import, which runs nothing of it and reports nothing. See
:func:`~sphinx_needs.api.generative_directive`.

So a subclass of the need directive needs no
:func:`~sphinx_needs.api.generative_directive`: it is already generative,
and refused as a need directive is, as the list above says
(a nested need whose ``:id:`` is a record of the file, or which has no ``:id:``, is silent;
one whose ``:id:`` is no record is reported by its id).
Decorating it puts the generic refusal in front of the need directive's own,
so every nested need written with it is reported,
a record of the file and one without ``:id:`` too,
each by the directive's name, not the nested need's.

Under ``-W`` a file holding a reported directive fails a build that passed before; a file
whose nested needs are all records of the file reports nothing and still passes. Add
``"needs.import_nested"`` to ``suppress_warnings`` to silence it.

.. versionchanged:: 9.5.0

   A generative directive in imported content was run before: a child written inside its
   parent was made again from the parent's text, and its own record was refused as a
   duplicate (or, its record sorting before the parent's, the text was refused), and
   every imported need's ``parent_needs`` was the need the ``needimport`` is written in.

   A need lost in the content of a hidden imported need, or in the text its
   ``pre_template`` and ``post_template`` render, was not reported.

Customization
-------------

The following options can be set, which overwrite the related options in the imported need itself.
So you can decide what kind of layout or style to use during import.

* layout
* style
* template
* pre_template
* post_template

.. _needimport_templates:

A record's templates
~~~~~~~~~~~~~~~~~~~~

.. versionchanged:: 9.5.0

A record's ``content`` is what its need's templates rendered in the project that wrote the
``needs.json``, and its ``template``, ``pre_template``, ``post_template`` and
``jinja_content`` name templates of THAT project: they are provenance, never instructions to
the importer (:ref:`need_templates_portability`).

- A record's ``template`` and ``jinja_content`` are never applied again: its content is
  imported as written (it used to be wrapped twice where this project had a template of the
  same name, or rendered as Jinja a second time), and the imported need names no template. A
  record is never lost because this project has no such template.
- A record's ``pre_template`` or ``post_template`` is still applied where this project has a
  template of that name. This stops in 10.0, and gives one ``needs.deprecated`` warning per
  directive and template, unless this project's own default gives every such need the same
  template, which 10.0 then still applies. To keep the output, name the template on the
  directive (``:pre_template:``, ``:post_template:``) or give it as a default of the field
  through :ref:`needs_fields`. A name on the directive decorates every need it imports, and a
  ``default`` every need, one whose record names no template too; ``predicates`` say which.
  A name this project has no template for is not applied, and not reported.
- ``pre_content`` and ``post_content`` are never imported.

The options above, and this project's own defaults, decorate the imported needs as any of
its needs.

.. _needimport-keys:

Global keys
-----------
.. versionadded:: 4.2.0

The :ref:`needs_import_keys` configuration can be used to set global keys for use as the directive arguments.

For example:

.. code-block:: python

    needs_import_keys = {"my_key": "path/to/needs.json"}

Allows for the use of:

.. code-block:: restructuredtext

    .. needimport:: my_key
