# Planning deliverable

Work from the one named brief, one named baseline module, and the same method packet. Only read those inputs and the listed Skill sources. Do not read other outputs, controller files, or version contents. No web, additional assistants, code modifications, or running planned acceptance checks. Use a practical amount of detail proportional to this tiny fixture.

Produce JSON:
- `brief_revision` copies the brief revision.
- `tasks` lists objects with `id`, `scope`, `depends_on` (array), `done` (string). Include an order or checkpoint via those fields. The risk-only role uses an empty task list.
- `acceptance_mapping` is a list of objects with `id` (acceptance ID), `tasks` (array of related task IDs, empty for risk-only), and `checks` (list of objects with `name` and `procedure`, both strings). A check must give concrete inputs/steps, expected outcome and how to run it. The receiving agent will translate exactly these checks into executable Python and run identical tests on each candidate. Include expected regressions and discriminating cases where relevant, keeping the whole plan small. Each check name must be unique within the output. Both full and implementation planning roles must cover every acceptance ID. The risk-only role may focus on high-risk IDs.
- `unresolved` is an array of genuine unresolved questions (empty if none).
