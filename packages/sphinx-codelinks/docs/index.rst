.. page-summary::

   What Sphinx-CodeLinks is -- traceability between source code and documentation, by defining new
   Sphinx-Needs or referencing existing need IDs from a single comment line -- and where to start
   reading.

.. grid::
   :class-row: sd-w-100

   .. grid-item::
      :columns: 12
      :child-align: justify
      :class: sd-fs-3

      .. div:: sd-font-weight-bold

         The portal to your source code

      .. div:: sd-fs-5 sd-font-italic

         ``Sphinx-CodeLinks`` is a lightweight solution for enabling traceability between source code and documentation.
         With a single line in your code, you can:

         1. Defining new ``Sphinx-Needs`` - extracted and integrated into the Sphinx build
         2. Embedding existing need IDs - extracted for cross-referencing with need items in the documentation

      .. grid:: 1 1 2 2
         :gutter: 2 2 3 3
         :margin: 2
         :padding: 0

         .. grid-item::
            :columns: auto

            .. button-ref:: basics/installation
               :ref-type: doc
               :outline:
               :color: primary
               :class: sd-rounded-pill sd-px-4 sd-fs-5

               Get Started

         .. grid-item::
            :columns: auto

            .. button-link:: https://useblocks.com/
               :outline:
               :color: primary
               :class: sd-rounded-pill sd-px-4 sd-fs-5

               About useblocks

Contents
--------

.. toctree::
   :maxdepth: 1
   :caption: Basics

   basics/introduction
   basics/installation
   basics/quickstart

.. toctree::
   :maxdepth: 1
   :caption: Components

   components/cli
   components/configuration
   components/directive
   components/oneline
   components/analyse
   components/discover
   components/write
   components/features

.. toctree::
   :maxdepth: 1
   :caption: Development

   development/roadmap
   changelog
   development/contributing
   development/traceability
