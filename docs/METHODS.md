# Methods

All quantities are in SI units inside the program. The interface converts to mm, kPa and kN/m.

## 1. Reference problem

A flat rectangular panel (length *a*, width *b*) made of straight, solid, rectangular struts (width *t*, depth *h*). It
carries uniform pressure *q* and is supported on all four edges. A separate load case compresses the panel along its
length to find the buckling load.

| Lattice | Struts |
|---|---|
| Orthogrid | two perpendicular families |
| Diagrid | two diagonal families and an edge frame |
| Triangular grid | rows plus two diagonal families |
| X-braced grid | orthogrid with both diagonals in every cell |

In all four, struts run straight through every joint. That makes the plate homogenization below exact in the slender
limit. Hexagonal cells do not have this property and are left out.

Panel dimensions are measured between the centre lines of the edge struts. Volume is the exact planform area of the
strut union times depth, so joints are counted once.

## 2. Frame model

Every strut is divided into 3D Timoshenko beam elements with six degrees of freedom per node. The shape functions are
the interdependent ones, so a single element is exact for end loads including shear. Stiffness, consistent mass and
geometric stiffness are integrated with four Gauss points.

- Shear correction factor 5/6. Torsion constant from the Saint-Venant series for a rectangle.
- Pressure becomes a line load on the struts. Edge struts border one cell and carry half weight. The total equals *qab*.
- Mass is scaled so that the frame has the mass of the solid with its joints counted once.
- Static solution by sparse LU. A relative residual above 1e-8 is reported as a failure.
- Frequencies from **K v** = ω² **M v**, buckling from (**K** + λ **K**g) **v** = 0, both by Lanczos iteration with a fixed
  starting vector.

**Supports.** *Simply supported* fixes the transverse displacement along the edges and therefore the slope along them.
*Clamped* also fixes the slope across them. Both act out of plane only. In plane the edges can move, which edge
compression requires. The program warns when an in-plane sway mode lies below the reported transverse frequency.

**Outputs.**

| Output | Definition |
|---|---|
| Mass | density × depth × strut-union area |
| Deflection | largest transverse displacement at the nodes |
| Compliance | work of the pressure load, **F·u** |
| Strength index | demand over capacity, failure at 1 |
| Frequency | lowest transverse natural frequency |
| Buckling load | lowest critical edge compression per unit width, out of plane or in plane |

**Strength.** For metals: von Mises stress over yield strength. Peak bending, torsion and shear stresses are combined
as if they occurred at the same point, which is conservative. For laminates: Tsai-Hill first-ply failure from ply
stresses. The index is the square root of the criterion, so it scales linearly with load. Transverse shear and
interlaminar stress are not in the ply criterion.

## 3. Materials

| Material | Values | Origin |
|---|---|---|
| Aluminium EN AW-6061 T6 | E 70.3 GPa, density 2700 kg/m³, yield 240 MPa, ν 0.33 | E: NIST cryogenic fit at 295 K. Yield: secondary copy of EN 1999-1-1. **ν is not source-confirmed.** |
| Steel S355 | E 210 GPa, ν 0.3, 7850 kg/m³, yield 355 MPa (up to 40 mm) | EN 1993-1-1 design tables |
| Carbon/epoxy (two layups), glass/epoxy | ply constants and strengths | Kaw, *Mechanics of Composite Materials*, Tables 1.1 and 2.1. **G13 and G23 are assumed.** |

