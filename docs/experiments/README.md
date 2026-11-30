# Experiments

One file per experiment: `YYYY-MM-DD-short-name.md`. An experiment tests one question and
ends with numbers and a decision (which may become an ADR). Copy the template below.

```markdown
# <Question being tested>

- **Date:** YYYY-MM-DD · **Stage:** N · **Status:** planned | running | done

## Hypothesis
What I expect and why.

## Setup
Code/commit, dataset, hardware, configuration, cloud resources used.

## Results
| Variant | Metric 1 | Metric 2 | Cost |
|---|---|---|---|

## What I learned
Surprises, trade-offs, what I'd say about this in an interview.

## Decision
Keep / discard / follow-up. Link the ADR if one was written.

## Cost and teardown
What it cost; confirm cloud resources were destroyed.
```
