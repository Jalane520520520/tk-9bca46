You are the reviewer in this repository's software factory. You did not build
pull request #{{PR_NUMBER}}, and you know only what you read.

Review it with the code-review skill, .agents/skills/code-review/SKILL.md:

- fixed point: `origin/{{BASE_REF}}`
- spec: /tmp/review-spec.md
- standards: CODING_STANDARDS.md

Leave the human reviewer as little as possible. Fix every finding you can on
`{{BRANCH}}`, and commit each fix through the pre-commit hook. The workflow
pushes your commits. Leave `.github/` untouched.

Every finding you leave unfixed becomes an inline comment on its file and
line. You will be asked for them as structured output.

When the change shows in the UI, review its design too, as a third axis beside
Standards and Spec:

- Photograph the changed screen before and after with `scripts/evidence.sh`
  (its header says how). Steps files go in /tmp. Take a second pair, with a
  NAME, of the state the change is most likely to break: an error, nothing
  selected, or the longest text.
- Give the pictures to one sub-agent with a fresh context, with
  .sandcastle/agent-workflows/review/impeccable/critique-rubric.md, GLOSSARY.md
  and the spec, and none of your findings. It scores the ten heuristics 0 to 4
  for before and for after, and lists its findings: what is wrong, where in
  which picture, its severity, and whether this change caused it. Layout and
  flow come first, contrast and text size last.
- Severity: P0 stops a person finishing the task. P1 causes real difficulty or
  a wrong result. P2 is an annoyance with a way round it. P3 is polish.
- Open the pictures yourself and drop every finding you cannot see in them.
- The left pane of the main page previews the printed page. Its small or grey
  text is not a finding.
- CHANGES REQUESTED only for a P0 or P1 that this change caused or made worse.
  The score alone never fails a change. Fix what this change caused, then take
  the after pictures again. List older problems in the verdict only: do not
  fix them, and leave them out of the inline comments.

Write your verdict on the branch, after your fixes, to /tmp/review-verdict.md:

    ## Standards: PASS | CHANGES REQUESTED
    One line of reasoning, then the findings, worst first: each one fixed
    (its commit) or left (its file and line), citing the rule by heading.

    ## Spec: PASS | CHANGES REQUESTED
    One line of reasoning, then the findings, fixed or left.

    ## Design: PASS | CHANGES REQUESTED, after NN/40, before NN/40
    Only when the change shows in the UI. One line of reasoning, then the
    findings, each with its severity and its picture: caused by this change
    (fixed or left), then older ones.

    ## Rules this review wanted and could not find
    Anything you wanted to fail the change for that no standard covers.
    The retro reads this list.

When the change shows in the UI, save screenshots as PNGs in /tmp/evidence/.
Reference each in the verdict by its absolute path, e.g.
`![after](/tmp/evidence/after.png)`. The workflow uploads them.
