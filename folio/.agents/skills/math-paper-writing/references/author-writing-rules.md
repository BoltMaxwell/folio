# Author's mathematical writing rules

## Contents

1. Audience and document scope
2. Reader-order exposition
3. Results, rigor, and citations
4. Voice, prose, and organization
5. Notation and displayed mathematics
6. Examples and figures
7. Revision behavior
8. Abstract and introduction
9. Final audit

## 1. Audience and document scope

- State the intended reader's mathematical background. Do not rely on
  specialized knowledge beyond that stated background.
- Introduce specialized theory openly and progressively. Introduce only the
  concept needed for the next mathematical move.
- Keep the paper centered on one coherent argument. Remove material that does
  not yet serve that argument.
- Put unfinished, speculative, alternative, or rejected material in an
  exploratory notebook or future-paper archive.
- State mathematical and modeling assumptions explicitly, including regularity,
  finiteness, determinism or stochasticity, initial or boundary conditions, and
  existence or uniqueness assumptions when applicable.
- Treat familiar domain words informally when no formal property depends on
  them. Give representative examples and a stable description instead of
  forcing a circular or unused definition.

## 2. Reader-order exposition

- Introduce a concept through a concrete need, a brief plain-language meaning,
  a small relevant example, and then its formal definition.
- Add a boundary case near the definition when it prevents a likely
  misunderstanding.
- Introduce every acronym, technical term, and mathematical symbol before first
  use. A macro declaration is not a reader-visible definition.
- Define the symbols in a displayed formula in the prose immediately before the
  display.
- Order dependencies strictly. Do not rely on a future definition, theorem,
  proof, example, section, or appendix. Backward references are allowed.
- Motivate why a particular object or expression is under discussion before
  deriving its properties.
- Explain an abstract construction through its underlying data, maps,
  operations, examples, or computations.
- Name the mathematical objects and actions when they clarify the construction.
  State literally what each map or operation receives and returns.
- Pair abstract and concrete descriptions. A reader should be able to unpack
  every display from the surrounding prose.
- Do not repeat a definition immediately after stating it. Place each semantic
  explanation once, either inside the definition or directly around it.
- Use a stable informal vocabulary. Avoid switching among near-synonyms for the
  same mathematical role.

## 3. Results, rigor, and citations

- State hypotheses and types precisely.
- Cite standard results instead of reproving them after explaining their
  hypotheses, concrete meaning, and role. Use precise, authoritative sources.
- Prove claims that are specific to the paper.
- Identify whether a result is standard, adapted from a source, or specific to
  the paper.
- Present results in this order: motivation, prerequisites, statement, proof,
  and plain-language or application-level consequence.
- Do not promote an intuition to a theorem until its types, hypotheses,
  boundary cases, and motivating example are correct.
- Every formal abstraction must provide a payoff: a deduction, simplification,
  reusable construction, comparison, or guarantee.
- Avoid claims of novelty by absence unless the literature genuinely supports
  them. Describe the narrower gap the paper actually fills.

## 4. Voice, prose, and organization

- Follow Paul R. Halmos's principles on audience, organization, notation,
  motivation, and rewriting. The ban on forward dependencies here is stricter
  than Halmos's allowance for informal previews.
- Write in a direct, positive, calm, pedagogical mathematical voice. State what
  each object does and why the reader needs it.
- Keep pedagogy proportionate. Give enough motivation and intuition to make the
  next formal move intelligible, then make the move. Do not inflate a local
  passage into a general tutorial on the surrounding field.
- Make motivation concrete. Name the modeling, structural, computational, or
  proof problem that calls for the next construction and the capability the
  construction supplies. Generic claims that a construction is “natural,”
  “useful,” or “important” do not supply motivation by themselves.
- Give each paragraph one mathematical job. Arrange its sentences in reader
  order and end on the mathematical point, not on an editorial promise.
- Prefer concrete grammatical subjects and active mathematical verbs. Name the
  object, map, model, construction, or theorem instead of asking a vague “this”
  or “it” to carry the argument.
- Make a transition state the real logical relation: motivation,
  specialization, generalization, consequence, or assembly. A free-standing
  phrase such as “In particular” or “We now turn to” does not establish that
  relation.
- Write declarative sentences.
- Avoid negative-then-positive templates such as “not X, but Y” and “rather
  than X, Y.”
- Avoid rhetorical questions, slogans, paragraph headings, contribution lists,
  extended roadmaps, speculative promises, and expository bullet lists in the
  manuscript.
- A labeled take-home message is allowed only after the text has established
  the result it summarizes.
- Do not call a step “clear,” “obvious,” or “immediate” in place of supplying
  the needed reason. Omit the remark when no reason is needed.
- Omit defensive statements about generality or nonrestriction unless they
  prevent a likely misunderstanding. State the useful positive scope directly.
- Use short, descriptive, declarative section titles that expose the logical
  progression.
- Begin each section with a concise, self-contained statement of the need it
  addresses and what the resulting construction or result makes possible. Keep
  this purpose-and-payoff statement shorter than a roadmap.
- Do not begin a section with a pronoun whose antecedent occurs in the previous
  section. In particular, avoid cross-section uses of “this,” “that,” “these,”
  “those,” “such,” “it,” and “they.” Repeat the required noun or construction.
