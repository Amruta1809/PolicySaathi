# PolicySaathi

Educational health-insurance comparison MVP for Indian health plans. A React frontend uses a Python API and PostgreSQL-backed plan data with transparent, rule-based scoring. It is not an insurance purchase or advisory tool.

## Run locally

Install the Python dependencies and set the PostgreSQL connection string in the backend terminal:

```powershell
python -m pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://policysaathi_app:URL_ENCODED_PASSWORD@localhost:5432/policysaathi"
python migrate_to_postgres.py
python -m uvicorn api:api --reload --host 127.0.0.1 --port 8000
```

Run the import command once for a new database or again when you intentionally want to refresh the plan and claim-ratio tables from CSV. It replaces the contents of those tables.

In a second terminal, install the frontend dependencies once and start the React development server:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open the local URL Vite prints in the terminal. Replace `URL_ENCODED_PASSWORD` with the app database user's password, URL-encoding reserved characters (`@` becomes `%40`). Keep credentials in environment variables rather than committing them. `DATABASE_URL` applies only to the backend terminal; set it again whenever you open a new one.

The previous Streamlit interface is still available with `python -m streamlit run app.py`. The React app uses the same PostgreSQL data and Python comparison/chat logic. Policy PDFs and the local vector store remain unchanged.

The app has a profile form, comparison results, beginner-friendly explanations of common insurance terms, and an optional AI chat for questions about the plans in the local dataset. It does not display customer-review ratings unless a verified review source is added to the dataset.

Set your OpenRouter key and, optionally, a different supported chat model in the **backend terminal** before starting the React API:

```powershell
$env:OPENROUTER_API_KEY = "your-api-key"
$env:OPENROUTER_MODEL = "openai/gpt-4o-mini"
$env:DATABASE_URL = "postgresql://policysaathi_app:URL_ENCODED_PASSWORD@localhost:5432/policysaathi"
python -m uvicorn api:api --reload --host 127.0.0.1 --port 8000
```

The React frontend does not read or store the OpenRouter key. Keep secrets in the backend environment, restart Uvicorn after changing them, and do not add API keys to source files or commit them to Git.

The model is instructed to use the available plan data only. Treat its answers as educational summaries, not verified coverage or personalised quotes. If a fact is not in the dataset, verify it with the insurer.

To run the previous Streamlit interface instead:

```powershell
$env:OPENROUTER_API_KEY = "your-api-key"
$env:OPENROUTER_MODEL = "openai/gpt-4o-mini"
$env:DATABASE_URL = "postgresql://policysaathi_app:URL_ENCODED_PASSWORD@localhost:5432/policysaathi"
python -m streamlit run app.py
```

The insurer-level claim-settled ratios transcribed from Policybazaar are stored separately in `insurer_claim_settled_ratios.csv` for FY2025-26 and FY2024-25. They are displayed separately from the existing CSR values, are not used in plan scoring, and should not be treated as plan-specific claim outcomes. Verify the source's metric definition and reporting period before relying on or comparing these figures. The IFFCO-Tokio FY2025-26 value is left blank because the supplied table labels its value as FY-25.

## Data rules

- PostgreSQL is the runtime source for plan and insurer claim-ratio data. Populate or refresh it from the three plan CSVs and `insurer_claim_settled_ratios.csv` with `python migrate_to_postgres.py`.
- Recommendations and plan context are restricted to an exact, case-insensitive city match. The supplied records currently cover Pune only; other cities return no plans until city-specific data is added.
- Only `verified` records are shown. The ₹8 lakh CSV is currently empty because the supplied PDFs mention ₹8 lakh only in claim illustrations, not as a listed base cover.
- The ₹10 lakh CSV contains three plans with a documented ₹10 lakh sum-insured option. Premiums are blank where no matching quote was verified.
- Premium is displayed only when the dataset has a matching verified value.

## Tests

Run the tests with:

```powershell
python -m unittest discover -s tests
```
