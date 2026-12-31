Template directives
===================

A template directive renders a `Jinja <https://jinja.palletsprojects.com>`__ template
with data you declare, and inserts the result into the page as if you had written it there.
Its commonest use is generating needs from a data file:
the generated needs are ordinary needs of the section that holds the directive.

Templates are rendered with `minijinja <https://github.com/mitsuhiko/minijinja>`__,
the engine ubCode renders the same templates with, configured identically on both sides.

.. _templates_contexts:

Data: contexts and ``var``
--------------------------

A context is named data, declared in ``ubproject.toml``
(or in ``conf.py``, as ``ub_template_contexts``, with templates as ``ub_directive_templates``: :doc:`configuration`),
either inline or as a JSON or TOML file under the source directory:

.. code-block:: toml

   [parse.template_contexts.reqs]
   file = "data/reqs.json"

   [parse.template_contexts.team]
   lead = "Ada"
   members = ["Bob", "Cy"]

Context data is plain data: strings, booleans, integers (in the signed 64-bit range), finite floats,
arrays (of one kind of scalar, or of tables) and tables, at most 64 levels deep.
A null, a date or time, ``inf`` or ``nan``, a mixed array, an array of arrays,
a file whose top level is not a table, a YAML file, a file of any other extension than ``.json`` or ``.toml``
(read case-insensitively), or a file that does not parse
is reported at each use (``ub_directives.template_context_invalid``), which then renders nothing.
A mapping iterates in the order the data writes it, and so do ``options`` and ``contexts``.
For ``ub-template``, a top-level ``var``, ``loop`` or ``self`` key is refused the same way,
and a key no template can name (``true``, ``none``, ``in``, …) is skipped.

Every template also sees ``var``: the project's variant data,
the same values ``.. if::`` evaluates against (``[variants]`` in ``ubproject.toml``).
Without sphinx-needs, variant data that cannot be read (a missing ``data_file``, a key of the wrong type)
stops the build with a configuration error, as it does with sphinx-needs.
A context cannot be named ``var``.

.. _templates_declared:

Declare a template directive
----------------------------

A template directive takes three pieces: the template, its declaration, and a page that uses it.

**1. Write the template**, a file under the source directory:

.. code-block:: jinja
   :caption: _templates/req_row.rst.j2

   .. req:: Owned by {{ options.owner }}
      :id: {{ argument }}
      :status: {{ options.status }}

**2. Declare the directive**, naming that file:

.. code-block:: toml
   :caption: ubproject.toml

   [parse.directive_templates.req-row]
   template = "_templates/req_row.rst.j2"   # under the source directory; or body = "…"
   description = "One requirement row"
   argument = { required = true, description = "Requirement id" }
   content = false                           # whether the directive takes a body

   [parse.directive_templates.req-row.options]
   owner = { required = true, description = "Who owns it" }
   status = { choices = ["open", "closed"], default = "open" }
   draft = { flag = true }

The template sees exactly ``argument`` (or ``none``), ``options`` (every declared option:
the written value, else its default, else ``none``; a flag is ``True`` or ``False``),
``body`` (when ``content`` is true), ``contexts`` (every context, by name) and ``var``.

**3. Use it in a page**, like any directive:

.. code-block:: rst
   :caption: index.rst

   .. req-row:: REQ_010
      :owner: Ada

which renders as if the page held:

.. code-block:: rst

   .. req:: Owned by Ada
      :id: REQ_010
      :status: open

The signature is closed: an option that is not declared, a missing required option or argument,
a value outside ``choices``, a flag written with a value, an argument to a directive that declares none,
or a body on a directive without ``content`` is reported on the use (``ub_directives.template_signature``),
which then renders nothing.

