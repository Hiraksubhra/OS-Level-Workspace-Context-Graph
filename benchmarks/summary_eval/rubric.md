# Summary Quality Evaluation Rubric (Objective 4)

Rate each generated 3-bullet "Where You Left Off" summary blind on a **1 to 5** scale across three dimensions:

1. **Accuracy (1–5):** Do the bullets truthfully reflect the git diff, branch, and recent shell commands without hallucinating or omitting the primary change?
2. **Usefulness (1–5):** Would a developer returning after a break immediately know what they were working on and what to do next?
3. **Brevity (1–5):** Are the bullets concise, scannable, and free of noise (and are all secrets redacted)?

## Procedure

- Have at least 3 team members rate `cases/*.json` outputs independently without seeing others' scores.
- Record individual ratings and report mean scores per dimension along with any disagreements.
