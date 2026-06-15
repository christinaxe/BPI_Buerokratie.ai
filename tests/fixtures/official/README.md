# Official-form samples (local extraction testing)

Drop real official PDFs here to test extraction against documents that behave
like the real application (unlike the synthetic AcroForm fixtures). **Everything
in this folder except this README is git-ignored** — a passport scan is real
personal data and must never be committed.

## Minimal set (agreed scope)

| File to add | What it tests | Where to get it |
|---|---|---|
| `passport.pdf` (or `.jpg`/`.png`) | OCR + MRZ parsing → `nationality`, `date_of_birth` | Scan your own passport bio page. A clear scan of the bottom two MRZ lines is what matters most. |
| `national_visa.pdf` | AcroForm / PDF field extraction | Download the official "Antrag auf Erteilung eines nationalen Visums" from the Auswärtiges Amt and, ideally, fill a few fields in a PDF reader before saving. |

National visa form (free, official):
https://www.auswaertiges-amt.de/resource/blob/207850/f9342033f2933dc05da54151efe283db/aufenthalten-data.pdf

## Notes

- The passport MRZ is OCR'd with the English/OCR-B character set — the German
  language pack is not required for the machine zone.
- A *blank* visa form is still useful: it lets us discover the real AcroForm
  field names so we can build the field-alias map. A *partially filled* one is
  better, because it also tests reading values.
- Once the files are here, the extractor probe + tests can run against them.