A declaration whose name is already a directive (in any case), that starts with ``need:``
(kept for sphinx-needs' need types, ``need:<type>``, even where no such type exists), that differs only in case from another,
or that gives both or neither of ``template`` and ``body`` is reported once (``ub_directives.directive_template_invalid``) and ignored.

**Markup.** A declared template writes reStructuredText or MyST Markdown:
``markup = "rst"`` or ``"md"``, else its file's name (``*.rst.j2``, ``*.md.j2``, ``*.rst.jinja``, ``*.md.jinja``),
else reStructuredText.
In a page of the other markup the output is parsed as its own markup, and may not hold
a substitution definition, a footnote or a citation (``ub_directives.template_markup_construct``).

A declaration's fields have fixed shapes (``default`` a string, ``choices`` an array of strings,
``flag``, ``required`` and ``content`` booleans, ``argument`` a table);
a wrong one refuses the declaration (``ub_directives.directive_template_invalid``),
and an unknown key is reported (``ub_directives.directive_template_unknown_key``) and ignored.

.. _templates_ub_template:

The ``ub-template`` directive
-----------------------------

Switch it on in ``ubproject.toml``; until then a use renders nothing and says so
(``ub_directives.template_switched_off``):

.. code-block:: toml

   [parse]
   ub_template_enabled = true

.. code-block:: rst

   .. ub-template:: team

      {% for m in members %}
      .. req:: Member {{ m }}
         :id: REQ_{{ m|upper }}

      {% endfor %}

Its argument names a context, whose keys are the template's variables. Options:

``:file:``
   Render this template file instead of the body:
   relative to the page, or to the source directory with a leading ``/``.
``:ctx:``
   More variables, as an inline JSON object; they override the named context's.
``:debug:``
   Also show the rendered text, as a literal block.
``:raw:``
   Emit the rendered text unparsed, as raw content of this output format (``:raw: html``).
   The format is read as the ``raw`` directive reads it, so ``:raw: HTML`` is ``html``.

How output joins the page
-------------------------

Output is inserted as body content where the directive is, as if you had written it there,
so a need it generates belongs to the section that holds the directive.

