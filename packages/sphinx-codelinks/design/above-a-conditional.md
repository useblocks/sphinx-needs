# A comment above an `#if` that wraps one declaration, in C and C++

This is the rule, as built, by which a codelinks marker (a one-line need, a multi-line need, a
need-id reference) directly above a preprocessor conditional is attached to the one declaration
the conditional wraps. The shared extraction corpus (`tests/data/extraction/entities.yaml`, the
`rule_c_above_if_*` and `rule_cpp_above_if_*` cases, and the `cpp_above_conditional_*` cases of
`scope.yaml`) holds its examples, and ubCode, which copies that corpus, holds its own output to
them; this document is the prose half of the same contract, and the text a second
implementation is written from.

The rule is the shared attachment's, so every marker follows it the same way, and it is always
on: no configuration key turns it on or off.

## 1. When the rule is read

`associate` (`analyse/utils.py`) places a comment by its rules 1 to 9. Rule 7 places a C or C++
comment, outside every function's body, with no code before it on its row, that stands
**directly above** the line of a preprocessor conditional (only comments, and no blank line,
between the two) on nothing, with a `marker_above_conditional` warning.

This rule is read only there, and only when the line is the `#if`, `#ifdef` or `#ifndef` that
opens a conditional. Where it finds the item the conditional wraps (§2), the comment is placed on
that item (§3) and there is no warning. **Everything it refuses keeps rule 7**: nothing, with
the warning.

So it is not read, and nothing changes, for:

- a comment above `#elif`, `#elifdef`, `#elifndef`, `#else` or `#endif` (rule 7: nothing;
  §6 has the `#endif` and `#else` lines the grammar reads as none);
- a comment with a blank line between it and the line: rule 8, the entity around it, or none.
  This is the way out for a comment that is about the namespace, the class or the section, not
  about the declaration;
