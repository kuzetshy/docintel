# Sample data

`samples/` holds 20 documents used by the tests and the demo.

| Files | Origin |
|---|---|
| `gdpr.md`, `eu-ai-act.md` | EUR-Lex, (c) European Union, reuse authorised under Commission Decision 2011/833/EU |
| `nist-ai-rmf.pdf` | NIST AI 100-1, https://doi.org/10.6028/NIST.AI.100-1, a work of the US government |
| everything else | synthetic, made by `scripts/generate_samples.py`; all names and figures are invented |

Regenerate the synthetic files: `uv run python scripts/generate_samples.py`
