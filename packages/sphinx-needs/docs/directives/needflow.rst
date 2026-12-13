.. _needflow:

needflow
========

.. page-summary::

   How to draw a flow diagram of the needs a filter selects and the links between them with
   ``needflow``, using PlantUML or Graphviz: every option, how style classes and link types set the
   look, and how need parts are drawn.

.. versionadded:: 0.2.0

**needflow** creates a flowchart of filtered needs.

If you provide an argument, we use it as caption for the generated image.

.. versionchanged:: 9.5.0

   Where the needs' ``parent_needs`` form a cycle (a need its own parent, or two needs each other's, as a
   ``needs.json`` or a :ref:`needextend` can give them), each need of the cycle is drawn once, a nesting that would
   close the cycle or reach one of its needs again left out, and a cycle no need outside it holds is headed by its
   need that comes first in the diagram's result (its filter's order, or ``:sort_by:``).

.. syntax-example::

   .. needflow:: My first needflow
      :filter: is_need
      :tags: flow_example
      :link_types: tests, blocks
      :show_link_names:
      :config: lefttoright

.. versionadded:: 3.0.0

   You can now also set all or individual ``needflow`` directives to use the Graphviz engine for rendering the graph, which can speed up the rendering process for large amount of graphs.

   See the :ref:`needs_flow_engine` configuration option and the :ref:`directive engine option <needflow_engine>` for more information.

   .. dropdown:: Using Graphviz engine

      .. needflow:: My first needflow
         :engine: graphviz
         :filter: is_need
         :tags: flow_example
         :link_types: tests, blocks
         :show_link_names:
         :config: default,lefttoright

Dependencies
------------

plantuml
~~~~~~~~

``needflow``, with the default ``plantuml`` engine, uses `PlantUML <http://plantuml.com>`_ and the
Sphinx-extension `sphinxcontrib-plantuml <https://pypi.org/project/sphinxcontrib-plantuml/>`_ for generating the flows.

Both must be available and correctly configured to work.

Please read :ref:`install plantuml <install_plantuml>` for a step-by-step installation explanation.

graphviz
~~~~~~~~

``needflow``, with the ``graphviz`` engine uses the `Graphviz dot <https://graphviz.org/>`_ executable for rendering the flowchart,
and the built-in :any:`sphinx.ext.graphviz` extension from Sphinx.

See https://graphviz.org/download/ for how to install Graphviz,
and :any:`sphinx.ext.graphviz` for configuration options.
In particular, you may want to set the ``graphviz_output_format`` configuration option in your ``conf.py``.

Options
-------

.. note::

   **needflow** supports the full filtering possibilities of **Sphinx-Needs**.
   Please see :ref:`filter` for more information.

Some further options are accepted only for :ref:`ubCode compatibility <ubcode_compat_options>`, and are otherwise ignored.

.. _needflow_engine:

engine
~~~~~~

.. versionadded:: 3.0.0

You can set the engine to use for rendering the flowchart,
to either ``plantuml`` (default) or ``graphviz``.

.. _needflow_root_id:
.. _needflow_root_direction:
.. _needflow_root_depth:

.. _needflow_alt:

alt
~~~

.. versionadded:: 3.0.0

Set the ``alt`` option to a string to add an alternative text to the generated image.

If the option is not set, the graphviz engine describes the image as
``needflow graphviz diagram``.
Set the option to an empty value to publish an empty alternative text instead,
for a diagram that is purely decorative.

root_id
~~~~~~~

.. versionadded:: 3.0.0

To select a root need for the flowchart and its connected needs, you can use the ``:root_id:`` option.
This takes the id of the need you want to use as the root,
and then traverses the tree of connected needs, to create an initial selection of needs to show in the flowchart.
A need part's address (``ID.part``) as the root reads as the part's need, and a link to a part leads to the part's need.
From a part, the walk's first incoming step follows only the links naming that part, its first outgoing step follows
the need's links, and every later step follows the links of the need it reaches.

