# Data entities in C and C++: where a marker above a macro, a typedef or a variable goes

This is the rule, as built, by which a codelinks marker (a one-line need, a multi-line need, a
need-id reference) in a C or C++ file is attached to a **data entity**: a macro, a `typedef` or
`using` alias, a variable outside every function body, or a type nested in a class.
The shared extraction corpus (`tests/data/extraction/entities.yaml`, the `rule_c_data_*` and
`rule_cpp_data_*` cases) holds its examples, and ubCode, which copies that corpus, holds its own
output to them; this document is the prose half of the same contract, and the text a second
implementation is written from.

The rule is the shared entity layer's, so every marker reads it the same way, and it is always
on: no configuration key turns it on or off.

## 1. When the rule is read

`associate` (`analyse/utils.py`) places a comment by its rules 1 to 8. In a C or C++ file
(`comment_type = "cpp"`), the data step (rule 9) is read only when that placement left the
comment:

- on no entity by rule 8 (no entity around it), or
- on the entity around it, mechanism `enclosing` (rule 4's or rule 8's fallback).

It is **not** read when the placement:

- attached the comment by any other mechanism (`doc_comment`, `leading`, `trailing`): a marker
  above a function, a class, a namespace, a friend, … stays exactly where it was;
- placed it on the file by the file-header rule (rule 5);
- placed it on nothing by the above-a-conditional rule (rule 7), which keeps its warning
  (above a conditional that wraps one declaration, rule 7 places the comment itself, on a data
  entity too: `design/above-a-conditional.md`).

So the rule never moves a marker away from an entity it was attached to by position; it only
names a data entity where the comment had none, or had only the entity around it.

## 2. The item

There is no item when the comment lies inside a function's body (an ancestor
`compound_statement`, a lambda's included).

- A **trailing** comment (code before it on its first row, rule 4) reads the definition it ends
  when its parent is a `preproc_def` or `preproc_function_def` (`#define W 4 /* … */`), else its
  previous named sibling, comments passed over, when that ends on the comment's first row (a
  node that ends at column 0 of a row ends on the row before).
- **Any other** comment reads its next named sibling, comments and `attribute_declaration`
  passed over (blank lines are no nodes, so they are passed over too, as rule 6 passes them).

The **owner**, computed on the item as found: its parent, passing over `preproc_if`,
`preproc_ifdef`, `preproc_elif`, `preproc_elifdef` and `preproc_else`; when that parent is a
`field_declaration_list` or an `enumerator_list`, the item is **in a body**.

**Unwrapping**, at most 4 steps: a `template_declaration` becomes its last named child that is
no comment; a `linkage_specification` becomes its `body` field (none: no target).
An item that then holds a parse error is no target.

## 3. Classification, by node type

| Node type | Data entity |
|---|---|
| `preproc_def`, `preproc_function_def` | kind `macro`, named by its `name` field; never a member |
| `enumerator` | in a body, a member; otherwise no target |
| `type_definition` | named by the declared name (§4) of its first `declarator`; kind `typedef`, except that outside a body, with a `type` that is a class, struct, union or enum specifier with a `body`, and a first declarator that is itself a `type_identifier`, the kind is the specifier's (`class`, `struct`, `union`, `enum`); in a body, a member |
| `alias_declaration` | kind `typedef`, named by its `name` field; in a body, a member |
| `declaration`, `field_declaration` | one that declares a function (the entity layer's own rule, `_cpp_declares_function`) is no target, and so is a `declaration` whose declarator chain reaches, through function, array, parenthesized, pointer, reference and attributed declarators, a `function_declarator` whose own declarator is a name: a function whose return type is written around its name, a pointer or reference to a function or to an array (`int (*get_handler(int))(int);`, `signal`'s prototype, `int (&get_rf(int))(int);`, `int (*get_arr(int))[4];`), which the entity layer does not take for a function, so its marker stays where rules 1 to 8 left it (a variable holding a function pointer, `int (*callback)(int);`, an array of them and a pointer to an array, `static int (*pa)[4];`, stay variables); a `field_declaration` with no `declarator` whose `type` is a specifier with a `body` and a `name` is a data entity whose node is that specifier, of its kind, named by its `name` (a type nested in a class), never a member; otherwise kind `variable`, named by the declared name of its first `declarator`; in a body, a member |
| anything else | no target |

**A member is no entity.** When the target is a member (a data member, a static data member, a
member alias or typedef, an enumerator), the comment stays where rules 1 to 8 left it: on the
class, struct, union or enum around it, as before.

