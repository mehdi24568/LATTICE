# Research and publication plan

Nothing here has been submitted, registered or announced. Requirements were read on 28 December 2026.

## Citable archive (Zenodo)

Zenodo gives a release a permanent DOI. It is the right first step, because it needs no review and makes every later text
citable.

| Step | State |
|---|---|
| Public repository with an open licence | Done |
| `CITATION.cff` with title, author, licence and abstract | Done. Zenodo reads it unless a `.zenodo.json` exists, which [takes precedence](https://help.zenodo.org/docs/github/describe-software/citation-file/). One file is enough. |
| Author ORCID | Missing. Add it to `CITATION.cff` once it exists. |
| Connect the repository on zenodo.org | Owner's decision |
| Create a new release afterwards | Owner's decision. Zenodo is told about [releases made after connecting](https://docs.github.com/articles/referencing-and-citing-content), so version 0.1.0 would need a manual upload. |

Each version gets its own DOI, and one more covers all versions. The imported PLA measurements belong to their author and are
cited by their own DOI.

## Journal of Open Source Software

**LATTICE is not eligible yet.** From the journal's [submission requirements](https://joss.readthedocs.io/en/latest/submitting.html)
and [review criteria](https://joss.readthedocs.io/en/latest/review_criteria.html):

| Requirement | State |
|---|---|
| Open licence, public repository, open issues | Met |
| Tests, continuous integration, documentation, contribution guide | Met |
| Public for more than six months, with activity across that time | **Not met.** Public since 28 December 2026, so 29 June 2027 at the earliest. |
| Work spread over months, not a burst | **Not met.** All commits so far fall within days. |
| Evidence of use in research, at least by the author | **Not met.** The benchmark article below would be the first. |
| Packaged in the usual way, usable as a library | **Partly.** The Python package has no `pip install` route or documented programming interface. |
| Disclosure of AI use, and human review of its output | To be written. LATTICE was built with extensive AI assistance, and the paper must say so and name the tools. |
| No new research results in the paper | Fine. Those go into the article. |

The last four months before June should therefore produce real, regular changes and a real use, not a paper draft.

## Article

**Working title:** From Simulation to Experiment: Benchmarking Surrogate Models for Lattice-Based Structural Components

**Question.** Surrogate models of lattice structures are usually scored against the simulation that trained them. How much of
that accuracy survives contact with measurements?

**What can already be shown**

1. Against its own solver, the best surrogate is off by 0.18% in deflection (median of 20 splits). Against 3D solid elements, that solver is off by 4 to 8% for
   panels. Against measured PLA beams, a sound material value still leaves errors that are far larger and partly cancel.
   Surrogate error is the smallest term of the budget, and the one most often reported.
2. A small model error can be an accident. For the cubic beams the frame is within 3% of the measurement, while a more detailed
   solid model is not. Reporting the first number alone would mislead.
3. On measured stiffness of printed specimens, learned models do not clearly beat a one-line power law ([benchmark](BENCHMARK.md)).
4. The physics-informed network has no advantage where an exact solution exists.

**What is missing**

| Gap | Needs |
|---|---|
| A measurement on the structure the surrogates were trained for | [Test programme](TEST_PROGRAMME.md), stage 1 or 2 |
| Measured strut sizes of the printed beams, to test whether geometry explains the solid model's error | The data set's author, or new specimens |
| Repeated splits for the aluminium study, as done for the [composite one](BENCHMARK.md#1-against-the-frame-solver-synthetic) | Software only |
| A second solver | Software only |

Points 1 to 4 suit a preprint. A journal article should wait for the panel test. Suitable venues are journals on engineering
software, structural optimization or additive manufacturing. Their scope and fees were not checked.

**Rules for the text.** Predictions are registered before measurement. All models tried are reported. The PLA result is never
described as validation of composites.

## Talks and exchange

The best early readers are people who test lattice structures, because they can point out what is wrong. Useful places are
university seminars on lightweight structures and additive manufacturing, NAFEMS events on simulation validation, and the
communities of scikit-fem and CalculiX. No contact has been made.