Connections are limited by the link types you have defined in the ``:link_types:`` option,
or, if not defined, every link type but the summary ones (:ref:`needflow_link_types`).
The direction of connections can be set with the ``:root_direction:`` option:
``both`` (default), ``incoming`` or ``outgoing``.

If ``:root_depth:`` is set, only needs with a distance of ``root_depth`` to the root need are shown.

Other need filters are applied on this initial selection of connected needs.

.. syntax-example::

   .. needflow::
      :root_id: spec_flow_002
      :root_direction: incoming
      :link_types: tests, blocks
      :show_link_names:

   .. needflow::
      :root_id: spec_flow_002
      :root_direction: outgoing
      :link_types: tests, blocks
      :show_link_names:

   .. needflow::
      :root_id: spec_flow_002
      :root_direction: outgoing
      :root_depth: 1
      :link_types: tests, blocks
      :show_link_names:

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :root_id: spec_flow_002
      :root_direction: incoming
      :link_types: tests, blocks
      :show_link_names:

   .. needflow::
      :engine: graphviz
      :root_id: spec_flow_002
      :root_direction: outgoing
      :link_types: tests, blocks
      :show_link_names:

   .. needflow::
      :engine: graphviz
      :root_id: spec_flow_002
      :root_direction: outgoing
      :root_depth: 1
      :link_types: tests, blocks
      :show_link_names:

.. _needflow_show_filters:

show_filters
~~~~~~~~~~~~

Adds information of used filters below generated flowchart.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :show_filters:

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :show_filters:

.. _needflow_show_legend:

show_legend
~~~~~~~~~~~

.. versionchanged:: 8.4.0
   Takes the *name* of a legend configuration.
   Written bare it still draws the legend it always drew, so no existing diagram changes.

Describes the diagram: its need types, its link types, or both.

Written without a value, the engine chooses:

.. code-block:: rst

   .. needflow::
      :show_legend:

Both engines draw their own in-image legend for that, exactly as they always have --
including the long-standing difference that ``plantuml`` lists every configured need type
while ``graphviz`` lists only the ones it drew.
That difference is deliberately left alone, so no existing diagram changes;
a named legend is how a project gets the same legend on both.
A project can also change what "bare" means, with :ref:`needs_flow_show_legend`.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :show_legend:

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :show_legend:

Written with a value, it names an entry of :ref:`needs_flow_legends`:

.. code-block:: python

   needs_flow_legends = {
       "beside": {"parts": ["types", "links"], "placement": "external"},
   }

A legend placed beside the diagram lists only what the diagram actually drew,
whichever engine drew it,
and shows its sections in the order ``parts`` gives them.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :show_legend: beside

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :show_legend: beside

The option takes a name and never the sections inline.
A project names its legends whatever it likes,
so a legend called ``types`` would collide with the section called ``types``
and need a precedence rule nobody should have to learn.
One namespace, no reserved words.

Which legend a diagram gets is resolved in order:
the name this option gives,
then :ref:`needs_flow_show_legend`,
then the engine's own legend.

Naming a legend that :ref:`needs_flow_legends` does not define is a warning on that
diagram, listing the names that are available.
The name is then treated as though it had not been written,
so the project default still applies --
a typo in one diagram does not cost the project the legend it configured.

.. _needflow_show_link_names:

show_link_names
~~~~~~~~~~~~~~~

.. versionadded:: 0.3.11

.. versionchanged:: 8.4.0
   Takes an optional value.
   Written bare it still means ``outgoing``, which is what the flag has always drawn,
   so no existing document changes.

Chooses what each connection is labelled with:

``none``
   Nothing (the default).
``outgoing``
   The outgoing title of the link type, e.g. ``links outgoing``.
``incoming``
   The incoming title of the link type, e.g. ``links incoming``.
``type``
   The bare link field name, e.g. ``links``,
   for a diagram that wants the data model rather than prose.

Written without a value, ``:show_link_names:`` means ``outgoing``:

.. code-block:: rst

   .. needflow::
      :show_link_names:

