# LocalRank Agent

Run a local SEO audit in your browser. Enter a business website and choose **more calls**, **store visits** or **search visibility**. Watch the agent inspect the page, score 11 checks and turn the findings into up to three actions.

![LocalRank web app with a website form, business goal selector and bakery sample](examples/web-app.png)

[Read a sample audit](examples/report.md) · [Inspect the fixture](examples/bakery.html) · [Explore the scoring rules](src/localrank/audit.py)

## Start the web app

Python 3.11+ on macOS or Linux

```sh
git clone https://github.com/tetricai/localrank-agent.git
cd localrank-agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
localrank serve
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) and select **Try sample audit**. This runs the checks on a bundled fictional bakery page. The default setup needs no AI key. To change ports, use `localrank serve --port 8766`. Press Ctrl+C to stop the server.

For your own site, enter a public page, optionally specify the target city and select **Run audit**. The four stages reflect server events. Open **View run details** to see the completed steps. Download HTML, Markdown or JSON before starting another audit. The HTML report also offers printing and PDF export.

The app binds to the loopback interface and runs one audit at a time. It keeps no audit history on disk. Use trusted URLs on your own machine. Do not expose the server through a tunnel or a public reverse proxy. The web app inherits the URL restrictions described below, including the optional `--proxy-dns` flag.

## Enable AI planning

On Apple silicon, stop the default server and run the following commands from the same virtual environment.

```sh
python -m pip install '.[apple]'
localrank serve --model mlx:mlx-community/Qwen2.5-1.5B-Instruct-4bit
```

The app enables local MLX inference by default when configured. For a Chat Completions server, configure the endpoint as described below and run `localrank serve --model your-model`. Endpoint-based AI is off until you enable it in the form. The browser cannot select a model or read the server’s API key.

## Inspect the results

![LocalRank dashboard for a fictional bakery with conflicting phone numbers](examples/dashboard.png)

Juniper Bakery scores **75/100**. Its call link ends in 0109 while its JSON-LD number ends in 0100. Its page also lacks a meta description and a canonical link. Fix all three in a copy of the fixture and rerun the audit to see 100/100.

[Download the offline HTML demo](https://raw.githubusercontent.com/tetricai/localrank-agent/main/examples/report.html) or generate one yourself with the CLI.

```sh
localrank audit --file examples/bakery.html --html -o audit.html
```

Open `audit.html` in a browser. Expand tasks, filter the evidence or print the complete report. Completion marks last for this session only. Rerun the audit after making changes.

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

## Plan the next three tasks

Use `--goal calls`, `--goal visits` or `--goal visibility` to prioritize phone leads, store visits or search visibility. Both `--plan` and `--html` default to calls.

```sh
localrank audit --file examples/bakery.html --goal visits --json
localrank audit --file examples/bakery.html --goal visibility
```

1. Python scores the page and identifies failed checks. A clean audit skips model calls.
2. If a model is supplied, it ranks failed check IDs for the goal. The planner rejects duplicate, unknown and passed IDs. Goal rules fill empty slots and put direct blockers first. For example, a phone mismatch takes priority for calls.
3. The planner attaches a verification step to each task. If a title, heading or snippet is selected, it can request one draft for human review. The budget is two model calls per plan.
4. A failed planning call falls back to local rules with a warning. A failed draft leaves the task list intact. The agent cannot change scores or edit websites.

## Run a model locally on Apple silicon

The optional MLX backend runs in the CLI process. Allow about 900 MB for the model download on first use, plus Python dependencies. After caching the weights, set `HF_HUB_OFFLINE=1` for fully offline runs on saved HTML.

```sh
python -m pip install '.[apple]'
localrank audit --file examples/bakery.html --goal calls --html \
  --model mlx:mlx-community/Qwen2.5-1.5B-Instruct-4bit -o ai-audit.html
```

## Use a Chat Completions endpoint

Set `LOCALRANK_BASE_URL` to a trusted OpenAI-compatible service. The default is `http://127.0.0.1:11434/v1`. Hosted endpoints require HTTPS. Set `LOCALRANK_API_KEY` in your environment if required.

```sh
localrank audit --file examples/bakery.html --model your-model --goal calls --json
```

Inference requires a configured model. Planning sends the goal and failed check IDs and names. Drafting also sends the page title, H1, description, a text excerpt of up to 1,800 characters and the target city. These can contain contact details. Without planning flags, `--model` requests the original standalone copy review using those content fields and failed check names. Verify all drafts before publishing.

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
