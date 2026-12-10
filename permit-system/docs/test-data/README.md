# Test documents: positive and negative sets

Specimen documents for testing the permit system by hand or in automated tests. Everything here is mock data:
mock identifiers, marked SPECIMEN / SAMPLE, no real person.

- `positive/` is one consistent application. Every document agrees with every other and with
  `expected_application.json` (the values to type into the form).
- `negative/` holds documents that each break **one** thing against that good application. Swap one in for
  its positive counterpart to test a single failure.
- `generate.py` rebuilds both folders (`pip install pymupdf pillow`, then `python generate.py`).

Sources: the deed variants are edits of `../mock_deed.pdf`. Survey plans, identity cards and supporting
documents are drawn by the script, because the original `../survey_plan.jpg` is an unrelated historical
specimen (it is included in `negative/` as a mismatch case) and `../nic_mock.webp` is a third-party ID-card
template with a real person's photograph, which is deliberately not copied or altered.

## The good application

| | |
|---|---|
| Applicant | KASUN FERNANDO, NIC 199012300002, No. 18, Anderson Road, Kalubowila, Dehiwala |
| Deed | No. 1842, free of encumbrances |
| Land | Lot 07 in Plan No. 4821, 6.25 perches, No. 42/7 Station Road, Dehiwala |
| Survey | D. Wijesinghe, Licensed Surveyor, 20 January 2021, 20 ft access road on the east |
| Building | 1 floor, 100 sq.m, 6 m high, 40% coverage, setbacks 4 / 3 / 1.5 / 1.5 m |

## Positive set

"Verified" means the file was run through the live model (form autofill and the officer review questions) and
gave the stated result. Supporting documents were not run individually.

| File | Use as | Expected | Verified |
|---|---|---|---|
| `deed_1842_clean.pdf` | Deed (the original with the buyer's NIC set to the applicant's number) | Autofills deed 1842, lot 07, plan 4821, 6.25 perches, address. Review: number matches, no encumbrance | Yes |
| `deed_1842_scanned.pdf` | Deed as an image-only scan | Same as the clean deed, read from the image | Yes |
| `survey_plan_4821_lot07.jpg` | Survey plan | Autofills plan 4821, lot 07, 6.25 perches, surveyor, date, GN division. Review: all five survey questions pass | Yes |
| `survey_plan_4821_lot07_extent_in_sqm.jpg` | Survey plan with the extent in square metres | Same result; extent still resolves to 6.25 perches | Yes |
| `survey_plan_4821_lot07_photo.jpg` | Survey plan as a slightly soft phone photo | Same result | Yes |
| `nic_kasun_fernando.png` | Identity card, 12-digit number | Autofills name, number, address | Yes |
| `nic_kasun_fernando_old_format.png` | Identity card, old format `900000002V` | Autofills; the number is accepted as valid. Type this number in the form if you use this card | Yes |
| `rates_receipt.png`, `location_sketch.png`, `applicant_declaration.png` | Supporting documents | Accepted; satisfy the checklist | No |
| `architectural_drawing_single_storey.pdf` | Plans of proposed development | Passes setback, height and coverage rules for zone RES-1; no engineer needed | No |

## Negative set