You can set the project default with :ref:`needs_flow_show_links` in **conf.py**.
Because the option now takes a value rather than only being present or absent,
a single diagram can turn labels off again with ``none``,
which the bare flag could not express.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :show_link_names: incoming

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :show_link_names: incoming

.. _needflow_link_types:

link_types
~~~~~~~~~~

.. versionadded:: 0.3.11

Defines the link types to show in the needflow.
Must contain a comma separated list of link type names.

.. code-block:: rst

    .. needflow::
       :link_types: links,blocks


By default, we show every link type but the summary ones (``summary = true`` in :ref:`needs_links`):
a summary link is a shortcut across the trace (:ref:`needs_derive_summary`), so drawing it beside the links it shortcuts
would show every path twice; it is drawn only where it is named here.

.. versionchanged:: 9.2.0

   A summary link type is left out of the default.

An identical link can show up twice in the generated needflow, if the ``copy``
option of a specific link type was set to ``True``.

In this case, the link_type **"link"** also contains the copies of the specified link_type and therefore
there will be two identical connections in the needflow.
You can avoid this by not setting **"links**" in the ``link_type`` option.

Without this option a needflow draws every link type but the summary ones
(``summary = true`` in :ref:`needs_links`); the configuration option
:ref:`needs_flow_link_types` does not change a diagram.

See also :ref:`needs_links` for more details about specific link types.

.. syntax-example::

   .. req:: A requirement
      :id: req_flow_001
      :tags: flow_example

   .. spec:: A specification
      :id: spec_flow_001
      :blocks: req_flow_001
      :tags: flow_example

      :need_part:`(subspec_1)A testable part of the specification`

      :need_part:`(subspec_2)Another testable part of the specification`

      .. spec:: A child specification
         :id: spec_flow_003
         :blocks: req_flow_001
         :tags: flow_example

   .. spec:: Another specification
      :id: spec_flow_002
      :links: req_flow_001
      :blocks: spec_flow_001
      :tags: flow_example

   .. test:: A test case
      :id: test_flow_001
      :tests: spec_flow_002, spec_flow_001.subspec_1, spec_flow_001.subspec_2
      :tags: flow_example

   .. needflow::
      :tags: flow_example
      :link_types: tests, blocks
      :show_link_names:

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :link_types: tests, blocks
      :show_link_names:

.. _needflow_direction:

direction
~~~~~~~~~

.. versionadded:: 8.4.0

Sets the direction the diagram flows in:
``down`` (the default), ``up``, ``right`` or ``left``.
The tokens ``TB``, ``TD``, ``BT``, ``LR`` and ``RL`` are accepted as aliases,
so a habit picked up from Graphviz or Mermaid does not have to be unlearned.

You can set the project default with :ref:`needs_flow_direction` in **conf.py**.

Not every engine can draw every direction.
PlantUML has no bottom-up or right-left layout at all,
so ``up`` is drawn ``down`` and ``left`` is drawn ``right``,
with one warning per project;
Graphviz draws all four.
A diagram is never refused for asking:
a plainer diagram is better than a failed build.

An explicit ``:direction:`` also wins over a layout that the ``:config:`` it is written
beside happens to set.
The config is a preamble of defaults and the option a per-element value,
which is the precedence both engines already give them;
where the two disagree the option is used and the disagreement is reported.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :link_types: tests, blocks
      :direction: right

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :link_types: tests, blocks
      :direction: right

.. _needflow_config:

config
~~~~~~

.. versionadded:: 0.5.2

You can specify a configuration using the ``:config:`` option but you should
set the :ref:`needs_flow_configs` configuration parameter in **conf.py**,
when using the ``plantuml`` engine,
or the :ref:`needs_graphviz_styles` configuration,
when using the ``graphviz`` engine.

.. syntax-example::

   .. needflow::
      :filter: is_need
      :tags: flow_example
      :types: spec
      :link_types: tests, blocks
      :show_link_names:
      :config: monochrome

You can apply multiple configurations together by separating them via ``,`` symbol.