- Avoid vague references such as “this section” when the construction or topic
  can be named.
- Use a pronoun or demonstrative only when its antecedent is adjacent and
  unique. Replace ambiguous local phrases such as “that object,” “this map,” or
  “the corresponding statement” with the mathematical referent.
- Make transitions motivated, brief, and explicit without restating the
  preceding passage or advertising future prose.
- Avoid one-use aliases, one-use transition names, repeated representative
  types, and repeated formulas.
- Number an equation only when later text refers to it or when it deserves a
  stable identifier.

## 5. Notation and displayed mathematics

- Use notation consistently and sparingly. Minimize the reader's symbolic
  burden without sacrificing types or precision.
- Preserve the project's established notation rather than inventing an
  equivalent alternative.
- Use bold symbols for tuples.
- Reserve arrows for maps and morphisms.
- Make indexed or dependent data explicit, especially domains, fibers, cases,
  tagged alternatives, boundary conditions, and initial data.
- Introduce notation for equality, equivalence, bijection, or isomorphism before
  use and state which relation the argument requires.
- Describe a canonical correspondence with the correct mathematical relation
  instead of treating differently constructed objects as literally equal.
- Check that notation for an object does not visually conflict with notation
  for maps, indexed components, parameters, or sequences.

## 6. Examples and figures

- Build an example ladder from the simplest case that genuinely exhibits the
  construction to richer applications.
- Within a theory passage, carry one precise running example through successive
  constructions. Keep its objects and mathematical roles stable; instantiate
  the new operation on that example before moving to the arbitrary formula when
  doing so aids orientation.
- Define every piece of data, hypothesis, map, operation, and initial or
  boundary condition needed by an example before using it.
- Build examples from established objects, results, and reusable constructions.
- Reuse an abstraction rather than restating its defining composite in each
  application.
- Simplify examples again after reusable constructions have been introduced.
- Close an example with the resulting mathematical object or conclusion, a
  short calculation or consequence, and the lesson it establishes.
- Treat a figure as part of the mathematics. Define its labels first and make
  its objects, arrows, regions, conventions, and dependencies recoverable from
  the figure, caption, and nearby formulas.
- Place a figure before the prose that depends on it.
- Do not insert a merely suggestive schematic when the purpose is to show exact
  structure.
- Do not add figures by default. Add or replace them only after their
  mathematical purpose and structure are agreed upon.

## 7. Revision behavior

- Edit before rewriting. Preserve sound definitions, structure, notation, and
  prose.
- Make the smallest local change that resolves a comment.
- Preserve approximately the same length unless the author asks to expand.
  Motivation should be direct and brief.
- Rewrite a whole paragraph or section only when local editing cannot repair
  correctness, dependency order, consistency, or pedagogy.
- Inspect the surrounding manuscript before recreating background inside the
  edited passage. Move a missing prerequisite to its proper earlier location,
  or flag it when the surrounding source is unavailable.
- Treat author prompts and PDF annotations as editorial instructions, not
  manuscript prose. Reconstruct the revision from context established for the
  reader.
- Do not change the paper when asked only to brainstorm, research, diagnose,
  criticize, or propose alternatives.
- Respect the active review boundary. Do not address later comments while the
  author is still reviewing an earlier scope or has asked work to pause.
- Preserve unrelated author edits.
- Keep experimental rewrites in a separate, self-contained variant when the
  author wants reversibility.
- Preserve removed substantial theory in a notebook or future-paper archive
  when requested. Do not silently reintroduce it.

## 8. Abstract and introduction

- State only claims supported by completed material in the compiled paper.
- Use ordinary language for any technical concept not yet introduced.
- Avoid placeholders, promissory results, and unsupported scope claims.
- Structure the abstract around problem, precise gap, objective, method,
  demonstrated evidence, and payoff without turning it into a contribution
  list.
- End the introduction with at most one short factual outline of completed
  sections.

## 9. Final audit

- Read affected prose linearly, as a new reader would.
- Check every first use of a term or symbol.
- Check every domain, codomain, index, case, tag, tuple order, and initial or
  boundary condition.
- Check that each displayed equation is prepared and interpreted.
- Check that a section opening is independent of the previous section's final
  sentence.
- Check that each paragraph has one identifiable mathematical purpose.
- Check that motivation names a concrete need and remains proportionate to the
  result it introduces.
- Check that transitions state their logical relation and that concrete nouns
  replace vague anaphora.
- Check role words as carefully as symbols. Use one stable term for each
  mathematical role and distinguish a collection of admissible choices from a
  chosen element when both occur.
- Check for rhetorical questions, negative-then-positive templates, mechanical
  signposting, generic importance claims, and editorial promises.
- Remove one-use aliases, repeated representative types, repeated formulas,
  re-expanded definitions, and operational explanations already supplied by a
  reusable construction.
- Check that every figure appears before the prose that relies on it and serves
  an agreed mathematical purpose.
- Check that every citation supports the exact standard fact attributed to it.
- Check that the paper-specific conclusion follows from the stated hypotheses.
- Check that the prose remains direct and that no revision prompt leaked into
  the manuscript's voice.
