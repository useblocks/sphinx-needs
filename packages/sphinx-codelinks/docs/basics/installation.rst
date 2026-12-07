.. _installation:

Installation
============

.. page-summary::

   How to install sphinx-codelinks and enable it, beside sphinx-needs, in a Sphinx project.

Using Pip
---------

.. code-block:: bash

   pip install sphinx-codelinks

Activation
----------

For activation, please add ``sphinx_needs`` and ``sphinx_codelinks`` to the project's extension list in your **conf.py** file

.. code-block:: python

   extensions = [
       'sphinx_needs',
       'sphinx_codelinks'
   ]