.. syntax-example::

   .. needflow::
      :filter: is_need
      :tags: flow_example
      :types: spec
      :link_types: tests, blocks
      :show_link_names:
      :config: monochrome,lefttoright,handwritten

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :filter: is_need
      :tags: flow_example
      :types: spec
      :link_types: tests, blocks
      :show_link_names:
      :config: default,lefttoright

**Sphinx-Needs** provides some necessary configurations already.

For ``needs_flow_configs`` they are:

.. list-table::
   :header-rows: 1
   :widths: 30,70

   - * config name
     * description
   - * mixing
     * Allows mixing of different PlantUML diagram types (e.g. Class and Deploy diagrams)
   - * monochrome
     * Changes all colors to monochrome colors
   - * handwritten
     * All lines look like they were handwritten (squiggly)
   - * lefttoright
     * Direction of boxes is left to right
   - * toptobottom
     * Direction of boxes is top to bottom (PlantUML default value)
   - * transparent
     * Transparent background
   - * tne
     * Tomorrow night eighties theme. Look `here <https://github.com/gabrieljoelc/plantuml-themes>`_ for example.
   - * cplant
     * Cplant theme. Read `this <https://github.com/aoki/cplant>`_ for example.

For ``needs_graphviz_styles`` they are:

.. list-table::
   :header-rows: 1
   :widths: 30,70

   - * config name
     * description
   - * default
     * Default style used when ``config`` is not set
   - * lefttoright
     * Direction of boxes is left to right
   - * toptobottom
     * Direction of boxes is top to bottom (default value)
   - * transparent
     * Transparent background

.. _needflow_scale:

scale
~~~~~

.. versionadded:: 0.5.3

You can set a scale factor for the final flow chart using the ``scale`` option.

``:scale: 50`` will set width and height to ``50%`` of the original image size.

We also support the numbers between ``1`` and ``300``.

.. syntax-example::

   .. needflow::
      :filter: is_need
      :tags: flow_example
      :link_types: tests, blocks
      :scale: 50

.. _needflow_highlight:

highlight
~~~~~~~~~

.. versionadded:: 0.5.3

The ``:highlight:`` option takes a single :ref:`filter_string` as a value and
sets the border for each need of the needflow to **red** if the need also passes the filter string.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :link_types: tests, blocks
      :highlight: id in ['spec_flow_002', 'subspec_2'] or type == 'req'

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :link_types: tests, blocks
      :highlight: id in ['spec_flow_002', 'subspec_2'] or type == 'req'

.. _needflow_border_color:

border_color
~~~~~~~~~~~~

.. versionadded:: 3.0.0

The ``:border_color:`` allows for setting per need border colors, based on the need data.
The value should be written with the :ref:`variant syntax <needs_variant_support>`, and each return value should be a hex (RGB) color.

.. syntax-example::

   .. needflow:: Engineering plan to develop a car
      :tags: flow_example
      :link_types: tests, blocks
      :border_color:
         [type == 'req']:FF0000,
         [type == 'spec']:0000FF,
         [type == 'test']:00FF00

.. dropdown:: Using Graphviz engine

   .. needflow:: Engineering plan to develop a car
      :engine: graphviz
      :tags: flow_example
      :link_types: tests, blocks
      :border_color:
         [type == 'req']:FF0000,
         [type == 'spec']:0000FF,
         [type == 'test']:00FF00

.. _needflow_align:

align
~~~~~

You can set the alignment for the PlantUML image using the ``align`` option.
Allowed values are: ``left``, ``center``, ``right``

.. syntax-example::

   .. needflow::
      :filter: is_need and type == 'spec'
      :tags: flow_example
      :align: center

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :filter: is_need and type == 'spec'
      :tags: flow_example
      :align: center

.. _needflow_debug:

debug
~~~~~

.. versionadded:: 0.5.2

If you set the ``:debug:``, we add the generated diagram source after the generated image,
as a line-numbered code block.
Both engines do this, so the option shows PlantUML or Graphviz source
according to which engine drew the diagram.

Helpful to identify reasons why a diagram build may have thrown errors.