| File | What is wrong | Expected | Verified |
|---|---|---|---|
| `deed_1842_nic_differs_from_applicant.pdf` | The original mock deed: buyer's NIC is the placeholder `MOCK-NIC-002` | Intake pre-check: **NIC mismatch** on the deed; the officer review's identity question fails | Yes (seen on a full run) |
| `deed_1842_mortgaged.pdf` | Deed records an undischarged mortgage | Review: "free of encumbrance" **fails**, quoting the mortgage clause | Yes |
| `deed_1843_wrong_deed_number.pdf` | Deed number is 1843 | Autofill shows a conflict if 1842 was typed; review: deed number **fails** (mismatch) | Yes (reads 1843) |
| `deed_1842_different_owner.pdf` | Land transferred to RUWAN DE SILVA | Intake pre-check: identity mismatch. Autofill and the deed review questions do not catch this | Reads as a normal deed; intake result not verified |
| `deed_1842_different_lot_and_plan.pdf` | Lot 12, Plan No. 5310 | Autofill conflicts with the survey plan values (lot, plan number) | Yes (reads 12 / 5310) |
| `deed_1842_different_extent.pdf` | Extent 9.50 perches | Autofill conflicts on land size | Yes (reads 9.5) |
| `deed_1842_unreadable_scan.pdf` | Blurred, speckled, tilted scan | Nothing is read; all fields ask for manual entry; review: needs the officer | Yes |
| `survey_plan_4821_wrong_lot.jpg` | Lot 08 | Review: lot number **fails** | Yes (reads 08) |
| `survey_plan_4999_wrong_plan_number.jpg` | Plan No. 4999 | Review: plan number **fails** | Yes (reads 4999) |
| `survey_plan_4821_extent_mismatch.jpg` | 8.50 perches | Review: extent **fails** (outside 1%) | Autofill yes (reads 8.5); review call hit a model overload |
| `survey_plan_4821_unsigned.jpg` | Surveyor named, no signature or seal | Review: "signed or certified" should **fail** | Not verified (model overload on that call) |
| `survey_plan_4821_no_surveyor.jpg` | No surveyor at all | Surveyor field asks for manual entry; review: "signed or certified" **fails** | Yes |
| `survey_plan_4821_no_road_access.jpg` | Land-locked, no road on any boundary | Review: road access **fails** | Yes |
| `survey_plan_4821_unreadable.jpg` | Heavily blurred | Should ask for manual entry. **Known weakness:** the model misread the plan number as 4811 with 0.85 confidence, which is above the autofill threshold | Yes (shows the weakness) |
| `survey_plan_unrelated_specimen_177350.jpg` | A different plan entirely (copy of the original) | Plan number, lot and extent all **fail** | Yes (reads 177350, 12808, 230 perches) |
| `nic_different_person.png` | RUWAN DE SILVA, another number | Autofill conflicts with the typed name and number; intake: identity mismatch | Yes (reads the other person) |
| `nic_number_differs_from_form.png` | Same name, number ends 003 | Autofill conflict on the number | Yes |
| `nic_invalid_number_format.png` | Number `19901230` (8 digits) | Number is not autofilled: flagged for manual entry | Yes (confidence demoted to 0.3) |
| `nic_unreadable.png` | Heavily blurred | Nothing reliable; manual entry for all fields | Yes |
| `architectural_drawing_setback_violation.pdf` | Front 1.0 m, rear 0.5 m | Type the same values in the form: setback rule **fails** | No |
| `architectural_drawing_two_storey_needs_engineer.pdf` | 2 floors, 180 sq.m | Type the same values: submit is refused until an engineer signs | No (the refusal itself was seen in an earlier run) |
| `architectural_drawing_too_tall_and_dense.pdf` | 14 m high, 85% coverage | Type the same values: height and coverage rules **fail** | No |
| `architectural_drawing_no_scale_bar.pdf` | No scale bar | Pre-check should flag the drawing | No |
| `rates_receipt_with_arrears.png` | Rs. 48,750 arrears | Pre-check should report arrears | No |
| `blank_page.png` | Empty page | Nothing read; manual entry | Not verified (model overload); a blank page gave this result earlier |
| `corrupted_file.pdf` | Not a valid PDF | Autofill reports it could not read the file; manual entry | No |
| `unsupported_type.dwg` | File type the reader does not support | "This file type can't be read automatically" | No |
| `empty_file.pdf` | Zero bytes | Rejected as empty | No |

## Notes

- Rule checks (setbacks, height, coverage, engineer) use the numbers typed in the form, not numbers read from
  the drawing. To test those negatives, type the drawing's values into the form as well.
- The model occasionally returns "high demand" errors. Autofill and the review retry three times; a failure
  after that shows as manual entry or "needs your check", which is the intended fallback.
- For State land tests there is no permit or grant document in this set yet.
