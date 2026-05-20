# Billing KB Exhaustive Question Bank

Use these questions for retrieval QA, answer-quality checks, and golden-set expansion.

## Customer And Hierarchy

1. What is the difference between a customer record, billing customer, and end customer in this platform?
2. Which customer fields are mandatory at creation time, and which become mandatory only for invoicing?
3. What validations run before a customer is marked active?
4. Can two nodes in the same hierarchy have billing customer enabled at the same time? If yes, in which scenarios?
5. What hierarchy patterns are supported (single-level, multi-level, branch billing)?
6. How does hierarchy inheritance impact plan assignment and charge evaluation?
7. If parent and child both have billing attributes configured, which values take precedence?
8. What happens to active charges when a customer is moved under a different parent node?
9. Can historical hierarchy changes be applied retroactively to past billing periods?
10. How does hierarchy affect invoice grouping and invoice ownership?
11. What are the common hierarchy configuration mistakes that lead to orphaned charges?
12. How does disabling a customer impact pending, approved, and invoiced charges?
13. What is the behavior when a customer is merged with another customer?
14. What validations prevent duplicate customer creation?
15. Which reports help audit hierarchy correctness before billing run?

## Item Master

16. What is an item master, and why is it required before creating charges?
17. Which item master fields are required for tax, GL mapping, and invoice display?
18. How is item master versioning handled when attributes change mid-cycle?
19. What happens if an item master referenced by an active charge is deactivated?
20. Can one item master be reused across multiple plans and customer segments safely?
21. How do item categories influence invoice grouping and reporting?
22. How should item master data be updated when ERP mappings change?
23. What are best practices for item naming to avoid downstream reconciliation issues?
24. What validation errors are returned for invalid item master setup?
25. How can we detect stale or unused item masters?

## Plans, Contracts, And Lifecycle

26. What is the difference between a plan template and a customer contract instance?
27. Which plan fields control billing cadence, effective dates, and expiry behavior?
28. Can a charge have expiry beyond the plan expiry? If allowed, how is billing handled?
29. What happens to recurring charges when a plan is paused or terminated?
30. How do plan amendments affect already-approved but not yet invoiced charges?
31. What is the expected lifecycle of a plan from draft to active to closed?
32. Can multiple active plans coexist for one billing customer, and how are conflicts resolved?
33. How do grace periods and proration rules interact during mid-cycle plan changes?
34. What controls whether historical transactions are re-rated after plan updates?
35. Which plan changes require approval and which are auto-applied?

## Charges And Charge Lifecycle

36. What is the complete lifecycle of a charge from creation to ERP sync?
37. Under what exact conditions does a charge move to pending state?
38. What is the difference between pending, approved, rejected, invoiced, expired, and orphaned states?
39. What happens when a charge expires before invoice generation?
40. Can expired charges be reactivated, and what audit trail is preserved?
41. What validations are performed at charge creation versus approval time?
42. What happens if source transactions are corrected after charge approval?
43. How are manual charges distinguished from system-generated charges?
44. How are internal charges configured and excluded from customer-facing invoices?
45. What are composite charges, and what is the lifecycle of a composite charge?
46. How are dependencies handled when a child component of a composite charge fails validation?
47. What happens to linked charges when one linked charge is cancelled?
48. Which fields are immutable after charge approval?
49. What actions cause charge recalculation, and what actions do not?
50. How can charge-level audit history be queried for investigation?

## Calculations And Pricing

51. How is unit amount pricing calculated from transaction quantities?
52. How is tiered pricing calculated when usage spans multiple slabs?
53. How are boundary conditions handled at tier edges?
54. How does rounding work at line-item level versus invoice-total level?
55. What precedence applies when both fixed fee and usage fee exist in one charge model?
56. How are taxes, discounts, and surcharges applied in the calculation sequence?
57. How are minimum and maximum charge caps enforced?
58. How are negative quantities or reversals treated in pricing logic?
59. What happens when price configuration changes mid-billing-cycle?
60. How do currency conversion and FX rates influence final charge amounts?
61. Which reports expose the full pricing breakdown for reconciliation?
62. How do we troubleshoot invoice amount mismatch due to calculation differences?

## Tiering, MMC, Grouping, Ungrouping

63. What tiering models are supported (volume, graduated, slab-wise, threshold)?
64. How does MMC (minimum monthly commitment) apply when usage is below commitment?
65. How is MMC grouped across products, customers, or charge families?
66. What is the difference between MMC grouping and non-grouped MMC enforcement?
67. How does ungrouping impact previously accumulated MMC balances?
68. How are credits applied when grouped MMC over-collects in earlier periods?
69. Can grouped and ungrouped charges coexist in one plan safely?
70. What are the edge cases when customers move between MMC groups mid-cycle?
71. How do we validate that MMC calculations are audit-compliant?
72. How should failed MMC calculations be investigated in troubleshooting?

## Conditions, Operators, And Rules