.. syntax-example::

   .. needflow::
      :filter: is_need
      :tags: flow_example
      :link_types: tests, blocks
      :config: lefttoright, handwritten
      :debug:

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :filter: is_need
      :tags: flow_example
      :link_types: tests, blocks
      :config: default,lefttoright
      :debug:

.. _needflow_max_items:

max_items
~~~~~~~~~

.. versionadded:: 8.4.0

The maximum number of needs to show, applied identically by both engines.

We apply the limit after filtering and sorting, so the diagram keeps the first needs it would otherwise have shown,
and tells the reader how many needs it is hiding.
A truncated view says so in the page and emits a ``needs.max_items`` warning,
so that a build does not have to be read page by page to find it;
a project that caps deliberately can silence the warning with
``suppress_warnings = ["needs.max_items"]``.
The limit counts the entries the filter returned, which are needs, and need parts alike where the filter tests
them (:ref:`needs_views_include_parts`); with :ref:`needflow_show_parts`, it counts the needs among them alone.
Since the limit is applied before the diagram is built,
a link to a dropped need is not drawn at all,
and a need whose parent was dropped is drawn as a root instead of nested.
A need is drawn inside its parent, whether it is written inside it or states it
(:ref:`need_parent_needs`).

``:max_items: 0`` means no limit, also for a project that sets :ref:`needs_views_max_items`.
Without the option, the diagram shows as many needs as that configuration allows.

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :max_items: 2

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: flow_example
      :max_items: 2

.. _needflow_show_parts:

show_parts
~~~~~~~~~~

.. versionadded:: 9.4.0

Draws each need of the needflow with every :ref:`need part <need_part>` it has, inside it, in the need's order of
its parts (the order its content writes them, then the parts its record states), whether a link names the part or
not.
A link to a part drawn is an edge to the part's node, in the link type's ``style_part``, and a link to the need
itself an edge to the need.
Its result then holds needs alone: a part its filter selects is drawn only inside its need, as every part of the
need is, and :ref:`needflow_max_items` counts needs.
What it draws does not depend on :ref:`needs_views_include_parts` (:ref:`needflow_need_parts`), but for a filter
that reads ``needs`` itself.
A filter string that does, such as ``id in [n["id_parent"] for n in needs if n["is_part"]]``,
:ref:`filter code <filter_code>` or a :ref:`filter function <filter_func>` is handed needs and parts under ``True``,
and while the value is unset through 9.x, and needs alone under ``False``, as in every view, so what such a
needflow selects, and so draws, can differ by value: the filter string above selects the needs that have parts
under ``True``, each drawn with its parts, and no need under ``False``.

.. syntax-example::

   .. needflow::
      :filter: id in ["my_car_1", "impl_my_car_1"]
      :show_parts:

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :filter: id in ["my_car_1", "impl_my_car_1"]
      :show_parts:

common filters
~~~~~~~~~~~~~~

* :ref:`option_status`
* :ref:`option_tags`
* :ref:`option_types`
* :ref:`option_filter`

.. _needflow_styles:

Style classes
-------------

.. versionadded:: 9.4.0

A need's :ref:`style <need_style>` names style classes, and :ref:`needs_styles` gives a class a node look:
a ``fill``, a ``text`` colour, a ``border`` colour and a ``shape``.
Both engines draw its fill, text and border on a need drawn alone, on a need drawn with its parts or child needs
inside it, and on a part; what shape each is drawn as is in the table of :ref:`needs_styles`.
Property by property, the look is decided in this order, each later one above the earlier:

.. list-table::
   :header-rows: 1

   - * property
     * lowest first
   - * fill
     * the engine's default; the need type's ``color``; the classes' ``fill``
   - * text
     * the engine's default; the classes' ``text``
   - * border
     * the engine's default; the classes' ``border``; :ref:`needflow_border_color`; :ref:`needflow_highlight`
   - * shape
     * the need type's ``style`` (``node`` unless the type sets one); the classes' ``shape``

