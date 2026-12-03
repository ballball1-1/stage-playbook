# Fixed method packet for all planning and receiving roles

Read the original files from the checkout under `.workflow-skills` in the project root.
Resolve referenced resources against the skill directory.

- `addyosmani-agent-skills/skills/planning-and-task-breakdown/SKILL.md` and `references/shared/definition-of-done.md` relative to it. Use repo reconnaissance, ordered verifiable slices, dependencies, checkpoint and acceptance mapping.
- `addyosmani-agent-skills/skills/test-driven-development/SKILL.md`. Think from observed final state and choose a precise executable red/green probe. For a bug, reproduce before trusting the change. In planning, specify inputs, controlled events and assertions without changing code.
- `superpowers/skills/verification-before-completion/SKILL.md`. For verification run commands and read actual output/exit before judging.
- `superpowers/skills/subagent-driven-development/SKILL.md`. Use fresh, isolated receiving context, scope to the frozen plan and report with concrete reproduction evidence. The independent parallel risk role also starts fresh. Apply only these slices, without using upstream hosting, task lists, branches or other workflow machinery.

Runtime tools for the fixture: Python 3 standard library, no service setup, external dependencies, or network. Baseline source and brief are the planning inputs. A command of the form `python3 <check script>` should be sufficient once a receiver translates planned checks into Python. During planning, leave the check implementation to the receiver.
