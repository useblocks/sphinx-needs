.. _need:

need items
==========

.. page-summary::

   How to write a need with its type's directive or the qualified ``need:<type>`` spelling, and every
   option a need takes -- id, status, tags, links and conditional links, hide, collapse, layout, style,
   templates, duration, completion -- plus a need's own PlantUML diagram.

Creates a **need** object with a specified type.
You can define the type using the correct directive, like ``.. req::`` or ``.. test::``.

.. syntax-example::

    .. req:: User needs to login
       :id: ID123
       :status: open
       :tags: user;login
       :collapse: false

       Our users needs to get logged in via our login forms on **/login.php**.

The code example above creates a new requirement, with a title, content, given id, a status and several tags.

All the options for the requirement directive ( ``req`` ) are optional,
but you must set a title as an argument (i.e. if you do not specify :ref:`needs_title_from_content` in the conf.py file).

.. note::

    By default, the above example works also with ``.. spec::``, ``.. impl::``, ``.. test::`` and all other need types,
    which are configured via :ref:`needs_types`. Each is also written ``.. need:<type>::`` (:ref:`need_qualified`).

.. _need_qualified:

The qualified spelling: ``need:<type>``
---------------------------------------

.. versionadded:: 9.3.0

Every need type is also written with its directive qualified by ``need:``,
``.. need:req::`` in reStructuredText and a ``{need:req}`` fence in MyST.
It takes the same arguments, options and content, and makes the same need, of type ``req``:

.. code-block:: rst

   .. need:req:: User needs to login
      :id: ID123

.. code-block:: md

   ```{need:req} User needs to login
   :id: ID123
   ```