Among the classes, the last of the need's list that sets a property wins.
A need part drawn inside its need takes the fill, text and border of the need's classes, as it takes the need
type's ``color``, and never their shape.
No text colour is computed: a dark fill without a ``text`` is drawn with the engine's black text.
What each shape is drawn as on each engine, and on a need holding others, is in :ref:`needs_styles`.

This documentation's own configuration gives the class ``datastore`` a cylinder, and gives every open need tagged
``styles_example`` the class ``open_outline``, through a predicate of the ``style`` field:

.. code-block:: toml

   [needs.styles.datastore]
   node = { shape = "cylinder" }

   [needs.styles.open_outline]
   node = { fill = "#fff0f0", border = "#cc0000", text = "#660000" }

   [needs.fields.style]
   predicates = [['"styles_example" in tags and status == "open"', "open_outline"]]

.. syntax-example::

   .. spec:: Order store
      :id: STYLE_EX_STORE
      :tags: styles_example
      :status: done
      :style: datastore

   .. spec:: Order service
      :id: STYLE_EX_SERVICE
      :tags: styles_example
      :status: open
      :links: STYLE_EX_STORE

   .. needflow::
      :tags: styles_example

.. dropdown:: Using Graphviz engine

   .. needflow::
      :engine: graphviz
      :tags: styles_example

.. _needflow_link_look:

How a link type is drawn
------------------------

.. versionadded:: 9.4.0

Each edge is drawn as its link type says: its ``line`` (``solid``, ``dashed``, ``dotted``, ``thick``),
its ``arrow`` (``normal``, ``none``, ``both``, ``circle``, ``diamond``) and its ``color`` (``#`` and three or six hex
digits), keys of :ref:`needs_links` that both engines draw (:ref:`links_look`).
A link type that sets none of them is drawn as its ``style``, ``style_start`` and ``style_end`` say,
as before (but for a ``solid`` and a blank or an empty piece in ``style``, :ref:`links_style`,
and some brackets written where PlantUML takes none, :ref:`needflow_style_start`),
and an edge to a need part in its ``style_part``.

.. code-block:: toml

   [needs.links.verifies]
   line = "dashed"
   arrow = "diamond"
   color = "#00AA00"

.. _needflow_need_parts:

Need parts
----------

Without :ref:`needflow_show_parts`, what a needflow draws for a link to a :ref:`need part <need_part>` follows
:ref:`needs_views_include_parts`.

With ``False``, the default from 10.0, a needflow draws needs alone, and a link to a part of a need it draws is an
edge to that need, in the link type's ``style_part`` (dotted by default), labelled with the part's id.
The links of one need, of one link type, to parts of one need are one edge, labelled with the ids of those parts,
each once, in the need's order of its parts (the order its content writes them, then the parts its record states),
joined by a comma and a space: a need linking ``REQ_1.zeta`` and ``REQ_1.alpha``, where ``REQ_1`` writes ``zeta``
first, has one edge to ``REQ_1`` labelled ``zeta, alpha``.
A link to the need itself stays an edge of its own, unlabelled, and each link type draws its own edge.
With :ref:`needflow_show_link_names`, the edge has one label of two lines: the link type's name, then the part ids.
A link to a part the need does not have, to a part of a need that does not exist,
or to a part of a need the needflow does not draw is no edge.

With ``True``, and while it is unset through 9.x, a part the needflow's filter selects, of a need it also selects,
is drawn as a node inside that need, and a link to it as an edge to that node; a link to a part the filter does not
select draws no edge.

With :ref:`needflow_show_parts`, under every value, a needflow's result holds needs alone, and each need it draws
is drawn with every part it has inside it, in its order of its parts, whatever the filter selects; a link to
a part drawn is an edge to the part's node, labelled with no part id (with :ref:`needflow_show_link_names`, the
link type's name alone).
A link to a part the need does not have, to a part of a need that does not exist,
or to a part of a need the needflow does not draw is no edge.
What a filter that reads ``needs`` itself selects can still differ by value (:ref:`needflow_show_parts`).
