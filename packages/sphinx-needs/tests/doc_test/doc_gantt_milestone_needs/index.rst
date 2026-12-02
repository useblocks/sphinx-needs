TEST DOCUMENT needgantt milestone_filter reads needs
====================================================

.. story:: Start
   :id: REQ_A
   :duration: 2

.. story:: Message
   :id: REQ_B
   :links: REQ_A

.. story:: Sender
   :id: REQ_C
   :duration: 2
   :links: REQ_B

.. needgantt:: gantt
   :filter: type == "story"
   :milestone_filter: len(needs) > 1 and id == "REQ_B"
