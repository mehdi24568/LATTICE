# Physical test programme

A proposal. No specimen has been made and no laboratory has been contacted. The purpose is one question: **how far is
LATTICE from a real panel of the kind it is built for?** Published data cannot answer it, because no public data set was
found with a lattice panel under pressure.

The loads and deflections below are LATTICE predictions made before any test. They exist to choose instruments, and to be
proved wrong.

## 1. What to build

| | Stage 1: printed panel | Stage 2: machined panel | Stage 3: laminate panel |
|---|---|---|---|
| Purpose | Test the method cheaply | Test the mechanics with a well-known material | Test the laminate claims |
| Material | PLA or PETG, one spool | Aluminium EN AW-6061 T6, one plate | Carbon/epoxy, one prepreg batch |
| Lattice | Orthogrid, 8 x 8 cells | Orthogrid, 8 x 8 cells, then a second lattice | Orthogrid |
| Size between supports | 200 x 200 mm | 400 x 400 mm | 400 x 400 mm |
| Struts, width x depth | 3 x 6 mm | 5 x 8 mm | to be set after stage 2 |
| Pressure | 1.0 kPa, 40 N in total | 2.0 kPa, 320 N in total | |
| Predicted centre deflection | 1.53 mm | 0.96 mm | |
| 90% interval from input uncertainty | ± 8% | ± 4% | |
| Specimens | 5 panels | 5 panels | 5 panels |

The orthogrid comes first because LATTICE has an independent 3D solid check for it, so three answers can be compared: frame,
solid and measurement. Stage 3 should start only if stage 2 agrees or its difference is understood.

**Manufacture.** Stage 1: one printer, one spool, same position and orientation, settings recorded. Stage 2: waterjet or
milling from one plate, corner radius recorded, because it stiffens the joints. Stage 3: by a composites workshop. Cut fibres
at the joints are the main unknown, and LATTICE does not model them.

## 2. What to measure before loading

- Strut width and depth at 20 places per panel, with a caliper reading to 0.01 mm. A strut 0.1 mm thinner matters: section
  size is the second largest source of uncertainty.
- Panel mass, which exposes voids and under-extrusion.
- Material stiffness on **separate** bars from the same spool, plate or laminate, at least five per direction. These set the
  modulus. They are never counted as test results.

## 3. How to load

The panel rests on four edges. Pressure must follow the panel as it bends, so a rigid plate is not suitable. A thin
water-filled membrane works: 1 kPa is 102 mm of water and 2 kPa is 204 mm.

1. Place the panel on a frame with rounded steel bars on all four sides, and hold the corners down. The corners of a simply
   supported panel lift, and LATTICE assumes they cannot.
2. Load to 20% three times, to settle the contact.
3. Load in ten equal steps to the planned pressure, hold each for one minute, then unload in ten steps.
4. Repeat once after turning the panel by 90 degrees. The difference shows errors of the fixture.
5. Stay below 30% of the predicted strength. Failure is outside the model and needs its own programme.

## 4. Instruments

| Quantity | Accessible | Laboratory |
|---|---|---|
| Deflection at the centre and four quarter points | Dial gauges, 0.01 mm | Displacement transducers, 1 µm |
| Deflection over the whole surface | not needed at stage 1 | Stereo image correlation (DIC) |
| Support settlement | Dial gauge on each support bar | same |
| Pressure | Water height, ± 1 mm | Pressure sensor, 0.25% of range |
| Strain at the middle strut | not needed | Strain gauges, both faces |

