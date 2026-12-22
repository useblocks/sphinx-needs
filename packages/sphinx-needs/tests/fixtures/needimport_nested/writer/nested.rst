Nested needs (reStructuredText)
===============================

Case 1: the child's id sorts AFTER its parent's.

.. req:: Parent one
   :id: S1_A_PARENT
   :status: open

   Parent one text before.

   .. spec:: Child one (after)
      :id: S1_B_CHILD
      :status: child_s1
      :tags: tag_s1
      :links: T0_TARGET

      Child one text.

Case 2: the child's id sorts BEFORE its parent's.

.. req:: Parent two
   :id: S2_B_PARENT
   :status: open

   Parent two text before.

   .. spec:: Child two (before)
      :id: S2_A_CHILD
      :status: child_s2
      :tags: tag_s2
      :links: T0_TARGET

      Child two text.

Case 3: three levels.

.. req:: Grandparent three
   :id: S3_A_GRANDPARENT
   :status: open

   Grandparent text.

   .. spec:: Child three
      :id: S3_B_CHILD
      :status: child_s3
      :tags: tag_s3

      Child three text.

      .. impl:: Grandchild three
         :id: S3_C_GRANDCHILD
         :status: grandchild_s3
         :tags: tag_s3g
         :links: T0_TARGET

         Grandchild three text.

Case 4: two children, text before, between and after.

.. req:: Parent four
   :id: S4_A_PARENT
   :status: open

   Text BEFORE the children.

   .. spec:: Child four one
      :id: S4_B_CHILD1
      :status: child_s4_1
      :tags: tag_s4_1
      :links: T0_TARGET

      Child four one text.

   Text BETWEEN the children.

   .. spec:: Child four two
      :id: S4_C_CHILD2
      :status: child_s4_2
      :tags: tag_s4_2

      Child four two text.

   Text AFTER the children.

Case 6: a child with no ``:id:`` (auto id).

.. req:: Parent six
   :id: S6_A_PARENT
   :status: open

   Parent six text.

   .. spec:: Child six without id
      :status: child_s6
      :tags: tag_s6

      Child six text.