## 4. Declared name

Start at the declarator and repeat at most 16 times: a `qualified_identifier` whose last part
(its `name` field, followed through nested qualified names) is a `pointer_type_declarator` is a
pointer to member (`int P::*pm`, `int (P::*pf)(int)`), and the walk goes on from that
declarator; otherwise an `identifier`, `field_identifier`, `type_identifier` or
`qualified_identifier` is the name; else go to its `declarator` field; else to its first named
child whose type is one of those four or ends in `declarator`; with none, there is no name and
no target.

So `int (*callback)(int);` is `callback`, `const float gains[] = {…};` is `gains`,
`int P::*pm = &P::a;` is `pm`, `int left, right;` is `left` (the first declarator), and
`auto [first, second] = p;` is `first` (the first name of the binding).

## 5. The record

The comment is attached to the data entity's node. Its `scope`:

- `kind`: the node's type (`preproc_def`, `type_definition`, `declaration`, `struct_specifier`, …);
  a template's or an `extern "C"`'s inner node, so the template header and the `extern "C"` are
  outside it, as for a function;
- `start`: the node's first row + 1; `end`: the last row holding a character of the node + 1
  (a macro's node holds its line feed, so it ends on the row before: `last_row` in
  `analyse/entity.py`, which a reference record's `scope_rows` reads too, and the record's
  `tagged_scope` text ends on that row, without the line feed);
- `entity_kind`: the kind of §3;
- `mechanism`: `doc_comment` for a documentation comment (`///`, `//!`, `/** */`, `/*! */`),
  else `trailing` for a trailing comment and `leading` for any other;
- the name:
  - a **macro** is named by its name alone, `semantic` `[{kind: macro, name}]`: no namespace
    around it and no in-file namespace macro is added, since the preprocessor has no scopes;
  - **any other** data entity is named as its declaration writes it, inside its namespaces and
    classes: its own name is its name node's text from the file as written, every comment in it
    replaced by one space and whitespace squeezed, spelled as a function's name is, so a written
    qualifier loses the template arguments that are its template header's own parameters, as an
    out-of-line method's does (`template <typename T> int V<T>::t = 0;` is `V::t`, as
    `template <typename T> void V<T>::f() {}` is `V::f`; `W<int>::t` keeps its argument). It is
    qualified by the containers a function gets: namespaces, an inline namespace left out (as
    functions are named: `namespace a { inline namespace v1 { int deep; } }` is `a::deep`, where
    clang says `a::v1::deep`), then classes, structs and unions, joined by `::`.
    Its `semantic` is the containers' parts, then the own
    name split at its top-level `::`, each qualifier a `scope`, the last part of the data
    entity's kind (`int W::total = 0;` is `W::total`: `scope W`, `variable total`). The file's
    in-file namespace macros then apply, by the name node's end, as for any entity.

## 6. What is not a data entity

- anything in a function's body (a local, a static local, a structured binding in a body);
- a member of a class, struct, union or enum, and an enumerator (§3);
- a forward declaration with no declarator (`struct S;`), a friend declaration, a function
  prototype (which already is an entity), a declaration holding a parse error.

## 7. Open naming questions

Two names follow from the rule as written but are not clang's. They are pinned by
`rule_c_data_open_naming_questions` (truth `fallback`), and this slice does not change them:

- `typedef struct P { int x; } P_t;` is `struct P_t`: a tagged struct in a typedef could be named
  by its tag (clang has `STRUCT_DECL P` and `TYPEDEF_DECL P_t`);
- `struct R { int a; } rv;` is `variable rv`: a struct defined with a variable could take the
  comment (clang gives a documentation comment there to `STRUCT_DECL R`).

## 8. The libclang engine

Under `[preprocessor]` the libclang engine attaches no marker to any entity (its comments have
no tree-sitter node): a marker's `scope` is `null` there for a function as for a variable.
This rule does not change that.

## 9. Relation to the Doxygen needs design

The rule is the marker half of the data step of the Doxygen needs design (its §3.8.1 to §3.8.5),
with three adaptations, since a marker comment is not a Doxygen block:

1. "the placement leaves the block on no accepted entity" reads, for a marker, "on no entity, or
   on the entity around it (`enclosing`)" (§1);
2. a Doxygen member block (`///<`) reads the item before it; a marker does so when it trails code
   on its row (§2);
3. the mechanism is the marker's own (`doc_comment`, `leading` or `trailing`), not always
   `doc_comment` (§5).
