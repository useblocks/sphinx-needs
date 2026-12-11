# Nested needs (MyST)

Case 5: two children, text before, between and after, in MyST.

````{req} Parent five
:id: M5_A_PARENT
:status: open

Text BEFORE the children (MyST).

```{spec} Child five one
:id: M5_B_CHILD1
:status: child_m5_1
:tags: tag_m5_1
:links: T0_TARGET

Child five one text with *emphasis*.
```

Text BETWEEN the children (MyST).

```{spec} Child five two
:id: M5_C_CHILD2
:status: child_m5_2
:tags: tag_m5_2

Child five two text.
```

Text AFTER the children (MyST).
````
