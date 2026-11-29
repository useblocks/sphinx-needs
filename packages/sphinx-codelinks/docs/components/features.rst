Features
========

.. dropdown:: 🔍 Features

   .. needtable::
      :filter: type == "feature"
      :columns: id, title, si as "SI", parent_needs_back as "Errors"

.. feature:: Define new traceability objects in source code
   :id: FE_DEF

   Create new Sphinx-Needs directly from a single comment line in your source code.
   This feature enables developers to maintain traceability information right at the point
   of implementation, ensuring that requirements, specifications, and code remain synchronized.

   By embedding traceability markers in comments, you can:

   * Define requirements, specifications, or test cases directly in source files
   * Automatically generate documentation from code comments
   * Maintain bidirectional links between documentation and implementation
   * Track coverage of requirements by implementation

   .. fault:: Traceability objects are not detected in supported languages
      :id: FAULT_1

   .. fault:: Sphinx-codelinks halucinates traceability objects
      :id: FAULT_2

.. feature:: Discover Source Code Files
   :id: FE_DISCOVERY

   Discover source code files in a specified root directory.
   The root directory shall be configurable.

.. feature:: C Language Support
   :id: FE_C_SUPPORT

   Support for defining traceability objects in C source code.

   The C language parser leverages tree-sitter to accurately identify and extract
   comments from C source files, including both single-line (``//``) and multi-line
   (``/* */``) comment styles. This ensures that traceability markers are correctly
   associated with the appropriate code structures such as functions, structs, and
   global definitions.

   Key capabilities:

   * Detection of inline and block comments
   * Association of comments with function definitions
   * Support for standard C comment conventions
   * Attachment to the adjacent function, prototype, struct, union or enum, never across code
     (see :ref:`attachment`)

   .. fault:: Traceability objects are not detected in C language
      :id: FAULT_C_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in C
      :id: FAULT_C_2

.. feature:: C++ Language Support
   :id: FE_CPP

   Support for defining traceability objects in C++ source code.

   Building upon C language support, the C++ parser handles the full complexity of modern
   C++ syntax including classes, namespaces, templates, and advanced features. The tree-sitter
   based parser ensures accurate comment extraction and scope detection across various C++
   constructs.

   Enhanced features for C++:

   * Attachment to the adjacent class, struct, namespace, function, prototype or in-class
     method declaration, through ``template`` headers and ``extern "C"``, with qualified names
     such as ``ns::Widget::draw`` (see :ref:`attachment`)
   * Support for C++ style comments (``//``) and C style comments (``/* */``)
   * Template and method declaration handling
   * Accurate association with member functions and constructors
   * Support for modern C++ features (C++11/14/17/20)

   .. fault:: Traceability objects are not detected in C++ language
      :id: FAULT_CPP_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in C++
      :id: FAULT_CPP_2

.. feature:: C# Language Support
   :id: FE_CSHARP

   Support for defining traceability objects in C# source code.

   The C# language parser leverages tree-sitter to accurately identify and extract
   comments from C# source files, including single-line (``//``), multi-line (``/* */``),
   and documentation (``///``) comment styles. This ensures that traceability markers are
   correctly associated with the appropriate code structures such as classes, methods, and
   properties.

   Key capabilities:

   * Detection of inline, block, and documentation comments
   * Association of comments with methods, constructors, properties, classes, structs,
     interfaces, records, enums and namespaces
   * Support for standard C# comment conventions
   * Qualified names such as ``Acme.Gfx.Widget.Draw`` (see :ref:`attachment`)

   .. fault:: Traceability objects are not detected in C# language
      :id: FAULT_CSHARP_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in C#
      :id: FAULT_CSHARP_2

.. feature:: Python Language Support
   :id: FE_PY

   Support for defining traceability objects in Python source code.

   The Python language parser provides comprehensive support for Python's unique comment
   and docstring conventions. It can extract traceability markers from both standard
   comments (``#``) and docstrings (triple-quoted strings), making it ideal for Python's
   documentation-driven development practices.

   Python-specific capabilities:

   * Hash-style comment (``#``) detection
   * Docstring extraction from modules, classes, and functions
   * Proper handling of multi-line comments and docstrings
   * Attachment to functions, classes and methods, through decorators, named as their
     ``__qualname__`` (see :ref:`attachment`)
   * Support for nested class and function definitions
   * Integration with Python's natural documentation patterns

   .. fault:: Traceability objects are not detected in Python language
      :id: FAULT_PY_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in Python
      :id: FAULT_PY_2

.. feature:: YAML Language Support
   :id: FE_YAML

   Support for defining traceability objects in YAML configuration files.

   The YAML language parser provides comprehensive support for YAML's structure
   and comment conventions. It can extract traceability markers from YAML comments
   (``#``) and properly associate them with YAML structures including key-value pairs,
   list items, and nested configurations, making it ideal for documenting configuration
   files, CI/CD pipelines, and infrastructure definitions.

   YAML-specific capabilities:

   * Hash-style comment (``#``) detection
   * Inline comment support with proper structure association
   * Block comment detection and association
   * Scope detection for block mapping pairs and sequence items
   * Support for nested YAML structures
   * Document structure handling with ``---`` separators
   * Accurate association of inline comments with their corresponding structures
   * Flow and block mapping/sequence support

   .. fault:: Traceability objects are not detected in YAML language
      :id: FAULT_YAML_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in YAML
      :id: FAULT_YAML_2

.. feature:: Rust Language Support
   :id: FE_RUST

   Support for defining traceability objects in Rust source code.

   The Rust language parser leverages tree-sitter to accurately identify and extract
   comments from Rust source files, including single-line (``//``, ``///``) and multi-line
   (``/* */``) comment styles. This ensures that traceability markers are correctly
   associated with the appropriate code structures such as functions, structs, enums,
   and traits.

   Key capabilities:

   * Detection of inline and block comments
   * Association of comments with function and method definitions
   * Support for standard Rust comment conventions
   * Attachment through attributes, inner doc comments (``//!``) documenting their module,
     and names such as ``Widget::new`` and ``<Widget as Shape>::area`` (see :ref:`attachment`)

   .. fault:: Traceability objects are not detected in Rust language
      :id: FAULT_RUST_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in Rust
      :id: FAULT_RUST_2

.. feature:: Go Language Support
   :id: FE_GO

   Support for defining traceability objects in Go source files via one-line comment annotations.

   The Go language parser leverages tree-sitter to accurately identify and extract
   comments from Go source files, including single-line (``//``) and multi-line
   (``/* */``) comment styles. This ensures that traceability markers are correctly
   associated with the appropriate code structures such as functions, methods, types,
   and structs.

   Key capabilities:

   * Detection of inline and block comments
   * Association of comments with functions, methods, types and interface methods
   * Support for standard Go comment conventions
   * Qualified names such as ``Widget.Area`` (see :ref:`attachment`)
   * File extension ``.go`` auto-discovered when ``comment_type = "go"``

   .. fault:: Traceability objects are not detected in Go language
      :id: FAULT_GO_1

   .. fault:: Sphinx-codelinks halucinates traceability objects in Go
      :id: FAULT_GO_2

.. feature:: JSONC Language Support
   :id: FE_JSONC

   Support for defining traceability objects in JSON with Comments (JSONC) files.

   The JSONC parser leverages tree-sitter to identify and extract single-line (``//``)
   and multi-line (``/* */``) comments from JSON data, associating each marker with the
   surrounding data structure such as the key/value pair, array item, or object it
   annotates.

   ``.jsonc`` files are always parsed as JSONC. A ``.json`` file is only treated as JSONC
   when it opens with a comment (e.g. the mode line ``// -*- mode: jsonc -*-``), following
   the `JSONC filename convention <https://jsonc.org/#filename-extension>`_.

   Key capabilities:

   * Detection of inline and leading comments
   * Association of comments with key/value pairs and array items
   * Support for both ``//`` and ``/* */`` comment styles
   * Opt-in handling of ``.json`` files via a leading comment

   .. fault:: Traceability objects are not detected in JSONC
      :id: FAULT_JSONC_1

   .. fault:: Sphinx-codelinks hallucinates traceability objects in JSONC
      :id: FAULT_JSONC_2

.. feature:: Bash Language Support
   :id: FE_BASH

   Support for defining traceability objects in Bash and POSIX-shell scripts.

   The Bash language parser leverages tree-sitter to identify and extract
   single-line (``#``) comments from shell scripts, associating each marker with
   the surrounding function definition it annotates.

   ``.sh``, ``.bash``, ``.zsh``, and ``.ksh`` files are auto-discovered when
   ``comment_type = "bash"``. zsh and ksh share Bash's ``#`` comment syntax and
   are parsed with the same grammar.

   Key capabilities:

   * Hash-style comment (``#``) detection
   * Association of comments with function definitions
   * Support for standard shell comment conventions
   * Shebang lines (``#!/bin/bash``) never produce spurious markers

   .. note::

      Fish shell is not supported. Fish is not POSIX-compatible and no
      ``tree-sitter-fish`` grammar is published on PyPI, so it cannot be wired
      into the Python package.

   .. fault:: Traceability objects are not detected in Bash language
      :id: FAULT_BASH_1

   .. fault:: Sphinx-codelinks hallucinates traceability objects in Bash
      :id: FAULT_BASH_2

.. feature:: PowerShell Language Support
   :id: FE_POWERSHELL

   Support for defining traceability objects in PowerShell scripts, script modules
   and module manifests.

   The PowerShell language parser leverages tree-sitter to identify and extract
   comments from PowerShell source, associating each marker with the function,
   filter, workflow, class, method, constructor, property, enum or Pester block it
   annotates.

   ``.ps1``, ``.psm1`` and ``.psd1`` files are auto-discovered when
   ``comment_type = "powershell"``.

   Key capabilities:

   * Hash-style comment (``#``) detection
   * Block comments (``<# #>``), comment-based help included, with their
     delimiters stripped for one-line markers, need-id references and
     multi-line needs
   * Association of comments with functions, filters and workflows (each a
     ``function``, named without a ``global:``, ``script:``, ``private:`` or
     ``local:`` scope modifier), classes, methods, constructors, properties and
     enums; a DSC ``Configuration`` is a command, and no entity
   * Comment-based help first in a function's body documents that function: a
     marker in it is attached to the function, even when a nested function
     follows
   * Association of comments with Pester's ``Describe``, ``Context`` and ``It``
     blocks, in any letter case and with or without the ``Pester\`` module
     qualifier, a marker trailing a block's line included; other commands are no
     scope. The blocks are known by their command name alone, so a function or an
     alias of the script's own named ``Describe``, ``Context`` or ``It`` is taken
     for Pester's
   * Shebang lines (``#!/usr/bin/env pwsh``) never produce spurious markers
   * A hashtable or array literal at the start of a comment line (``# @{ … }``,
     ``@( … )`` in ``.EXAMPLE`` help) is never a marker: the start sequence
     directly followed by ``{`` or ``(`` opens none, so a title cannot start
     with ``(`` or ``{`` (``# @(Draft) Login, ID_1, impl`` is dropped without a
     warning)
   * A ``#`` line inside a here-string, and a ``#`` that follows an interpolation
     (``$x``, ``$( … )``) in a double-quoted string, is string content, never a
     marker, even where the grammar parses it as a comment; a comment inside a
     subexpression ``$( … )`` of a string is code, and a marker in it counts
   * A UTF-8 byte order mark, as Windows PowerShell 5.1 writes it, does not
     disturb a one-line marker on the first line

   Only UTF-8 files are read: a file saved as UTF-16, as Windows PowerShell 5.1's
   ``Out-File`` and ``New-ModuleManifest`` write it by default, is not UTF-8 and is
   skipped with a ``codelinks.not_text`` warning, as in every language.
   Save such a file as UTF-8 to trace it.

   .. note::

      In a double-quoted string that interpolates (``$x``, ``$( … )``), a ``#``
      that follows an interpolation past whitespace alone, on the line that holds
      the string's closing quote, confuses the ``tree-sitter-powershell`` grammar:
      it reads the rest of that line, the quote included, as a comment, and every
      marker after it in the file is lost (``"one $x`` on one line, ``# two"`` on
      the next). Use a here-string or a single-quoted string for such text.

      The grammar cannot read an attribute before a class or an enum either
      (``[DscResource()]``, ``[Flags()]``): a marker above the attribute binds no
      entity. With the attribute on a line of its own, a marker trailing the
      ``class`` or ``enum`` line binds the class or the enum.

   .. fault:: Traceability objects are not detected in PowerShell
      :id: FAULT_POWERSHELL_1

   .. fault:: Sphinx-codelinks hallucinates traceability objects in PowerShell
      :id: FAULT_POWERSHELL_2

.. feature:: TypeScript Language Support
   :id: FE_TS

   Support for defining traceability objects in TypeScript and JavaScript source
   files via one-line and multi-line comment annotations.

   The TypeScript language parser leverages tree-sitter to identify and extract
   comments from TypeScript and JavaScript sources: single-line (``//``) and block
   (``/* */``) comments, JSX comments (``{/* */}``), and JavaScript's legacy
   ``<!--`` comments. The grammar is chosen per file from its extension: ``.ts``,
   ``.mts`` and ``.cts`` — TypeScript's own module variants — are parsed with the
   TypeScript grammar, since a legacy angle-bracket type assertion (``<string>x``)
   is valid there but is JSX syntax under the TSX grammar. Every other extension
   (``.tsx``, ``.jsx``, ``.js``, ``.mjs``, ``.cjs``) is parsed with the TSX grammar,
   which is safe for plain JavaScript and also reads JSX in ``.tsx`` or ``.js``
   sources.

   Key capabilities:

   * Detection of inline and block comments, a marker sharing its row with a
     block comment's closing ``*/`` included
   * Association of comments with functions, generators, classes (abstract ones
     included), methods, interfaces and their method signatures, type aliases,
     enums and namespaces, through ``export`` and ``declare`` (so the
     ambient declarations of a ``.d.ts`` file bind too)
   * A ``const``/``let``/``var`` declaration, a class field, an assignment such as
     ``module.exports = function () {}`` and an anonymous default export count as
     entities only when they hold a function or a class, seen through ``as``,
     ``satisfies``, ``!``, ``<T>`` and parentheses; any other one between a marker and
     the next entity is code, so the marker belongs to the enclosing class, or the file
     (see :ref:`attachment`)
   * A JSDoc tag line (``@param a text``) under a start sequence JSDoc also uses is a
     ``jsdoc_tag`` warning, never a need
   * File extensions ``.ts``, ``.tsx``, ``.mts``, ``.cts``, ``.js``, ``.jsx``,
     ``.mjs`` and ``.cjs`` auto-discovered when ``comment_type = "ts"``

   .. fault:: Traceability objects are not detected in TypeScript language
      :id: FAULT_TS_1

   .. fault:: Sphinx-codelinks hallucinates traceability objects in TypeScript
      :id: FAULT_TS_2

.. feature:: VHDL Language Support
   :id: FE_VHDL

   Support for defining traceability objects in VHDL source files.

   The VHDL language parser leverages tree-sitter to identify and extract single-line
   (``--``) and VHDL-2008 multi-line (``/* */``) comments, associating each marker with
   the design element it documents.

   Key capabilities:

   * Detection of line and block comments, a comment after code included
   * Association of a marker with the design element next to it: an entity,
     architecture, package, configuration or context; a function or procedure; a type,
     subtype, component, constant, signal, variable, file or alias declaration; a
     generic, port or parameter; a process, block or generate statement, a component
     instantiation, a concurrent signal assignment, assertion or procedure call. A
     trailing marker documents the element ending on its row (the subprogram, not its
     last parameter, after a subprogram declaration), a leading one the element
     that follows it, never one further down; a marker among sequential statements
     documents its process or subprogram
   * The attachment rules every language follows: a marker in the licence banner
     before the first design unit, a blank line after it, is the file's, and so is one
     in a run of ``--!`` lines there that holds ``@file``; a marker after a header's ``is``
     (``function f return t is -- @...``) is trailing on what the header opens
   * Each element named as VHDL's expanded names are written (``counter.rtl.p_main``,
     an architecture under its entity), with the existing kinds where one fits (an
     entity is a ``module``, an architecture an ``impl``, a package a ``namespace``, a
     component an ``interface``, a subprogram a ``function``, a type an ``enum``,
     ``record``, ``class`` or ``type``); a process, a statement or a data element such
     as a port or a signal has no kind, and is named all the same
   * Multi-line needs over runs of ``--``, ``---`` and ``--!`` comments
   * A Doxygen command line (``--! @param clk Clock input, rising edge``) under a start
     sequence Doxygen also uses is a ``doxygen_tag`` warning, never a need; a ``--!!``
     comment is a plain comment
   * File extensions ``.vhd`` and ``.vhdl`` auto-discovered when ``comment_type = "vhdl"``

   .. fault:: Traceability objects are not detected in VHDL
      :id: FAULT_VHDL_1

   .. fault:: Sphinx-codelinks hallucinates traceability objects in VHDL
      :id: FAULT_VHDL_2

.. feature:: Swift Language Support
   :id: FE_SWIFT

   Support for defining traceability objects in Swift source files.

   The Swift language parser leverages tree-sitter to identify and extract line
   (``//``, ``///``) and block (``/* */``, ``/** */``) comments, associating each marker
   with the declaration it documents.

   Key capabilities:

   * Detection of line and block comments, a nested block comment read as one comment, as
     Swift reads it; a ``/*`` inside a string literal is string content, never a marker,
     where a comment inside a string's interpolation (``\( … )``), in its expression or
     beside it, is code, and counts
   * Association of a marker with the declaration next to it: a class, struct, enum,
     actor, extension or protocol; a function (free, local or member), an operator
     function, a protocol requirement, an initializer, ``deinit`` or a subscript; a
     property of a type, stored or computed; a ``typealias``, an ``associatedtype`` or a
     macro. A marker in the accessor of a type's property documents that property;
     variables (a top-level computed ``var`` included), enum cases and closures are no
     entities
   * The attachment rules every language follows, with Swift's shapes: a declaration's
     attributes and modifiers (``@MainActor public final``) are its head, a shebang line
     is no item before a file header, a comment before a body's first statement leads a
     local function, and a marker directly above an ``#if`` line among declarations is
     attached to no entity, with a ``marker_above_conditional`` warning, as swiftc reads
     a documentation comment there
   * ``///`` and ``/** */`` documentation comments (``////``, ``/***`` and ``/**/`` are
     plain ones)
   * Each declaration named by Swift's full name: a callable's base name and argument
     labels (``Widget.greet(name:_:)``, ``init(x:)``, ``subscript(_:)``, ``==(_:_:)``), so
     that overloads that differ by label only are different entities, with the existing
     kinds (an actor is a ``class``, an extension an ``impl`` of the type it extends, a
     protocol an ``interface``, a subscript an ``indexer``)
   * Multi-line needs over runs of ``//`` and ``///`` comments and in block comments
   * A comment line holding an attribute's shape (``// @available(iOS 15, *)``,
     ``/// @Available(Swift, introduced: 6.3)``) under the start sequence ``@`` is a
     ``swift_attribute`` warning, never a need
   * File extension ``.swift`` auto-discovered when ``comment_type = "swift"``

   .. note::

      The ``tree-sitter-swift`` grammar reads three shapes as a syntax error: a block
      comment followed by code on its line at statement level
      (``/* @Title, ID_1, impl */ func f() {}`` at file level or in a function's body), a
      bare regular expression literal with an escaped slash at the end of a line
      (``/a\/b/``), and experimental syntax. Markers in such a file are still extracted,
      but they and the ones around the error may be attached to the wrong entity, or to
      none. Put a block comment on a line of its own, and write such a regular
      expression as ``#/a/b/#``.

      A fourth shape can be silent: a string whose text opens ``/*``
      (``let open = "/*"``) is read as one comment inside the string up to the next
      ``*/``. When that ``*/`` is in another string, there is no syntax error and the code
      between, its markers included, is lost. When it is anywhere else (a ``//``
      comment, say), the string is left open, a syntax error, and the code after the
      ``*/`` is lost too. Write such a string as ``"/" + "*"``, or close the ``/*`` in
      the same string.

   .. fault:: Traceability objects are not detected in Swift
      :id: FAULT_SWIFT_1

   .. fault:: Sphinx-codelinks hallucinates traceability objects in Swift
      :id: FAULT_SWIFT_2

   .. fault:: A Swift marker is attached to the wrong declaration
      :id: FAULT_SWIFT_3

.. feature:: Preprocessor-Aware C/C++ Extraction
   :id: FE_PREPROC

   Extract traceability objects only from the C/C++ preprocessor branches that are
   actually compiled.

   The default tree-sitter parser sees every comment in a file, regardless of conditional
   compilation, so a project using ``#ifdef`` variants yields traceability objects from
   *all* branches — including branches that are never built. The optional libclang engine
   parses each file as a real translation unit, evaluates the preprocessor, and drops
   comments inside the regions the file's own pass through the preprocessor leaves
   inactive. Objects in active branches keep their original line
   numbers, so source links stay accurate without any source transformation.

   Key capabilities:

   * Evaluation of ``#if`` / ``#ifdef`` / ``#else`` regions to determine active branches
   * Per-file compiler flag resolution from a ``compile_commands.json`` compilation database,
     each entry parsed in its ``directory``
   * Sources a unity build compiles by ``#include``, read through the entry that includes them
   * Each file read for the target its build declares (an entry's ``--target``, its
     compiler's name such as ``arm-none-eabi-gcc``, or the ``target`` setting), not for the
     machine the analysis runs on
   * Walk-up discovery of the compilation database from the source file
   * Standalone parsing of headers, which a compilation database never lists, using
     configured ``defines``, ``includes`` and ``std``
   * Opt-in via the :ref:`analyse.preprocessor <preprocessor_config>` configuration table
   * Graceful behavior when the optional ``libclang`` dependency is absent

   See :ref:`preprocessor_engine` for the conceptual overview and header handling.

   .. fault:: Traceability objects in inactive preprocessor branches are extracted
      :id: FAULT_PREPROC_1

   .. fault:: Traceability objects in active preprocessor branches are dropped
      :id: FAULT_PREPROC_2

   .. fault:: Compiler flags are resolved from the wrong compilation database entry
      :id: FAULT_PREPROC_3

      The wrong set of ``-D`` macros makes libclang evaluate the wrong branches as active.

.. feature:: Customized comment styles
   :id: FE_CMT

   Support for different customized comment styles in source code.
   The comment structure can be defined in the configuration file.

   This feature provides flexibility to adapt Sphinx-Codelinks to your project's
   existing coding standards and conventions. Define custom markers, prefixes, and
   delimiters that match your team's documentation practices without requiring code
   changes.

   Configuration options include:

   * Custom marker syntax (e.g., ``@req``, ``#TODO``, ``//!``)
   * Configurable comment prefixes and delimiters
   * Support for language-specific comment conventions
   * Flexible pattern matching for traceability markers
   * Per-project customization via configuration files

   .. fault:: Customized comment styles are not detected in supported languages
      :id: FAULT_CMT

.. feature:: Link code to existing need items
   :id: FE_LNK

   Link code to existing need items without creating new ones, perfect for tracing
   implementations to requirements.

   This feature enables you to establish connections between your source code and
   existing documentation or requirements defined elsewhere in your Sphinx-Needs
   documentation. Instead of creating duplicate need objects, you can simply reference
   existing ones, maintaining a clean and organized traceability structure.

   Linking capabilities:

   * Reference existing requirements, specifications, or test cases by ID
   * Create bidirectional links between code and documentation
   * Avoid duplication of traceability information
   * Support for multiple links from a single code location
   * ID lists read as Doxygen writes them: in brackets, with a ``(short description)``,
     or as a brace alias's arguments (see :ref:`need_id_lists`)
   * Automatic validation of link targets
   * Integration with Sphinx-Needs link visualization

   .. fault:: Linking code to existing need items fails
      :id: FAULT_LNK_1

   .. fault:: Sphinx-codelinks links code to wrong need items
      :id: FAULT_LNK_2

.. feature:: Extract multi-line needs written in comments
   :id: FE_MULTILINE_NEEDS

   Extract needs written across the lines of a comment: an open line
   ``@need[<markup>] <type>: <title>``, ``:key: value`` options, a body in the declared
   markup and a closing ``@endneed`` line, parsed by the analyser before any markup parser
   runs (see :ref:`multiline_needs`).

   This brings a need's full text -- its fields and a body with roles, links and
   formatting -- next to the code it describes, in every supported language.

   Multi-line need extraction:

   * One grammar for every language, the header parsed by the analyser and the body kept
     as written
   * Blocks over runs of line comments (``//``, ``///``, ``//!``, ``--``, ``---``, ``--!``, ``#``) as well as block
     comments and Python docstrings
   * Comment prefixes stripped by the comment's kind, the doxygen ``*`` leader only when
     every line carries one, so ``*emphasis*`` in a body is kept
   * The body's markup declared per block (``rst`` by default, ``md``), recorded as the
     need's ``doctype``
   * A block's lines are not read as one-line needs or ``@need-ids:`` references
   * Malformed blocks reported at their source line
   * One plain JSON record per need in ``codelinks analyse``'s ``marked_content.json``
   * Rendered by the ``src-trace`` directive, the body parsed in its declared markup

   .. fault:: Multi-line needs in comments are not extracted
      :id: FAULT_MULTILINE_NEEDS_1

   .. fault:: Sphinx-codelinks extracts a wrong multi-line need
      :id: FAULT_MULTILINE_NEEDS_2

   .. fault:: An extracted multi-line need's content or fields are malformed
      :id: FAULT_MULTILINE_NEEDS_3

.. feature:: Derive needs from Doxygen comments
   :id: FE_DOXYGEN_NEEDS

   Make needs from the Doxygen comments a project already writes, without running
   Doxygen and without marker comments: one need per documented entity and file, one per
   Doxygen group, and, for C and C++, one per function definition that implements a
   documented declaration. Trace commands such as ``@satisfies REQ_1`` become typed links on
   those needs. The same feature as ubCode's, held to a shared test corpus
   (see :ref:`doxygen_needs`).

   * The ``get_doxygen_needs`` switch and its ``[analyse.doxygen_needs]`` table, with
     ubCode's keys, defaults, rules and messages (:ref:`doxygen_needs_config`)
   * One grammar reads the need IDs of a reference marker and of a trace command: commas,
     whitespace and brackets separate them, a ``(short description)`` is no ID, braces right
     after the command hold an alias's arguments, and a list left open in brackets continues
     on the lines below (:ref:`need_id_lists`)
   * The Doxygen comments of C and C++, C#, Python and VHDL files: which comments form a
     block, a comment split at its section commands (``@file``, ``@defgroup``, …), what each
     documents (an entity, the file or a group; after code on its line, the entity after
     it), the blocks on one entity merged (in sibling branches of one ``#if`` too), their
     commands, title and body converted to reStructuredText with the prose escaped, and the
     warnings about them at their source lines (a comment before code the parser could not
     read among them); a one-line need is no longer read inside a Doxygen comment, need-ID
     references still are
   * Under ``[preprocessor]``, only the Doxygen comments of the branches the preprocessor
     compiles, read from the file as written (:ref:`preprocessor_doxygen`)
   * Groups: the group each comment's ``@ingroup`` or ``@{ … @}`` region names, regions nested,
     member groups (``@name``), plain ``//@{`` comments
   * The needs planned for a whole project at once: types by rule, IDs derived from the names
     without ordinals (told apart by file, parameter types, kind, extension or directory; the
     IDs nothing tells apart reported, not created), titles, contents, links; C and C++
     definitions paired with the documented declarations they implement, by name and
     parameter types
   * The ``src-trace`` directive creates the planned needs of the files it traces, each with
     its URL fields, source page and code location; every file of the project is a
     dependency of its documents, so an edit, a new or a deleted file anywhere in the
     project updates every need and link on the next build; the plan's findings are reported
     once per project; the soft link of a reference marker stays selectable beside the typed
     link (:ref:`doxygen_needs_trace`)

   .. fault:: A valid Doxygen-needs configuration is refused, or an invalid one accepted
      :id: FAULT_DOXYGEN_NEEDS_1

   .. fault:: The IDs after a reference marker or a trace command are read wrongly
      :id: FAULT_DOXYGEN_NEEDS_2

   .. fault:: A Doxygen comment is read as documenting the wrong entity, or a one-line need is read inside one
      :id: FAULT_DOXYGEN_NEEDS_3

   .. fault:: Under ``[preprocessor]``, a Doxygen comment in a branch the preprocessor skips is read, or one in a branch it compiles is not
      :id: FAULT_DOXYGEN_NEEDS_4

   .. fault:: A Doxygen comment is recorded in the wrong group region, or a region that closes nothing or stays open is not warned about
      :id: FAULT_DOXYGEN_NEEDS_5

   .. fault:: A planned need gets the wrong ID, type, title, content or links, a definition pairs with the wrong declaration, or two needs get one ID unreported
      :id: FAULT_DOXYGEN_NEEDS_6

   .. fault:: A planned need is created by a directive that does not trace its file, twice, or not at all
      :id: FAULT_DOXYGEN_NEEDS_7

   .. fault:: After an edit, a new or a deleted file, an incremental build keeps a stale Doxygen need, ID or link
      :id: FAULT_DOXYGEN_NEEDS_8

.. feature:: Analyze marked content via CLI interface
   :id: FE_CLI_ANALYZE

   It shall be possible to analyze marked content via the CLI interface.

   The command-line interface provides powerful tools for analyzing and reporting on
   traceability markers in your codebase without requiring a full Sphinx build. This
   enables quick validation, continuous integration checks, and standalone reporting.

   CLI analysis capabilities:

   * Scan source files for traceability markers
   * Generate reports on found markers and their metadata
   * Validate marker syntax and structure
   * Export analysis results in various formats (JSON, CSV)
   * Integration with CI/CD pipelines
   * Fast iteration during development
   * Batch processing of multiple files or directories

   .. fault:: CLI integration fails silently
      :id: FAULT_CLI_ANALYZE_1

   .. fault:: Sphinx-codelinks halucinates marked content
      :id: FAULT_CLI_ANALYZE_2

   .. fault:: Sphinx-codelinks misses marked content
      :id: FAULT_CLI_ANALYZE_3

.. feature:: Discover the filepaths a specified root directory via CLI interface
   :id: FE_CLI_DISCOVER

   It shall be possible to specify a root directory for the CLI interface.
   All files in and below this directory shall be discovered.

   The discovery feature provides intelligent file system traversal to identify all
   relevant source files within a project structure. This enables bulk operations
   and ensures comprehensive coverage of your codebase.

   Discovery features:

   * Recursive directory traversal from specified root
   * File type filtering based on extensions
   * Respect for ignore patterns (e.g., ``.gitignore``)
   * Detection of binary vs. text files
   * Configurable include/exclude patterns
   * Support for multiple root directories
   * Efficient handling of large codebases

   .. fault:: Specifying a root directory fails
      :id: FAULT_CLI_DISCOVER_1

   .. fault:: Sphinx-codelinks discovers files outside the specified root directory
      :id: FAULT_CLI_DISCOVER_2

      Root directory setting is not respected or ignored

.. feature:: Export marked content to other formats via CLI interface
   :id: FE_CLI_WRITE

   It shall be possible to export marked content to other formats via the CLI interface.

   The export functionality enables transformation of extracted traceability data into
   various output formats for use in external tools, reports, or downstream processing.
   This makes Sphinx-Codelinks a versatile component in your documentation toolchain.

   Export capabilities:

   * JSON format for programmatic processing
   * CSV format for spreadsheet analysis
   * Sphinx-Needs compatible formats
   * Custom format definitions via templates
   * Batch export of multiple analyses
   * Filtering and transformation options
   * Integration with external reporting tools
   * Support for incremental exports

   .. fault:: Exporting marked content fails
      :id: FAULT_CLI_WRITE_1

   .. fault:: Sphinx-codelinks exports wrong content
      :id: FAULT_CLI_WRITE_2

   .. fault:: Exported content is malformed
      :id: FAULT_CLI_WRITE_3