Dial gauges resolve 0.01 mm of about 1 mm, or 1%. That is finer than the prediction interval, so image correlation is not
needed to answer the main question. It becomes worthwhile when the shape of the surface matters. Out-of-plane movement needs
the stereo version with two cameras; a single camera is not enough. The free guide of the
[International Digital Image Correlation Society](https://idics.org/guide/) describes setup and reporting.

**Calibration.** Compare each gauge with gauge blocks before and after. Load a solid aluminium plate of the same size first:
its deflection is known from theory, so it tests the fixture and not the lattice.

## 5. How many specimens

Half-width of the 95% interval of the mean, for a given scatter between specimens:

| Scatter | 3 specimens | 5 specimens | 10 specimens |
|---|---|---|---|
| 2% | 5.0% | 2.5% | 1.4% |
| 5% | 12.4% | 6.2% | 3.6% |
| 8% | 19.9% | 9.9% | 5.7% |

Five is the smallest useful number. Three would hide a 10% model error behind ordinary scatter.

**Decide before testing.** Write down the prediction, its interval and the rule, and commit them to the repository with a
date. Suggested rule: LATTICE agrees if the difference is smaller than the combined uncertainty of prediction and measurement
**and** that uncertainty is below 10%. A wide interval that contains the result is not agreement.

## 6. Which standards are relevant

Descriptions are based on the public scope pages. LATTICE does not claim to follow any of them. **A qualified laboratory must
choose the method and confirm the current edition.**

| Standard | Covers | Fit |
|---|---|---|
| [ASTM D6416/D6416M](https://store.astm.org/d6416_d6416m-16r24.html) | Square sandwich plates, supported on four edges, loaded by a water-filled bladder | **Closest to LATTICE.** It is written for sandwich panels with bonded faces, so an open lattice needs an agreed deviation. |
| [ASTM D7264/D7264M](https://store.astm.org/d7264_d7264m-21.html) | Bending of polymer matrix composite bars | Material stiffness of laminate struts |
| [ASTM C393/C393M](https://store.astm.org/c0393_c0393m-20.html) | Core shear of sandwich beams in bending | Beams with skins, such as the published PLA beams |
| [ASTM D7250/D7250M](https://store.astm.org/d7250_d7250m-20.html) | Bending and shear stiffness from such beam tests | Separates the two effects that a single test mixes |
| [ASTM C365/C365M](https://store.astm.org/c0365_c0365m-22.html) | Compression of sandwich cores through the thickness | Not a load that LATTICE models |
| [ASTM C273/C273M](https://store.astm.org/c0273_c0273m-20.html) | Shear of sandwich cores | Not a load that LATTICE models |
| [ASME V&V 10](https://webstore.ansi.org/standards/asme/asme102019r2025) | How to verify and validate computational solid mechanics | Planning and wording of the comparison |

## 7. Records to keep

One CSV file per panel with `specimen, step, pressure_Pa, w_center_mm, w_q1_mm, w_q2_mm, w_q3_mm, w_q4_mm, support_mm,
temperature_C`, one table of measured dimensions, and photographs. Raw files are never edited.

The Validation Lab imports pressure against centre deflection today, with the model *Lattice panel under pressure*, and
subtracts nothing on its own. With ten load steps, set the fitting range to 5 to 85% of the peak; the default of 20 to 40%
is meant for continuous records and holds too few points. Fix the range before testing. Correct for support settlement in a separate, documented column. The quarter points have no
place in the program yet.

## 8. Effort

Costs are categories, not quotes. Nothing has been ordered.

| | Stage 1 | Stage 2 | Stage 3 |
|---|---|---|---|
| Specimens | low: one spool, a few days of printing | medium: one plate and machining | high: prepreg, tooling, autoclave or press |
| Fixture | low: frame, membrane, water column | reuse, stiffer frame | reuse |
| Instruments | low: five dial gauges | low to medium | medium to high |
| Laboratory | not required | useful for independence | required |
| People | one person | one person and a workshop | collaboration with a university or company |
| Elapsed time | 3 to 5 weeks | 6 to 10 weeks | 3 to 6 months |

Times are planning estimates for people doing the work and depend on access to a printer and a workshop.

**Suitable partners** for stages 2 and 3 are university groups in lightweight structures or additive manufacturing with their
own test hall. They gain a published data set with a prediction registered beforehand.

## 9. What each outcome would mean

| Result | Consequence |
|---|---|
| Frame and measurement agree, solid agrees too | First evidence for metal orthogrid panels. It says nothing about laminates. |
| Solid agrees, frame is too flexible | Joint stiffness must enter the frame model |
| Both are too stiff | Check dimensions, support settlement and contact before touching the model |
| Large scatter between panels | The robustness study needs these measured values in place of assumed ones |

All outcomes are published, including the last three.
