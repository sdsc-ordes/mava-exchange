# AI Usage Policy

## Definitions

- **AI Code** has been generated and underwent light or no human review. aka
  Vibe Code.
- **Human Code** is owned by a human. This implies the owner has edited and
  fully understood (not only read) it. They are responsible for it, regardless
  of how it was originally produced.

## Rules

This project has strict rules for AI usage in contributions:

- Authors MAY include agent guidelines. Such artifacts should be committed in
  the `.agents/` directory.
- Contributions MUST be Human Code. Only contribute to this project if you can
  explain your changes at the level of the API boundary you are calling
  (function inputs, outputs and behavior) without the aid of AI tools.
- Authors MUST own issues and comments. This means that any content generated
  with AI assistance must have been reviewed and edited by a human who takes
  responsibility before submission.
- Authors MAY use AI reviews: Use of agentic AI for reviews is encouraged before
  requesting a human review.

## There are Humans Here

Please remember that mava-exchange is maintained by humans.

Every discussion, issue, and pull request description is reviewed by humans
before publishing. It is a boundary point at which people interact. Don't put
the burden of validation on the maintainer. Ensure your contributions are scoped
and concise.

## AI is Welcome Here

Our reason for the strict AI policy is not an anti-AI stance, but to keep
oversight and quality control over the project.

We include this section to be transparent about the project's use of AI for
people who may disagree with it, and to address the misconception that this
policy is anti-AI in nature.

## Attribution

This policy is based on the AI Usage Policy of the
[Ghostty project](https://github.com/ghostty-org/ghostty/blob/main/AI_POLICY.md).

Copied from the SDSC ORD
[standard AI usage policy](https://github.com/sdsc-ordes/agents/blob/66bc4da544f53d83086de402b89a40e5fb78ded0/ai-usage/standard.md).

## Spikes

This section is specific to mava-exchange and not part of the SDSC ORD policy
above.

Spikes are exploratory branches that take the repository down a certain path in
order to decide afterwards whether that path achieves a desired result.

- The branch MUST be named `spike/*`.
- It MAY be fully vibe coded, including commit messages.
- It MAY be turned into a draft PR on GitHub. The PR MUST stay a draft.
- AI usage MUST be disclosed in the PR description, including on what parts AI
  was used.
- A `SPIKE.md` file MUST describe the goal of the spike. It MAY be vibe coded.
- Adopting the result means re-implementing it as Human Code, never merging the
  PR.
- After a decision has been made, the PR MUST be closed and the branch SHOULD be
  deleted.
