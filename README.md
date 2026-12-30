# LocalRank Agent

**Which phone number will a customer call?** A business website can show one number in its structured data and send mobile visitors to another. LocalRank checks both, shows the discrepancy and lists what to verify first.

[Read the sample audit](examples/report.md) · [Inspect the sample HTML](examples/bakery.html) · [See the scoring rules](src/localrank/audit.py)

A Python CLI for developers and local marketers. Run 11 checks against one page, export Markdown for a client or JSON for a workflow, and optionally ask a language model to review the copy. The checklist runs without an API key.

## Run the demo

Python 3.11+ on macOS or Linux

```sh
git clone https://github.com/tetricai/localrank-agent.git
cd localrank-agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
localrank audit --file examples/bakery.html
```

The fictional Juniper Bakery scores **75/100**. Its call link ends in 0109 while its JSON-LD number ends in 0100. Its page also lacks a meta description and a canonical link. Fix all three in a copy of the fixture and rerun the command to see 100/100.

## Audit your website

Replace the example address and city with your own.

```sh
localrank audit https://example.org --city Portland -o report.md
localrank audit https://example.org --city Portland --json
localrank audit --help
```

Output goes to stdout by default. The CLI refuses to overwrite an existing output file. Each JSON check has a name, weight, pass flag, evidence and a suggested fix. Use the fix only when `passed` is false.

## How the score works

| Signals | Points |
| --- | ---: |
| No noindex directive in robots or googlebot meta tags | 15 |
| Phone in JSON-LD or a call link, with matching digits when both exist | 15 |
| Address or service area in structured data, or an address element | 15 |
| Target city in the title, H1 or page text | 10 |
| Business name in JSON-LD or Open Graph | 10 |
| Recognized LocalBusiness type in JSON-LD | 10 |
| Title, one nonempty H1, meta description, canonical URL and mobile viewport | 5 each |

The score adds the weights of passed checks. The weights reflect this project's priorities. Use the evidence to decide which changes apply to the business. A perfect score does not predict rankings.

## Optional AI copy review

Use a local or hosted OpenAI-compatible Chat Completions endpoint. The default base URL is `http://127.0.0.1:11434/v1`. Start your own model server first and replace the model name below. Hosted endpoints require HTTPS. Set `LOCALRANK_API_KEY` in your environment if required.

```sh
export LOCALRANK_BASE_URL=http://127.0.0.1:11434/v1
localrank audit --file examples/bakery.html --model your-model
```

Only `--model` enables this request. The endpoint receives the page title, H1, description, a text excerpt of up to 1,800 characters, the target city and the names of failed checks. These fields can contain contact details. Use a trusted endpoint and review its suggestions before publishing. The model cannot change the score. An unavailable model produces a warning alongside the audit.

## Scope and limitations

- LocalRank reads the initial HTML of one public HTTP(S) URL or a saved file up to 2 MB. JavaScript rendering, HTTP indexing headers, Google Business Profile data and ranking measurements are outside this version.
- The first recognized local business takes precedence over Organization. Multiple locations, unsupported schema types, relative canonical links in offline files and phone extensions may require manual verification. The city check uses a case-insensitive substring.
- Use trusted input URLs in a local terminal. DNS checks reject nonpublic addresses by default, including on redirects. They do not isolate untrusted clients. Avoid exposing the CLI directly as a public fetch service.
- If your own VPN uses synthetic DNS addresses in `198.18.0.0/15`, add `--proxy-dns` for HTTPS hostnames.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

The tests use saved HTML and simulated model responses. They run offline and verify the sample report, scoring, redirects and model failure handling.