**Template output may not hold a section title** in this version: in either markup,
anywhere in the output (inside a ``note`` or a list item it writes too), wherever the directive sits.
A use whose output holds one is reported (``ub_directives.template_heading``) and renders nothing.
A rubric (``.. rubric::``, or MyST's ``{rubric}``) is not a section title, and is allowed;
so is title-like text in a ``code-block``. Put the heading in the page, above the directive.
A directive of another extension in the output that writes headings itself (sphinx-jinja2's ``jinja``, say)
is outside what ubCode and this extension promise to agree on.
Markdown output may not start with front matter (``ub_directives.template_markup_construct``).

The output may not hold another template directive (it is never expanded again)
nor a directive that reads a file the template did not declare (nor a preset of one,
written with the preset's options):
``include``, ``literalinclude``, ``csv-table`` and ``raw`` with ``:file:`` or ``:url:``,
``needimport``, ``needreport`` with ``:template:``, ``needservice``, ``src-trace``,
``graphviz``, ``mermaid``, ``plantuml`` and ``uml`` given a file, the ``auto*`` directives,
the sphinx-test-reports directives, and a need with ``:template:``, ``:pre_template:``,
``:post_template:`` or ``:jinja_content:``.
Such a directive renders nothing and is reported
(``ub_directives.template_nested_expansion``, ``ub_directives.template_output_reads_file``);
the rest of the output renders.
A directive of another extension that reads a file is your responsibility:
a Sphinx build warns when one notes a dependency (``ub_directives.template_reads_dependency``).

.. _templates_files:

Which files the output may show or offer
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A build copies the file of an image, a figure, a download or a video into the site.
In the output of a template the file's name may come from data,
so it may only name files under the source directory:

.. code-block:: rst

   .. ub-template:: reqs

      {% for r in reqs %}
      .. image:: {{ r.picture }}
      {% endfor %}

With ``picture`` set to ``img/a.png``, ``/img/a.png`` or ``../img/a.png`` (from a page in a folder), the image is shown.
With ``../../private/a.png``, a path that leaves the source directory, it is left out and reported
(``ub_directives.template_output_reads_file``, once for each reference);
a figure goes with its caption, a download keeps its text, and the rest of the output renders.
In MyST Markdown a link to a file (``[text](../notes.txt)``) is a download too.
A path that starts with two separators (``//`` or ``\\``) or a drive letter is refused on every platform, and so is
``link/../a.png`` where ``link`` is a symbolic link out of the source directory.

To show such a file all the same, do one of these:

- Move or copy it under the source directory.
- Put a symbolic link to it (or to its folder) under the source directory,
  and name it through the link, without a ``..`` after the link's name.
- Write the path yourself. A path that stands whole in the body of the directive on the page
  (of a declared template directive, or of an inline ``ub-template``) is your choice, and is not checked.
  A path in an argument, an option, ``:ctx:`` or a template file is checked.
  Write it as the build reads it, without an escape:
  in Markdown ``[text](<../secret file.txt>)``, not ``../secret%20file.txt``;
  where the markup needs the escape, name the plain path in the body a second time, say in a comment (``{# ../a b.png #}`` in an inline ``ub-template``).
  In Markdown that a page includes with ``:relative-images:``, an image's path counts as you wrote it.
  Any mention in the body counts, in a comment, a comparison or a sentence too,
  with white space or a quote after it (not a full stop or a comma):
  it allows that same path when it comes from data.
- On a page that `sphinx-mounts <https://sphinx-mounts.readthedocs.io>`__ provides,
  list the file or its folder in the mount's ``path_check_allow``.

On such a mounted page the mount's own folders take the place of the source directory:
a picture beside the page or elsewhere in the mount is shown, and one of the host project
(``/_static/logo.png``) is not, unless ``path_check_allow`` names it.
This needs a sphinx-mounts that has ``sphinx_mounts.api.document_roots``;
with an older one, a mounted page's templates may name files in the page's own folder and below it.

A picture that matplotlib's ``plot`` directive draws in the output is shown,
though its folder is outside the source directory,
when the file its code is in (the script it names, else the page) is inside the folder of ``conf.py`` (usually the source directory).
Otherwise (code written on a mounted page, or in a Markdown file from outside that a page includes)
give ``plot`` a script file inside that folder, or write the ``plot`` on the page itself.
Another extension that draws outside the source directory is refused
(``typer`` of sphinxcontrib-typer with ``:convert-png:``): use its directive on the page itself.

URLs, an image's ``data:`` and an image's ``:target:`` are not files that are copied, and are not checked,
nor is a substitution that the page itself defines.

The language
------------

Undefined values are errors (test with ``is defined``); nothing is escaped;
``break`` and ``continue``, Python methods on values (``.upper()``, ``.items()``),
``filesizeformat``, ``urlencode``, ``truncate``, ``pluralize``, ``striptags``,
``joiner()``, ``cycler()`` and ``wordwrap`` (with a positional width) are available.
There is no clock, randomness or I/O, and no ``env``
(``ub_directives.template_context_unavailable``).
``{% include %}``, ``{% import %}`` and ``{% extends %}`` name files relative to the source directory.

Limits
------

A render may write at most 1 MiB (``ub_directives.template_output_limit``)
and spend a bounded amount of work; a use over a limit renders nothing.
The output is checked once rendered, and the values a template builds on the way are not bounded
in a Sphinx build (ubCode bounds them too), so a runaway template can use a lot of memory before it is refused.
In one page, once a template has hit a limit with three different inputs,
its later uses there with yet other inputs are not rendered (``ub_directives.template_disabled``).
Every template, context file and included file a use reads is a dependency of the page.

Other findings: ``template_render_error`` (the template cannot be rendered),
``template_context_unknown`` (no context of that name), ``template_missing`` and
``template_outside_root`` (a template file), ``template_option_invalid`` (``ub-template``'s options).

Where findings are reported
---------------------------

In a Sphinx build, everything a use produces is reported at the line of its directive,
in the page or in the included file that holds it:
the needs it generates, the problems in its rendered text, and its own findings.
A render error also names the template and the line in it;
an inline ``ub-template`` is named after its page and line (``index:14``).
To see the rendered text a problem is in, add ``:debug:`` to an ``ub-template``
(for a declared template, render the same template there with ``:file:``).
ubCode is more precise: it reports the line in a body template, and the line in the rendered text.