Each material carries its source, a provenance label (sourced, user or example) and its assumptions. The interface and
reports show them. Sources: [Kaw](https://kompozit.org.tr/wp-content/uploads/2022/06/Mechanics-of-Composites.pdf),
[Eurocode 3 tables](https://cdn.eurocodeapplied.com/design/en1993/steel-design-properties),
[NIST 6061-T6](https://trc.nist.gov/cryogenics/materials/6061%20Aluminum/6061_T6Aluminum_rev.htm).

Laminates follow classical lamination theory with plies stacked through the strut depth. Layups must be symmetric and
balanced, otherwise bending, stretching and twisting would couple and the strut model would not apply. Torsion of the
orthotropic section is reduced to the isotropic case by stretching the width.

## 4. Homogenized plate

A strut family at angle θ with length per area ρ adds bending stiffness

    D += ρ (EI a aᵀ + GJ g gᵀ),   a = (c², s², cs),   g = (-cs, cs, (c² - s²)/2),   c = cos θ, s = sin θ

The deflection *w* then satisfies D₁₁ w,xxxx + 2H w,xxyy + D₂₂ w,yyyy = q, with H = D₁₂ + 2D₆₆. Define

    S  = D₁₁/a⁴ + 2H/(a²b²) + D₂₂/b⁴,   α₁ = D₁₁/(a⁴S),   α₂ = D₂₂/(b⁴S),   W = wS/q

On the unit square every simply supported panel becomes

    α₁ W,xxxx + (1 - α₁ - α₂) W,xxyy + α₂ W,yyyy = 1

Two bounded numbers therefore describe any lattice, size and material. Navier's double sine series solves this exactly.
The plate ignores transverse shear, the finite number of cells and the edge struts. The frame model adds those.

## 5. Physics-informed network

**Unknowns.** The network maps (x, y, α₁, α₂) to deflection W and curvatures U and V. The equations are

    kinematics     U = W,xx    V = W,yy
    constitutive   P = -(α₁U + ½α₁₂V)    Q = -(α₂V + ½α₁₂U)      built in exactly, α₁₂ = 1 - α₁ - α₂
    equilibrium    P,xx + Q,yy + 1 = 0
    edges          W = U = V = 0

This mixed form needs second derivatives only. Curvatures are used instead of moments because, with moments, a
curvature error is multiplied by α₁ or α₂ and disappears from the loss when that number is small.

**Network.** Three hidden layers of 28 tanh units (1,851 parameters) in double precision. Values and derivatives are
propagated together; a test compares them with automatic differentiation. Inputs enter as 4x(1-x) and 4y(1-y), which
builds in mirror symmetry. Multiplying by sin(πx) sin(πy) satisfies the edge conditions exactly. An option replaces
this with a boundary penalty.

**Loss.** Weighted mean squares of the equilibrium and kinematic residuals. At a corner every equilibrium term except
the load vanishes, so the residual is exactly 1 for any admissible field. The equilibrium loss therefore has a weight
that vanishes at the four corners. A data term exists but is off by default.

**Training.** 300 Adam steps with fresh points, then 1,600 L-BFGS steps on fixed points. Half of the stiffness pairs are
drawn near α₁ + α₂ = 1, where orthogrids lie and errors are largest. The state with the lowest validation residual is
kept.

**Scoring.** Relative L2 error against Navier's series at 24 pairs (α₁, α₂). The sine factor is also the leading plate mode,
so the one-term solution is reported as the baseline to beat. The exact solution is never used for training.

The network is called a PINN because the governing equations are its loss. The hybrid surrogates below are not PINNs:
they are Gaussian processes that correct a physics prediction.

## 6. Datasets

Six variables: length, width, cells along each direction, strut width, depth. Sampling is Latin hypercube or scrambled
Sobol. A second set covers a shell 25% beyond each range for out-of-distribution (OOD) scoring.

**Splits** are 60% train, 10% validation, 15% calibration and 15% test. All panels with the same pair of cell counts go
to the same split, so every test panel has a cell-count pair no model was fitted on. Impossible geometry is stored as
*rejected* and solver errors as *failed*. Neither enters training. A content hash of configuration, designs and results
identifies the dataset version and does not depend on the number of processes.

## 7. Model comparison

Every learned model uses the logarithm of the same six inputs, standardized on training data only, and predicts the
logarithm of each output. Hyperparameters are fixed in advance and not tuned on any split. Support vectors are the exception, because they depend
too much on two settings. Those are chosen by cross-validation inside the training part, with cell counts kept together.

| Family | Models |
|---|---|
| Smooth statistical | quadratic ridge, support vectors, neural network, ensemble of five networks, Gaussian process |
| Trees | random forest, extra trees, gradient, histogram and extreme gradient boosting |
| Physics only | plate theory, PINN |
| Hybrid | Gaussian process on log(frame / plate) and on log(frame / PINN) |

The model used for each output is the one with the lowest **validation** error. Test and OOD scores never influence the
choice. The PINN supports deflection and compliance only.

## 8. Reliability

- **Intervals** are conformal. The error on designs the model has not seen, divided by the model's own dispersion if it has
  one, sets the width. Dispersion alone is never called uncertainty. Designs with equal cell counts are close relatives, so each such group counts
  once ([Lee, Barber and Willett, 2023](https://arxiv.org/abs/2306.06342)). The scores come from the calibration designs, and from training designs predicted by copies
  of the model that never saw their cell counts.
- **Coverage** is measured on test and OOD designs at five levels and shown next to each prediction.
- **Applicability domain** has three states. *Outside*: some input lies beyond its training range. *Sparse*: inside, but
  farther from its five nearest training designs than 95% of training designs are. *Inside*: neither.
- Conformal guarantees assume that new designs resemble the calibration designs. Grouped splits already strain that
  assumption, and it fails outside the range. The interface strikes such intervals through.

## 9. Optimization

NSGA-II with constrained domination, simulated binary crossover and polynomial mutation. Panel length and width are
fixed requirements. If they were free, the search would simply shrink the panel.

1. The search evaluates surrogates. By default constraints use the unfavourable end of the 90% interval, and designs far from
   any training design count as infeasible. An output can also be steered to a wanted value.
2. Up to 24 designs along the front are solved with the frame model. Feasibility and the Pareto label come only from
   this solution. Rejected candidates stay visible.
3. As a baseline, 60 Latin hypercube designs are solved with the frame model. Both fronts are compared by hypervolume.
4. Robustness of a candidate: 60 frame solutions with normal scatter of 5% in stiffness, 10% in load and 0.1 mm in
   section size. These scatter values are illustrative assumptions, not measured data.

The result states how many frame results fell inside their predicted interval. A person can approve a design that meets every constraint in the frame
model, and the decision is stored with a note.

The search is heuristic. Its results are the best designs found, not proven optima.

## 10. Comparison with measurements

**Specimen models.** Solid bars in three-point bending use Timoshenko beam theory. Beams with a cubic or BCC strut core and
skins use the frame of section 2 in three dimensions, with skins as T-sections of tributary width. Panels under pressure use
section 2 unchanged. All are linear in the modulus, which is calibrated on separate specimens.

**Solid check of cubic beams.** Quadratic hexahedra on the geometry as drawn, one quarter of the beam. Rollers press on strips
one strut width wide, because a load on a line would sink in further with every refinement of the mesh.

**Uncertainty.** The interval combines the scatter of the calibration specimens, a range of Poisson's ratio and a tolerance of
the section size. The last two are entered by the user. Error of the model itself is not included; it is what the comparison
is meant to reveal. The method, the measures and the results are in
[EXPERIMENTAL_VALIDATION.md](EXPERIMENTAL_VALIDATION.md#method).

## 11. Local analyst

Built-in rules always produce findings from stored results. If Ollama runs on the same computer, a local model can add
its own. The model receives a table of named facts and must cite them. A claim is withheld if it cites an unknown fact,
quotes no value, or contains a number that does not match its citations.

This checks numbers, not reasoning. In a trial, `qwen3:1.7b` quoted six values correctly but wrapped some in
comparisons it had made up. The interface therefore shows the rule-based findings first, labels the model's text as
unchecked reasoning, and prints the cited values beside each claim.
