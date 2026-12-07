:sd_hide_title:

.. sphinx-test-reports documentation master file, created by
   sphinx-quickstart on Thu Apr 26 09:23:44 2018.
   You can adapt this file completely to your liking, but it should at least
   contain the root `toctree` directive.

Sphinx-Test-Reports
===================

.. page-summary::

   What sphinx-test-reports is -- a Sphinx extension that turns JUnit XML and JSON test results into
   Sphinx-Needs items to link, filter and report on -- and where to start reading.

.. grid::
   :class-row: sd-w-100

   .. grid-item::
      :columns: 12
      :child-align: justify
      :class: sd-fs-3

      .. div:: sd-font-weight-bold

         Test results, inside your documentation.

      .. div:: sd-fs-5 sd-font-italic

         Turn JUnit XML and JSON test results into Sphinx-Needs items you can link, filter and
         report on, right beside your requirements.

      .. grid:: 1 1 2 2
         :gutter: 2 2 3 3
         :margin: 2
         :padding: 0

         .. grid-item::
            :columns: auto

            .. button-ref:: install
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

``Sphinx-Test-Reports`` provides the following features:

* :ref:`test-file`: Documents all test cases from a junit-based xml file.
* :ref:`test-suite`: Documents a specific test-suite and its test-cases.
* :ref:`test-case`: Documents a single test-case from a given file and suite.
* :ref:`test-report`: Creates a report from a test file, including tables and more for analysis.
* :ref:`test-results`: Creates a simple table of test cases inside a given file.
* :ref:`test-env`: Documents the used test-environment.
  Based on `tox-envreport <http://tox-envreport.readthedocs.io/en/latest/>`_.


Introduction
------------

A single documented test-case looks like this:

.. test-case:: test_add_source_parser
   :file: ../tests/doc_test/utils/pytest_sphinx_data.xml
   :suite: pytest
   :case: test_add_source_parser
   :collapse: FALSE

   Custom Message: The result is :ndf:`copy('result')` with an execution time of :ndf:`copy('time')`.

   Now follows automatically generated output like system-out, messages and text of the test-case.

Take a look into our :ref:`pytest example <example_pytest>` to see the complete result of all Sphinx tests
(:need_count:`'pytest_sphinx' in tags` test cases!).

The objects created by ``Sphinx-Test-Reports`` are based on
`Sphinx-Needs <https://sphinx-needs.readthedocs.io/en/latest/>`_.
So all features for filtering, sorting and showing data is supported.

As example, here is a shorten list of tests results from the Sphinx-pytest example:

.. needtable::
   :filter: 'REPORT' in tags and type == 'testcase'
   :columns: id, title, result
   :style_row: tr_[[copy('result')]]


Content
-------

Test reports come in two distributions: **sphinx-test-reports**, the Sphinx extension, and
**ub-test-reports**, the converter, the pytest plugin and the parsers, which run without
Sphinx and which the extension depends on. The version this site shows is the
extension's; ub-test-reports has its own version and its own
`changelog <https://github.com/useblocks/sphinx-needs/blob/master/packages/ub-test-reports/docs/changelog.rst>`__.

.. toctree::
   :maxdepth: 2
   :caption: The Sphinx extension

   install
   directives/index
   configuration
   filter
   functions
   examples/index

.. toctree::
   :maxdepth: 2
   :caption: Without Sphinx (ub-test-reports)

   cli
   pytest
   parsers

.. toctree::
   :maxdepth: 2
   :caption: Support

   support
   changelog


Other Sphinx extensions
-----------------------
In the last years, we have created several Sphinx extensions based on or related to Sphinx-Needs, to support the work of teams in (for example) the automotive industry:

.. grid:: 3
    :gutter: 2

    .. grid-item-card::
        :columns: 12 6 4 4

        .. image:: /_static/sphinx-needs-card.png
            :height: 120px
            :align: center

        Sphinx-Needs
        ^^^^^^^^^^^^
        Create, update, link, filter and present need objects like Requirements,
        Specifications, Bugs and many more — the free, MIT-licensed base extension.
        +++

        .. button-link:: https://useblocks.com/open-source/sphinx-needs
            :color: primary
            :outline:
            :align: center
            :expand:

            :octicon:`globe;1em;sd-text-primary` Website @ useblocks.com

        .. button-link:: https://sphinx-needs.readthedocs.io/en/latest/
            :color: primary
            :outline:
            :align: center
            :expand:

            :octicon:`book;1em;sd-text-primary` Technical Docs

    .. grid-item-card::
        :columns: 12 6 4 4
        :link: https://sphinx-collections.readthedocs.io/en/latest/

        .. image:: /_static/sphinx_collections_logo.png
            :height: 120px
            :align: center

        Sphinx Collections
        ^^^^^^^^^^^^^^^^^^
        Extension to collect or generate files from different sources and include them in the Sphinx source folder.

        It supports sources like Git repositories, Jinja based files or symlinks.
        +++

        .. button-link:: https://sphinx-collections.readthedocs.io/en/latest/
            :color: primary
            :outline:
            :align: center
            :expand:

            :octicon:`book;1em;sd-text-primary` Technical Docs

    .. grid-item-card::
        :columns: 12 6 4 4
        :link: https://sphinx-bazel.readthedocs.io/en/latest/

        .. image:: /_static/sphinx_bazel_logo.png
            :height: 120px
            :align: center

        Sphinx Bazel
        ^^^^^^^^^^^^
        Provides a Bazel domain in Sphinx documentation and allows the automated import of Bazel files and their documentation.
        +++

        .. button-link:: https://sphinx-bazel.readthedocs.io/en/latest/
            :color: primary
            :outline:
            :align: center
            :expand:

            :octicon:`book;1em;sd-text-primary` Technical Docs



Motivation
----------
``Sphinx-Test-Reports`` was created for an automotive project, which needs to document test results and their used
environment configuration in an human-readable format.
The goal is to provide enough information to be able to setup an identical test environment in 20+ years.

``Sphinx-Test-Reports`` is part of a software bundle, which was designed to fulfill
the parameters of the `ISO 26262 <https://en.wikipedia.org/wiki/ISO_26262>`_ standard
for safety critical software in automotive companies.

Other tools are:
`sphinx-needs <http://sphinx-needs.readthedocs.io/en/latest/>`__,
`sphinx-collections <https://sphinx-collections.readthedocs.io/en/latest/>`__ and
`tox-envreport <http://tox-envreport.readthedocs.io/en/latest/>`__.