- a comment after code on its row (rule 4), or in a function's body (rule 8);
- any language but C and C++ (Swift's `#if` keeps rule 7).

A **member comment** (its text opens with `///<`, `//!<`, `/**<` or `/*!<`) alone on its row is
refused: it is written for a member before it, not for what follows.

## 2. The item a conditional wraps

The conditional is the very next thing after the comment and the comments directly joined to it: a
`preproc_if` or a `preproc_ifdef` node, and a sibling of the comment. Nothing is stepped over to
reach it, a token the tree gives no name included: a stray `#endif` or `#else`, which the grammar
can leave as a bare token in an `ERROR` node, is the next thing, so the comment is above no `#if`
(rule 7: nothing, with the warning), whatever conditional comes after that line. Its **arms** are
the node itself, then each `alternative` in turn (`preproc_elif`, `preproc_elifdef`,
`preproc_else`).

An arm's **directive line** runs from its keyword to the end of its `condition` or `name`,
carried over rows by a `\` or by a comment on it. An arm's **items** are its named children that
end on a row below that line, but comments and the next arm.

The conditional wraps its first arm's item when all of these hold:

1. The first arm has **exactly one item**.
2. That item holds **no parse error** (no `ERROR` and no missing token anywhere in it).
   A prototype with one macro after its parameters counts as one item without error (§2.1).
3. The first directive line does not name **`__cplusplus`** (as a whole identifier, comments left
   out).
4. Every item of every **other arm declares the first item's name** (§4). An arm holding only
   comments, or nothing, is no obstacle.
5. The conditional is not written as an **include guard**: `#ifndef X`, whose item is an
   object-like `#define` of that same `X` with no value (a comment is no value), and no other arm.
   A flag's default written so is refused too, since nothing tells the two apart.
   `#define X 0` is a value, so that default is not refused.
6. The item is something a comment can document (§3): an entity, a data entity or a member. So
   any directive but `#define` (a nested `#if`, an `#include`, a `#pragma`), a statement, a
   macro call, a forward declaration (`struct S;`), a friend class and an `extern "C" { … }`
   block are refused.

Which arm a build compiles, and what a condition evaluates to, are never read.

### 2.1 A prototype with one macro after its parameters

A **function prototype whose only unread part is one bare identifier between its parameters and
the `;`** counts as one item without error, in every arm: `void f(int a) EXPORT;`. The identifier
is a macro the grammar does not know. It stands on the row the prototype before it ends on, or
on the next row. Its spelling does not count; its length does only where the grammar then reads
something else (§6).

It is read on the tree, the item first read through `template <…>`, `extern "C"` and `friend`:

- the node is a `declaration` or a `field_declaration` that declares one function: one
  declarator, no function pointer, no `typedef`, no body, and no trailing return type;
- it holds exactly one fault, an `ERROR` node or a missing token, which is one of
  - the missing `;` that ends it, where the arm's **next item** is a bare identifier and its `;`: an
    `expression_statement` of one `identifier`, or, in a class body, a `field_declaration` of one
    `type_identifier`. The two nodes are then one item;
  - an `ERROR` node that holds one `identifier` and nothing else, after the parameters: after the
    whole declarator, or in the function's own declarator before a `const`, an `override` or an
    attribute;
- nothing follows the declarator but that fault, an `asm` name, a pure virtual function's `= 0`
  (only with the `ERROR` node) and the `;`. Any other value, or a bit-field's width, belongs to
  another member, whose name the grammar put in the error;
- the identifier starts on the row of the last thing before it but comments (the parameters, or
  a `const`, an attribute or an `asm` name after them), or on the next row, and every comment
  between the two starts on that first row. After a blank line, or with a comment of its own, a
  bare `OTHER;` is a statement after a forgotten `;`.

So these stay refused: two such prototypes, or a second declaration after one (condition 1); two
macros or more, one of them before the return type (`STATIC void f(void) EXPORT;`) included; a
macro with arguments (`f(int a) ATTR(1);`), and a call on the next row after a forgotten `;`; a
variable, a function pointer or a `typedef` with a macro; a definition with one; a macro in a
parameter; a macro before the parameters; a forgotten `;` before another declaration; a bare
identifier after a blank line or with a comment of its own; any macro beside a trailing return
type (`auto f(int a) -> int EXPORT;`, `auto f(int a) EXPORT -> int;`); and, by condition 4,
another name in another arm. A friend's prototype counts as one item, but is no entity where it
holds an error (condition 6).

All of this is about an item that holds a parse error. After a type such as `unsigned`, `long`,
`short` or `signed`, the grammar can read one macro, or the next declaration after a forgotten
`;`, as a part of the type, with no error: `auto f(int a) -> unsigned EXPORT;`,
`-> unsigned EXPORT override;`, or `-> unsigned` with `unsigned total;` on the next row. Such an
item meets condition 2 by itself, so it is placed, as it is without this exception.

The exception is read only here. A comment above such a prototype with no conditional between
them is placed as it was.

## 3. The placement

The comment is placed on the item as if the directive line were not there:

- on the **entity** the item is, or wraps (`template <…>`, `extern "C"`, `friend`), as by rule 6;
- else on the **data entity** the item is (`design/data-entities.md`): a macro, a typedef or
  alias, a variable, a type nested in a class;
- else, the item being a **member** (a data member, a member alias, an enumerator), on the
  entity around the comment (`enclosing`), as a marker directly above a member is.

The mechanism is `doc_comment` for a documentation comment, else `leading`; `enclosing` for a
member. The record is the one a comment inside the arm would give.

## 4. The name an item declares

Two arms are compared by the names their items write, comments left out and whitespace squeezed,
whatever the kinds and the signatures: `void f(int);` and `#define f(x)` declare the same name.
The item is first read through `template <…>`, `extern "C"` and `friend`; then its name is

- the `name` field of a macro, an alias, an enumerator, a namespace, a class, struct, union or
  enum (a forward declaration's too);
- a function's: what its function declarator declares, a written qualifier included
  (`V::f` is not `W::f`), or `operator` and the target type of a conversion operator;
- a typedef's or a variable's: the declared name of its first declarator
  (`design/data-entities.md` §4).

An item with no such name (a statement, a directive other than `#define`, a function a macro
defines, `TEST(Suite, Name) {}`) declares no name, so an arm that holds one refuses, and so
does a first item with none once another arm holds an item.

## 5. The libclang engine

Under `[preprocessor]` the libclang engine attaches no marker to any entity (its comments have no
tree-sitter node), so the rule has nothing to do there and no warning is given, as before
(`rule_cpp_above_if_under_libclang`).

## 6. Known limits: what the grammar cannot read

Condition 2 refuses a parse error, with the one exception of §2.1. How the grammar recovers from
a macro it does not know after a prototype's parameters depends on the length of the text:

| Shape | What the grammar gives | Example |
|---|---|---|
| a | the function's declaration with a missing `;`, then the macro as a statement (in a class body, as a member with a type and no name): two nodes | `void f(int a, char b) PRIVILEGED_FUNCTION;` |
| b | the function's declaration with an error node around the macro: one node | `void f(int a) EXPORT;` |
| c | a declaration of **the macro**, with `f(…)` in an error node: one node | `void f( void ) PRIVILEGED_FUNCTION;` |

§2.1 covers a and b. Shape c stays refused: the grammar gives no declaration of `f`, and the
same comment directly above the prototype, with no `#if`, is on nothing too
(`rule_c_above_if_macro_read_as_the_name_refused`). It is what the grammar gives where the
function's name and parameters (`f( void )`) take at most ten characters and the macro's name is
longer than they are.

The length of the macro's name counts too where a word follows it. Up to nine characters,
`void f(int a, int b) EXPORT override;` is read; with a longer name the grammar reads a second
declaration (`WARN_UNUSED override;`), so it is refused. The same holds for `final` and
`noexcept`, and in a class body for `const` (up to ten). At file level `const` is read after a
name of any length.

Refused as well, though the same comment is attached to the function with no `#if`:

- in a class body, a macro before or after an `__attribute__((…))` or an `asm` name, whatever
  its length. At file level they are read, but for a macro of more than ten characters before an
  `asm` name;
- a macro of more than one character after a pure virtual function's `= 0`
  (`virtual void f(int a) = 0 EXPORT;`), and any on a pure virtual destructor
  (`virtual ~K() EXPORT = 0;`, `virtual ~K() = 0 EXPORT;`). `virtual void f(int a) EXPORT = 0;`
  is read; with a longer macro the grammar can read a member of the macro's name, refused here,
  and the comment is on the class with no `#if`.

At file level, `T *f() EXPORT;` (a type name, a `*`, `**` or `&`, no parameters) is on nothing
with and without the `#if`, whatever the lengths. In a class body it is read within the
ten-character limit above.

FreeRTOS writes its API so (`… PRIVILEGED_FUNCTION;`): §2.1 places 28 of its documentation
comments, all of shape a.

A comment is refused too, whatever the conditional wraps, when the condition is one the grammar
cannot read, as `__has_include(<x.h>)` is. The line is then no conditional to the grammar. (It recovers
some conditions that hold one, `__has_include(<x.h>) || defined(A) && F(1, 2)`; those are read as any other.)

A comment above an `#endif` or `#else` (or an `#elif`) that closes no conditional in the tree is not
always above a conditional's line. Where the grammar reads that line as a directive of its own (a
`preproc_call`), rule 7 is not read: rule 8 holds, with **no warning**, and the comment is on the
entity around it, or on nothing at file level. Two examples, the second in valid source, where a
conditional splits a block:

- `class K {`, the comment, `#endif`, `# if A`, `void f(int a) {}`, `#endif A`, `};`: on `K`;
- `#ifdef __cplusplus`, `extern "C" {`, the comment, `#endif`: on nothing.

Where the grammar leaves the line as a bare token instead (§2), rule 7 holds, with the warning,
unless rule 6 finds an entity right after that token. Rule 6 is read first and steps over the token,
as in `}`, the comment, `#endif`, `enum E {`, `}` (its `;` forgotten): on `E`, with no warning.

## 7. Choices

Where the design this implements (its §3.7, "Across a conditional") left a choice:

| Question | Taken | Alternative |
|---|---|---|
| What finds the arms and their items | The syntax tree's conditional nodes, which the attachment already walks. A conditional the grammar cannot read as one (its arms split a declaration) wraps nothing | A lexer of directive lines, needed where the text is read without its tree |
| A word too many on a directive line (`#ifdef A words`, `#else words`) | The grammar reads it into the declaration on the next row, which is then an item, with a parse error: refused in the first arm, compared by its name in another | Reading the line with a lexer, which drops the words |
| A conditional with no `#endif` | Read as the grammar recovers it: one item is still one item | Refusing it |
| An item that is a declaration but no entity (`struct S;`, `friend class C;`) | Refused, with the warning | As with no `#if`: the marker silently on the namespace or class around it |
| A member | On the class, struct, union or enum around it, with no warning | Refused, with the warning |
| `#if !defined(X)` around `#define X` with no value | Placed: the clause names `#ifndef` | Refused as a guard |
| `#ifndef X` around `#define Y`, or around `#define X()` | Placed: neither guards the file | Refused |
| Whose condition may not name `__cplusplus` | The opening line's | Every arm's |
| What the bare identifier of §2.1 must be | The tree's shape: one identifier, and nothing else unread | Its spelling (capitals) or its length |
| `… )` with its `;` forgotten, then a bare `OTHER;` on the next row | Placed on the prototype: the two cannot be told from a macro on its own row | Asking the identifier to start on the row the parameters end on |
| The same after a blank line, or with a comment of its own | Refused: it stands apart from the prototype | Reading it as the macro, wherever it stands |
| The row the identifier is held to | The one of the last thing before it: `const` may be on a row between | The one the parameters end on |
| `… )` with its `;` forgotten, then `const x;` or `volatile x;` (an implicit `int`), or in a class `count = 0;`, on the next row | Placed: the grammar's tree is that of `EXPORT const` and `EXPORT = 0`. As the row is counted from `const`, `const x;` is placed on a later row too, after a blank line or a comment of its own | Refusing `const` and `= 0` after a macro |
| A macro and a trailing return type | Refused: the grammar reads what follows into the type (the first of two macros, the next declaration after a forgotten `;`), and one identifier is left of more | Placed where one identifier is left |
| A macro with arguments after the parameters | Refused: `REGISTER(1);` after a forgotten `;` reads the same | Counting a call as the identifier |
| A macro before `= 0`, `const`, `override` or an attribute | Placed where the grammar still reads the function (§6 has where it does not): it is between the parameters and the `;` | Only directly before the `;` |
| A definition with a macro before its body | Refused: the exception is a prototype's | Counting it too |
| A function pointer or a `typedef` with a macro in another arm, the first arm's without | Refused where the grammar gives two nodes: the exception is a prototype's | Counting them as one item there |
| Several declarators, the last with a macro (`void f(int a), g(int b) EXPORT;`) | Refused: not one prototype | Placed on the first, as without the macro |
| A parse error in another arm | Only the item's own name counts there | Refused |
| Several declarators (`int a, b;`) | Compared by the first, as the data entity is named | Comparing the whole list |
| "Declares the same name" | The name as written, qualifier included, across kinds | The kind or the signature too |
| Is a member comment judged on the run's first comment, or on the comment itself | The comment itself: a marker is placed comment by comment | The first of its run |
| A stray `;` in the arm | An item where the grammar gives it a node (outside a class), so refused | Passing it over |
| Blank lines, and comments, inside the arm above the item | Passed over, as rule 6 passes them | Counting them as the escape |