73. What condition operators are supported for charge eligibility?
74. Which operators are valid for numeric, string, date, and boolean fields?
75. How are AND/OR condition groups evaluated and short-circuited?
76. Can nested condition groups be used, and are there depth limits?
77. How are null or missing fields treated in condition evaluation?
78. What is the default behavior when condition expression is invalid?
79. How can we test charge conditions before publishing to production?
80. Which validation states indicate condition misconfiguration?
81. How are effective dates applied to condition logic revisions?
82. Can one condition set be reused across multiple charges?

## Transactions And Uploads

83. What file schema is required for transaction upload?
84. What does `header_validation_failed` mean and how is it fixed?
85. What are the most common row-level validation failures during upload?
86. How does duplicate transaction detection work?
87. Can corrected files be re-uploaded with same reference ID?
88. What happens if late transactions arrive after invoice cut-off?
89. How are rejected rows surfaced for operational action?
90. What is the reconciliation flow between source system totals and accepted transactions?
91. How do partial upload successes impact downstream charge creation?
92. Which states indicate upload accepted but charge generation still blocked?

## Approvals, Invoiceing, And Status Flow

93. What should an approver verify before approving a charge?
94. What does `pending_invoice_approval` indicate in the lifecycle?
95. What happens when invoice approval is rejected?
96. Can approved charges be edited before invoice generation?
97. What happens when a charge is invoiced? Which fields and states are locked?
98. How do invoice cut-off rules determine included versus deferred charges?
99. How is invoice regeneration handled after corrections?
100. What controls whether a charge appears on customer-facing invoice lines?
101. How can we configure fields that must appear on invoice output?
102. Which invoice field configuration mistakes cause Oracle sync issues?

## Credit Notes And Retrospective Edits

103. What is the end-to-end flow for creating a credit note?
104. When should we use a credit note versus retrospective rebill?
105. How do retrospective edits impact already-posted invoices?
106. How are credit note approvals governed and audited?
107. Can credit notes be partially applied across multiple open invoices?
108. What happens if retrospective edits conflict with closed financial periods?
109. How are FX differences handled during credit note generation?
110. Which reports should Finance use to verify correction completeness?

## Oracle ERP Sync And Integrations

111. What are the prerequisites before invoice sync to Oracle is attempted?
112. Why does Oracle sync fail, and how should failures be triaged?
113. How are retry policies configured for transient sync failures?
114. What data mappings are mandatory for successful ERP posting?
115. How are sync acknowledgements tracked back to invoice records?
116. How do we reconcile platform invoice totals with Oracle posted entries?
117. What rollback or compensation happens if sync partially succeeds?
118. Which logs and dashboards are most useful for Oracle sync debugging?

## Admin, Access, And Governance

119. Which roles can create, approve, reject, and sync billing entities?
120. How should segregation-of-duties be enforced for SOX compliance?
121. Which configuration changes should require dual approval?
122. How can admin configure invoice grouping rules safely?
123. How is FX configuration managed and versioned?
124. What audit events are captured for critical billing actions?
125. Which reports provide evidence for monthly financial close controls?
126. How do we detect and remediate excessive privileged access?

## Troubleshooting Deep-Dive

127. Why is a charge pending even though transactions are present?
128. Why is a charge orphaned and how do we reattach it correctly?
129. Why is invoice total different from expected calculation?
130. Why did a transaction upload pass file checks but fail charge creation?
131. Why is invoice generation skipped for an apparently active customer?
132. Why are expected charges missing from invoice preview?
133. What causes duplicate billing lines and how are they prevented?
134. What are root-cause patterns behind repeated approval bottlenecks?
135. How should one perform RCA for month-end billing delays?
136. What is the incident playbook for blocking billing run issues?

## Scenario And Edge-Case Questions

137. What happens when customer hierarchy changes one day before invoice cut-off?
138. What happens when plan expiry occurs mid-cycle with unbilled pending charges?
139. What happens when an internal charge accidentally becomes customer-visible?
140. What happens when a composite charge has mixed currencies?
141. What happens when tier definitions overlap or leave gaps?
142. What happens when MMC group membership changes after partial invoicing?
143. What happens when a retrospective edit touches a previously credited invoice?
144. What happens when Oracle is down during end-of-month sync?
145. What happens when approver rejects a charge after invoice draft was generated?
146. What happens when invoice field configuration is changed after approval but before sync?

## Suggested Golden-Set Expansion Candidates

147. Explain exactly when a charge enters pending, with examples of three different trigger paths.
148. Compare grouped MMC vs ungrouped MMC with one numeric worked example each.
149. Walk through tiered calculation for usage crossing three slabs with rounding notes.
150. Explain whether a charge can expire after plan expiry and what invoice behavior follows.
151. Explain composite charge lifecycle and failure behavior of dependent sub-charges.
152. List all supported condition operators by data type and include invalid-combination examples.
153. Explain `header_validation_failed` and provide a remediation checklist.
154. Explain how invoice fields are configured and validated before Oracle sync.
155. Provide a diagnostic checklist for orphaned charge investigation.
156. Provide a decision tree: credit note vs retrospective edit vs rebill.