The qualified spelling is always the need, whatever else the project loads,
and it is how a need type is written when another directive has its name:
with :ref:`needs_directive_name` (or the type's ``directive_name``) set to ``"yield"``,
a bare ``.. step::`` is sphinx-design's step, and ``.. need:step::`` the need type ``step``;
with ``"qualified"``, a need type is written only qualified.
``need`` is a Sphinx domain of its own, which holds no objects and adds nothing to ``objects.inv``.
A ``need:<name>`` naming no need type is an unknown directive, as any other.

.. _need_diagram:

Diagram support
---------------
A need object can also define its own PlantUML representation.
Therefore Sphinx-Needs looks for the :ref:`needuml` directive inside the content
and stores its PlantUML code under given key from :ref:`needuml` directive under the option name ``arch``.

This diagram data can then be used in other :ref:`needuml` calls to combine and reuse PlantUML elements.

.. syntax-example::

   .. spec:: Interfaces
      :id: SP_INT
      :status: open

      This are the provided interfaces:

      .. needuml::

         circle "Int A" as int_a
         circle "Int B" as int_b
         circle "Int C" as int_c

   Reuse of :need:`SP_INT` inside a :ref:`needuml`:

   .. needuml::

      allowmixing

      {{uml("SP_INT")}}
      node "My System" as system

      system => int_a


This simple mechanism is really powerful to design reusable and configurable SW architecture diagrams.
For more examples and details, please read :ref:`needuml`.

Filter for diagrams
~~~~~~~~~~~~~~~~~~~
The option ``arch`` can be easily used for filtering. For instance to show all need objects, which
are representing some kind of a diagram.

.. syntax-example::

   .. needtable::
      :filter: bool(arch)
      :style: table
      :columns: id, type, title


Options for Need Type
---------------------

.. _need_id:

id
~~
The given ID must match the regular expression (regex) value for the :ref:`needs_id_regex` parameter in **conf.py**.
The Sphinx build stops if the ID does not match the regex value.

With :ref:`needs_namespaced_ids` on (off by default until 10.0), an id holding ``::`` names a namespace:
``nc::REQ_1`` is the need ``REQ_1`` in the namespace ``nc``
(:ref:`namespaced_ids`).

If you do not specify the id option, we calculate a short hash value based on the title. The calculated value can 
also include title if :ref:`needs_id_from_title` is set to **True**.
If you don’t change the title, the id will work for all upcoming documentation generations.

The id is the reference to a need that shows its title (:ref:`role_need`).
A label written directly before a need (``.. _my-label:``) is an anchor on the need, as a label before a note or a paragraph is:
a ``:ref:`` to it needs its own text (``:ref:`see the need <my-label>```); a bare ``:ref:`` warns, as it does for a note.

.. _need_status:

status
~~~~~~
A need can only have one status, and the :ref:`needs_statuses` configuration parameter may restrict its selection.


.. _need_tags:

tags
~~~~
You can give multiple tags by separating each with **;** symbol, like ``tag1;tag2;tag3``. White spaces get removed.

.. _need_links:

links
~~~~~
The ``links`` option can create a link to one or several other needs, no matter the need type.
All you must specify is the ID for the need.

You can easily set links to multiple needs by using **;** as a separator.

.. syntax-example::

   .. req:: Link example Target
      :id: REQ_LINK_1

      This is the target for a link. Itself has no link set.

   .. req:: Link example Source
      :links: REQ_LINK_1

      This sets a link to id ``REQ_LINK_1``.

.. _need_conditional_links:

conditional links
+++++++++++++++++

.. versionadded:: 8.0.0

In requirements management, traceability is not just about *whether* two needs are linked,
but whether the link is **valid in context**.
For example, a specification should only link to requirements that are ``"open"`` or ``"approved"``,
or a test should only reference an implementation at a compatible version.

You can attach a condition to any link by appending a :ref:`filter_string` in square brackets after the target ID.
The condition is evaluated against the **targeted** need.
If the condition evaluates to ``False``, a warning is emitted with the subcode ``needs.link_condition_failed``.
If the condition syntax is invalid, a warning is emitted with the subcode ``needs.link_condition_invalid``.

The syntax is ``TARGET_ID[condition]``, for example:

.. code-block:: rst

   .. spec:: My Specification
      :links: REQ_001[status=="open"]

This creates a link from the specification to ``REQ_001``, but emits a warning if ``REQ_001`` does not have ``status`` equal to ``"open"``.

You can use any valid :ref:`filter_string` expression as the condition.
The condition is evaluated with the fields of the **target** need as variables,
so you can check any of its attributes (``status``, ``type``, ``tags``, etc.).

Multiple links can be specified, each with their own condition:

.. code-block:: rst

   .. spec:: Another Specification
      :links: REQ_001[status=="open"], REQ_002[type=="req"]

Links without conditions continue to work as before:

.. code-block:: rst

   .. spec:: Mixed links
      :links: REQ_001[status=="open"], REQ_002

.. note::

   Any number of opening ``[`` brackets can be used to start the condition,
   as long as the same number of closing ``]`` brackets end the link.
   The condition runs to those closing brackets, so it may itself contain square brackets (e.g. for list indexing),
   and end with one: ``REQ_001[[tags[0]=="important"]]``, ``REQ_001["important" == tags[0]]`` and
   ``REQ_001[status in ["open"]]`` are each the condition within the outermost brackets.

   A condition that starts with ``[`` and ends with ``]`` is written with one space after the opening brackets,
   which is not part of the condition: ``REQ_001[ ["important"] == tags[:1]]`` is the condition
   ``["important"] == tags[:1]``.
   The ``needs.json`` writer spells conditions the same way, so every condition reads back as it was written.

.. note::

   Conditional link syntax is also supported in link strings within ``needs.json`` files
   loaded via :ref:`needimport` or :ref:`needs_external_needs`.
   For example, a need in a JSON file can have
   ``"links": ["REQ_001[status==\"open\"]"]``
   and the condition will be evaluated during the build just as it would for a directive-defined link.

.. seealso::

   :ref:`needs_json_include_link_conditions` — controls whether conditions are included in ``needs.json`` output.

extra links
+++++++++++

By using :ref:`needs_links <needs_links>`, you can use the configured link-types to set additional **need** options.

.. code-block:: python

   # conf.py
   needs_links = {
      "blocks": {
         "incoming": "is blocked by",
         "outgoing": "blocks"
      },
      "tests": {
         "incoming": "is tested by",
         "outgoing": "tests",
         "copy": False,
         "color": "#00AA00"
      }
   }

.. syntax-example::

   .. req:: test me
      :id: test_req

      A requirement, which needs to be tested

   .. test:: test a requirement
      :id: test_001
      :tests: test_req

      Perform some tests

.. _need_parent_needs:

parent_needs
~~~~~~~~~~~~

.. versionadded:: 9.5.0

   A need may state its parent, and a need has at most one parent.

A need has at most one parent, which its ``parent_needs`` holds and its ``parent_need`` names;
the parent lists the need in its ``parent_needs_back``.

A need written inside the content of another need is that need's child: the need it is written in is its parent.
A need written in no need may state its parent with ``:parent_needs:``, whose value is one need id:

.. syntax-example::

   .. req:: A parent
      :id: PARENT_EX_1

   .. req:: A child, stating its parent
      :id: PARENT_EX_2
      :parent_needs: PARENT_EX_1

A :ref:`needextend` may state it too, and a :ref:`needimport` keeps the parent a record names
when the same import creates that parent (:ref:`needimport_nested`).
A :ref:`needflow` draws a need inside its parent, stated or nested.

Each of these is reported as one ``needs.parent_needs`` warning, at the need it names, and decided as follows:

- a parent stated for a need written inside another (by its option or a ``needextend``, which replaces, appends to
  or deletes it) that is not the need it is written in: the need it is written in stays its parent;
  a stated parent equal to it (a part or a condition of it included) is silent and changes nothing.
  A computed (``[[…]]``) parent stated on such a need is reported whatever it computes:
  the parent is decided where the need is read, before any computed value is;
- more than one parent stated for a need written in no need (two ids in its option, in a ``needextend``,
  or in the record a ``needimport`` reads, of those the import keeps): the first, as written, is its parent;
  a part or a condition of a need stated beside it is the same parent.
  A computed (``[[…]]``) parent that computes more than one keeps the first it computes;
- a parent a ``needextend`` appends to a need written in no need that has one: the need keeps the parent it has
  (an append onto a computed parent keeps the first parent it computes, else the first appended);
- a need that is its own ancestor (a cycle of ``parent_needs``): one warning for each need on the cycle,
  whose parents stay as stated.

A ``needextend`` replacing the stated parent of a need written in no need is no finding: the need has one parent,
the new one; one deleting it leaves the need with none.
A need of :ref:`needs_external_needs` keeps every parent its record states, with no warning:
it belongs to another project.
A stated parent that does not exist is reported as every link to an unknown need is (``needs.link_outgoing``),
and the ``target_types`` of ``parent_needs`` (:ref:`needs_links`) check a stated parent as they check a nested one.
Neither a ``parent_needs`` default (:ref:`needs_links`), nor the ``parent_needs`` of a :ref:`list2need` item
(written inline or given by ``:links-down:``), nor a value an extension passes through the API for a need written
in a document, is a stated parent: each is ignored, as before.

Under ``-W`` a project that gives a need two parents, or a parent beside the need it is written in,
or a cycle, fails a build that passed before.
Add ``"needs.parent_needs"`` to ``suppress_warnings`` to silence the warning; the parent is decided all the same.
A stated parent that now takes effect is also checked as every link is, and fails ``-W`` the same way:
one that does not exist is ``needs.link_outgoing``, one of a type the ``target_types`` refuse is
``needs.link_target_type``, and one whose condition fails is ``needs.link_condition_failed``.
Those are silenced by their own names, not by ``needs.parent_needs``.

.. _need_delete:

delete
~~~~~~

There is a **:delete:** option. If the value of the option is set to **True**, the need will be deleted completely
from any NeedLists or NeedDicts including the ``needs.json`` file.

This option allows a user to have multiple need-objects with the same id, but only one is shown in the documentation.

Allowed values (case-insensitive):

:True: empty, ``true`` or ``yes``
:False: ``false`` or ``no``

Default: False

.. note::

   If you delete a need using the :delete: option, the need will not be part of any filter result.

.. syntax-example::

   .. req:: First Requirement Need
      :id: DELID123
      :status: open
      :delete: true

      Need with ``:delete:`` equal to ``true``.

   .. req:: Second Requirement Need
      :id: DELID123
      :delete: false

      Need with ``:delete:`` equal to ``false``.

      .. spec:: Nested Need without delete option
         :id: DELID124
         :tags: nested-del-need

         Need with ``:delete:`` option not set.


.. _need_hide:

hide
~~~~
There is a **:hide:** option. If this is set to **True**, the need is hidden: with :ref:`needs_hidden_needs`
unset it is not shown where it is written, and under ``"collapsed"`` it is drawn there, closed in a builder
writing HTML (see below).
It is still a need of the project: every filter and view selects it, and it is in ``needs.json``.
How a hidden need is read and drawn is :ref:`needs_hidden_needs`.

Allowed values (case-insensitive):

:True: empty, ``true`` or ``yes``
:False: ``false`` or ``no``

Default: False

**With** :ref:`needs_hidden_needs` **unset** (the default), a need hidden when it is created (by this option
set to true, a field default or predicate, :ref:`needimport`'s ``:hide:``, a record's ``hide``) is not read, and
is drawn nowhere. So it loses:

* the parts its content marks (:ref:`need_part`): a reference to one is reported as not found
  (``needs.link_ref``); it keeps the parts it is given;
* every need written inside it, and every need a directive inside it (a :ref:`needimport`, say) would create:
  they do not exist (in a need :ref:`needimport` creates, one the file does not hold is reported, as it is in a
  drawn one's: :ref:`hidden imported needs <needimport_nested_hidden>`);
* its anchor, and the labels in its content: a link to the need (a :ref:`role_need`, a needtable's id cell, a
  needflow node) leads to a place the page does not have, without a warning, and a ``:ref:`` to a label in it is
  an ``undefined label``;
* the findings in its content: a markup error in it is not reported, and the references in it are not read (a
  ``content_links`` rule of :ref:`needs_derive` and :ref:`links_from_content <links_content>` find none, and warn
  ``no stored node``).

A :ref:`needlist` writes it as plain text, and :ref:`needextract` cannot draw it (``needs.needextract``). A need
whose ``hide`` is decided after it is created (by a :ref:`needextend`, or by a :ref:`dynamic function
<dynamic_functions>` or a :ref:`variant <needs_variants>` in this option's value) is read as a visible need is, and
only its card is left out.

**With** ``needs_hidden_needs = "collapsed"``, a hidden need is read as a visible need is, however ``hide`` was set,
and is drawn from its ``hide`` once every :ref:`needextend` is applied:

* in a builder writing HTML (``html``, ``dirhtml``, ``singlehtml``, ``epub``), its card inside a closed disclosure.
  The summary is the card's header (type, title and id). The need's own anchor is outside the disclosure, so a
  link to the need lands on the closed card, and a link to a part, a nested need or a label inside it opens it, in a
  browser that opens a ``<details>`` holding the target of a link;
* in every other builder, which has no disclosure, its card as a visible need's card is written: what such a
  builder writes for the project is what it writes for the same project with the ``hide`` taken off (but for
  the need's templates and for what reads ``hide`` itself, below), so a toctree, a footnote, a citation or a need
  inside the hidden need is written where it would be, and a ``gettext`` catalog holds the hidden need's text.

A :ref:`needlist` links it, :ref:`needextract` draws its card whole where it extracts it, the children of a hidden
:ref:`list2need` item are that item's children, and a need imported under :ref:`needimport`'s ``:hide:`` has the
parts its content marks, before the parts its record gives.

A project that sets the value can newly see:

* needs that did not exist: every need written inside a hidden need, or created by a directive inside one, with
  the hidden need as its parent;
* a need refused for its id: a need nested in a hidden need, whose id another need already has, was never created,
  and is now refused (``needs.create_need``);
* findings reported for the first time: a markup error in a hidden need's content, and a ``:need:`` reference in it
  to a need that does not exist, as the content of needs imported under ``:hide:`` may hold (``needs.link_ref``);
* notices about what a hidden need now has: a ``needs.views_include_parts`` notice from a view whose filter selects
  the parts of a hidden need, and a :ref:`needextract` of a hidden need whose content holds a footnote reference,
  which it cannot resolve (``needs.needextract``);
* a ``text`` or ``man`` build that ends where a hidden need holds a need nested in it, or where a
  :ref:`needextract` draws such a need, as it ends for a visible need with a need nested in it (those writers draw
  no table inside a table); and a ``latex`` build that ends where a :ref:`needextract` draws a hidden need holding
  a ``toctree``, as it ends for a visible one.

Left as they are, whatever the value: the output of a hidden need's ``pre_template`` and ``post_template`` is not
drawn (it is in ``needs.json``: :ref:`need_templates_portability`);
``hide`` stays the need's data, so a filter or a table column that reads it finds it set; and
:ref:`delete <need_delete>` still makes a need not exist at all.

.. _need_collapse:

collapse
~~~~~~~~
If set to **True**, the details section containing status, links or tags is not visible.
You can view the details by clicking on the forward arrow symbol near the need title.

If set to **False**, the need shows the details section.

Allowed values (case-insensitive):

:True: empty, ``true`` or ``yes``
:False: ``false`` or ``no``

Default: False

.. syntax-example::

   .. req:: Collapse is set to True
      :tags: collapse; example
      :collapse:

      Only title and content are shown

   .. req:: Collapse is set to False
      :tags: collapse; example
      :collapse: False

      Title, tags, links and everything else is shown directly.

.. _jinja_content:

jinja_content
~~~~~~~~~~~~~

The option activates jinja-parsing for the content of a need.
If the value is set to ``true``, you can specify `Jinja <https://jinja.palletsprojects.com/>`_ syntax in the content.

The **:jinja_content:** option give access to all need data, including the original content
and the data in :ref:`needs_variant_data`.

If you set the option to **False**, you deactivate jinja-parsing for the need's content.

Allowed values (case-insensitive):

:True: empty, ``true`` or ``yes``
:False: ``false`` or ``no``

Default: False


.. syntax-example::

    .. req:: First Req Need
       :id: JINJAID123
       :jinja_content: false

       Need with ``:jinja_content:`` equal to ``false``.

       .. spec:: Nested Spec Need
          :id: JINJAID125
          :status: open
          :tags: user;login
          :links: JINJAID126
          :jinja_content:

          Nested need with ``:jinja_content:`` option set to ``true``.
          This requirement has tags: **{{ tags | join(', ') }}**.

          It links to:
          {% for link in links %}
          - {{ link }}
          {% endfor %}


    .. spec:: First Spec Need
       :id: JINJAID126
       :status: open
       :jinja_content:

       Need with ``:jinja_content:`` equal to ``true``.
       This requirement has status: **{{ status }}**.

.. _title_from_content:

title_from_content
~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.2.3

When this flag is provided on a need, a title will be derived
from the first sentence of the content.  If the title or content is not provided
then the build process will fail.

The derived title will respect the :ref:`needs_max_title_length` and provide an
elided title if needed.  By default there is no limit to the title length.

.. note::

    When using this setting ensure that the first sentence does not contain
    any special formatting you would not want in the title (bulleted lists, nested directives, etc.)

If a title is provided and the flag is present, then the provided title will
be used and a warning will be issued.

.. syntax-example::

    .. req::
       :title_from_content:

       The first sentence will be the title.  
       Anything after the first sentence will not be part of the title.

.. _need_layout:

layout
~~~~~~

.. versionadded:: 0.4.1

``layout`` can be used to set a specific grid and content mapping.

.. syntax-example::

   .. req:: My layout requirement 1
      :id: LAYOUT_1
      :tags: layout_example
      :layout: clean

      Some **content** of LAYOUT_1

.. syntax-example::

   .. req:: My layout requirement 2
      :id: LAYOUT_2
      :tags: layout_example
      :layout: complete

      Some **content** of LAYOUT_2

.. syntax-example::

   .. req:: My layout requirement 3
      :id: LAYOUT_3
      :tags: layout_example
      :layout: focus

      Some **content** of LAYOUT_3

Please take a look into :ref:`layouts` for more information.

A name that no layout defines -- a typo, a layout of another project that an imported need
carries, or a card of :ref:`needs_card_layouts` that was skipped -- is reported as a
``needs.layout_unknown`` warning at the need (where it has a location), and
:ref:`needs_default_layout` (or ``clean``, when that one is not defined either) is used in
its place. The name is checked on the need,
as a dead link is, and on the same builds: every need of the project that is not hidden and
not external is reported once, however often it is drawn, also one no builder writes (inside
an ``only`` whose expression is false, or on a page a builder leaves out). None is checked
under :ref:`needs_include_needs` ``= False``, which draws no need. A hidden or an external
need is reported only where it is drawn, while that page is written: by a view (a :ref:`needextract`), or,
for a hidden need under :ref:`needs_hidden_needs` ``= "collapsed"``, where it is written.

.. versionchanged:: 9.4.0

   Such a name ended the build where the need was drawn. A need naming a layout that is not
   defined and never drawn went unreported, and now gets one warning, which fails a ``-W``
   build: in a project built only with the ``needs`` builder, which draws no need, or where a
   layout is defined in :file:`conf.py` only under a tag and used by needs under
   ``.. only::`` of that tag. Define the layout, or add ``"needs.layout_unknown"`` to
   ``suppress_warnings``, which silences every such name, also of a need that is drawn.


.. _need_style:

style
~~~~~

.. versionadded:: 0.4.1

``style`` can be used to set a specific class-attribute for the need representation.

The class-attribute can then be selected with **CSS** to specify the layout of the need.

.. syntax-example::

   .. req:: My styled requirement
      :id: STYLE_001
      :tags: style_example
      :style: red

   .. req:: Another styled requirement
      :id: STYLE_002
      :tags: style_example
      :style: blue

   .. req:: Green is my color
      :id: STYLE_003
      :tags: style_example
      :style: green

   .. req:: Yellow and blue border
      :id: STYLE_004
      :style: yellow, blue_border

By using :ref:`dynamic_functions`, the value of ``style`` can be automatically
derived from the values of other need options.

Here ``style`` is set to ``[[copy('status')]]``,
which leads to the CSS class ``needs_style_open`` if the ``status`` option is set to ``open``.

.. syntax-example::

   .. req:: My automatically styled requirement
      :id: STYLE_005
      :status: implemented
      :tags: style_example
      :style: [[copy("status")]]

   .. req:: My automatically styled requirement
      :id: STYLE_006
      :status: open
      :tags: style_example
      :style: [[copy("status")]]

.. _need_template:

template
~~~~~~~~

.. versionadded:: 0.5.2

By setting ``template``, the content of the need gets replaced by the content of the specified template.

**Sphinx-Needs** templates support the `Jinja <https://jinja.palletsprojects.com/>`_ templating language
and give access to all need data, including the original content.

The template name must be equal to the filename in the **Sphinx-Needs** template folder, without the file extension.
For example, if the filename is ``my_template.need``, you can reference it like this: ``:template: my_template``.
**Sphinx-Needs** templates must have the file extension ``.need``.

You can specify the location of all template files by configuring the :ref:`needs_template_folder`, which is by
default ``needs_templates/``, in the **conf.py** file.

You can have several templates, but can set only one for a need.

.. dropdown:: Template ``spec_template.need``

   .. literalinclude:: /needs_templates/spec_template.need

.. syntax-example::

   .. spec:: My specification
      :status: open
      :links: STYLE_001, STYLE_002
      :id: TEMPL_SPEC
      :tags: example, template
      :template: spec_template

      This is my **specification** content.

You can find a list of need-value names in the documentation for :ref:`filter_string` or by using
the ``debug`` :ref:`layout <layouts>`.

You can automatically assign templates to specific needs by using :ref:`needs_fields`.

.. _need_pre_template:

pre_template
~~~~~~~~~~~~

.. versionadded:: 0.5.4

Adds specific content from a template *before* a **need**.
For example, you can use it to set a section name before each **need**: a heading in the output opens a section
where the output is, on a reStructuredText page and on a MyST page alike.

.. dropdown:: *Template:* ``spec_pre_template.need``

   .. literalinclude:: /needs_templates/spec_pre_template.need

.. syntax-example::

   .. spec:: My specification
      :id: TEMPL_PRE_SPEC
      :tags: example, template
      :pre_template: spec_pre_template

      This is my **specification** content.

.. _need_post_template:

post_template
~~~~~~~~~~~~~

.. versionadded:: 0.5.4

Adds specific content from a template *after* a **need**.
You can use it to show some need-specific analytics, like dependency diagrams or table of linked needs.

.. dropdown:: *Template:* ``spec_post_template.need``

   .. literalinclude:: /needs_templates/spec_post_template.need

.. syntax-example::

   .. spec:: My specification
      :id: TEMPL_POST_SPEC
      :tags: example, template
      :links: STYLE_001, STYLE_002
      :post_template: spec_post_template

      This is my **specification** content.

.. _need_templates_portability:

How need templates are rendered
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionchanged:: 9.5.0

   A template that cannot be rendered keeps its need; undefined names and unresolved fields are reported;
   template files are dependencies of their documents; a heading in pre/post output on a MyST page opens its
   section in place; ``needimport`` no longer applies a record's ``template`` or ``jinja_content``;
   output naming a file outside the source directory is reported.

:ref:`need_template`, :ref:`need_pre_template`, :ref:`need_post_template` and
:ref:`jinja_content` share these rules, whether a template is named on the need, on a :ref:`needimport`, by a
need type's or :ref:`needs_fields`' ``default`` or ``predicates``, or through the API.

**When.** A need's templates are rendered once, when the need is created -- while its document is read. A
template sees the need as it is then: its ``id`` (a generated one included, which is computed from the
authored body before the render), its ``title``, its ``type``, ``type_name`` and the type's other metadata,
where it is (``docname``, ``lineno``, ``doctype``), its authored ``content``, the defaults it was given, and
every field its need type declares (while unset ``None``, or ``[]`` for ``tags``, ``constraints`` and a link
type), with :ref:`needs_render_context` merged over them.

It does not see what is settled only later, once its content or every document is read:

* the need it is written in (``parent_needs`` and ``parent_need`` hold a :ref:`stated parent <need_parent_needs>`
  alone), its ``sections``, ``section_name`` and ``signature``, and the ``parts`` and ``arch`` its content gives;
* back links (``links_back`` is empty), the value a :ref:`needextend` sets (the template shows the value before it),
  and ``is_modified`` and ``modifications``;
* the outcome of the checks: ``constraints_passed``, ``constraints_results`` and ``constraints_error``,
  ``has_dead_links`` and ``has_forbidden_dead_links``;
* the value of a field holding a :ref:`dynamic function <dynamic_functions>`, a variant or a
  :ref:`derived value <needs_derive>`: it renders as ``None``, or as the empty value of its type where the field is not
  nullable (``""`` for a ``title``, ``0``, ``False``, ``[]``) and for a link type (``[]``). No derive rule runs on an
  imported or external need, so the value its record gives is final, and is seen.

The first three show what the need starts with, and are not reported.
A template naming a field of the last kind is reported (``needs.template_unresolved``, naming the field). To show resolved data,
write constructs that are resolved later into the output: a ``:need:`` role, :ref:`needtable` or :ref:`needflow`
filters (``'{{id}}' in links_back``), an ``:ndf:`` dynamic function -- or use a :ref:`layout <layouts>`.

**Undefined names** render empty, and are reported: a template is rendered strictly first and, when it uses
an undefined value, leniently again, with one ``needs.template_undefined`` warning naming the template and the
expression. An undefined value is an undefined name (a typo, a field another need type declares), a missing key
or attribute (``{{ mapping.missing }}``, an attribute of an unset field, which is ``None``), or an item of an
empty list (``{{ links|first }}``, ``{{ tags[0] }}`` where there is none), used anywhere but in an
``is defined`` test or the ``default`` filter: testing one for truth (``{% if typo %}``) is a use. Every
declared field is defined; test a value only some needs have with ``{% if x is defined %}`` or give it a
``default``, which report nothing. A few uses of an undefined name are not reported, as the engine lets them
pass: an ``is none`` or ``is string`` test of it. ``|join`` over one is reported (minijinja 3.1). A temporary gap:
under minijinja-py 3.1.0, a typo reached only through ``|length`` or ``|count`` renders ``0`` and is not reported
(a bug of the Python binding, `minijinja#1028 <https://github.com/mitsuhiko/minijinja/issues/1028>`__); ubCode
reports it. The output is the same as without the warning. A call of a function given directly in :ref:`needs_render_context` that returned a plain value
(a string, a number, a boolean, ``None``) is replayed in the second render, so it is made once, as with a single
render; any other call runs again -- one returning a list, a mapping, a generator or another object, and every
call of a class, a callable object, or a method or function reached through a value of the render context. One
of those with side effects may change the output. An attribute of an undefined NAME
(``{{ typo.attr }}``) is an error even then: the whole template's output is empty, as ``needs.template_render``
reports.

**Values** display as Python prints them: ``None``, ``True``, ``3``, ``1.0``. How a list or a map displays
is not guaranteed; join a list (``{{ tags | join(", ") }}``).

**Markup.** The output is written in the markup of the page the need is on: MyST on a MyST page,
reStructuredText on a reStructuredText page (and for a need written in reStructuredText on a MyST page:
inside ``{eval-rst}``, or in the reStructuredText output of a sphinx-ub-directives template). The need's
``doctype`` says which, but for a need written in MyST content of a need on a reStructuredText page (an extension can
give one), which has the page's.
Content output is the need's content; pre and post output are placed before and after the need, and a heading
in them opens a section there.

**A hidden need** (:ref:`need_hide`) has its templates rendered as any need has: ``needs.json`` holds their output,
and what they lack is reported. The output of its pre and post templates is not drawn, and no need written in it is
created, whatever :ref:`needs_hidden_needs` says; its content is read and drawn as :ref:`needs_hidden_needs` says.

**A template that cannot be rendered** -- a file the template folder does not hold, a syntax error, an error
while rendering -- never costs the need: it is created with that template's output empty, and one warning is
reported at it (``needs.template_missing``, ``needs.template_syntax`` or ``needs.template_render``). Every such
warning names the file and line the need is written in: an included file its own, and the source file for a need
sphinx-codelinks' ``src-trace`` creates from a marker. A need a :ref:`needimport` or a :ref:`needservice` creates is
reported at that directive; one of :ref:`needs_external_needs` has no location, and is named by its id.

**Files the output names.** Sphinx copies the file an image, a figure or a download names into the site, and in a
template that name may come from data. Output naming one outside the source directory (``../shared/logo.png``) is
reported, one ``needs.template_output_reads_file`` warning per file and need, and the file is still published.
**Sphinx-Needs 10.0 will not publish it.** On a page `sphinx-mounts <https://sphinx-mounts.useblocks.com/>`__ provides,
the folders of its mount take the place of the source directory. A file or folder linked into the source directory is
inside it, but ``link/../x`` is beside the link's target.

A path that stands whole in the need's own body, as it is written there, is the author's choice and is not reported;
one that stands only in a field of the need is, and so is one in a text the body includes. A path is compared as the
page holds it, so one written with an escape is not found: in Markdown write ``[x](<../a b.txt>)``, not
``../a%20b.txt``. On a MyST page the substitutions of the page and the project count as the body does; and for a need in
a Markdown file that a page includes with ``:relative-images:``, an image's path counts as its author wrote it.

To keep the file, do one of these:

* move it into the source directory;
* link it there, and name it without a ``..``;
* write its path in the need's body;
* on a mounted page, add it to the mount's ``path_check_allow``.

A link of Markdown to a file (``[text](../notes.txt)``) is a download. An image's ``:target:`` is a link, which
copies nothing. A need written in another need is judged by its own templates and its own body, and named in the
warning. If the other need's template wrote the inner need, the inner body is that template's output, and is judged by
the body of the other need. The output is judged as it is parsed: an image that a transform makes later, or a file that
a directive copies by itself, is not seen.

A picture that matplotlib's ``plot`` directive draws is not reported when the file its code is in (the script it names,
else the page) is inside the folder of ``conf.py`` (usually the source directory). Otherwise it is, as for code written
on a mounted page or in a Markdown file from outside that a page includes: put the code in a script file inside that
folder. One that another extension draws outside the source directory is reported.

**Incremental builds.** Each template file a need reads, or tries to read, is a dependency of its document:
editing, creating or deleting it re-reads the document. Until a missing template exists, its document is re-read
on every build, as Sphinx re-reads a document with any missing dependency (it is reported each time, as
``needs.template_missing``). A record's pre or post template a :ref:`needimport` looks for and does not find is
not a dependency: the import page is re-read once the template is created, or when the template folder or the
render context changes, and not on every build before.
Changing :ref:`needs_template_folder`, or a value of :ref:`needs_render_context` that can be compared between
builds, re-reads every document with a templated need. A value is compared when it survives a pickle unchanged
-- data, and a function defined at the top of a module, which is compared by its name alone: naming another function
re-reads the documents, and editing the function's body re-reads nothing. A ``lambda``, a closure or an object without
equality is not compared, and changing it re-reads nothing: build with ``-E`` after such an edit. A value that differs
on each build (a time stamp) re-reads the templated documents on each build.

**needs.json** holds what the templates rendered: ``content`` is the rendered body, ``pre_content`` and
``post_content`` the rendered decorations, and ``template``, ``pre_template``, ``post_template`` and
``jinja_content`` name what produced them, as provenance (a draft format, :ref:`needs_json_format_version`, leaves them
out, and says only that the ``content`` was rendered: :ref:`needs_builder_format_draft`). A reader of the file -- :ref:`needimport`,
:ref:`needs_external_needs`, ubCode -- never applies its ``template`` or ``jinja_content`` again: ``content``
with ``doctype`` is a complete, final description of the need's body, which ``needimport`` parses in its
``doctype`` with :ref:`needs_import_parse_by_doctype` (:ref:`needimport_parse_by_doctype`). ``needimport``
still applies a record's ``pre_template`` / ``post_template`` where the importing project has the template,
deprecated, until 10.0. See :ref:`needimport_templates`.

.. _need_duration:

duration
~~~~~~~~

.. versionadded:: 0.5.5

Track the duration of a need.

The need allows any value but the :ref:`needgantt` directive uses and interprets it as days by default.


.. _need_completion:

completion
~~~~~~~~~~

.. versionadded:: 0.5.5

Track the completion of a need.

The need allows any value but the :ref:`needgantt` directive uses and interprets it as percentage by default.


Customized Options
------------------

Sphinx-Needs supports the definition and filtering of customized options for needs.

You can read :ref:`needs_fields` for detailed information and examples.
