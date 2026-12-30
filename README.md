# LocalRank Agent

Find businesses by industry and city, or run a local SEO audit in your browser. Enter a business website and choose **more calls**, **store visits** or **search visibility**. Compare up to three competitor pages, check public Google listing details and turn 11 checks into up to three actions.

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

Open [127.0.0.1:8765](http://127.0.0.1:8765/) and select **Try sample audit**. This compares three bundled fictional bakeries and checks a sample listing. It makes no Google requests. The default setup needs no AI key. To change ports, use `localrank serve --port 8766`. Press Ctrl+C to stop the server.

For your own site, enter a public page, optionally specify the target city and select **Run audit**. The progress panel follows server events. Open **View run details** to see the completed steps. Download HTML, Markdown or JSON before starting another audit. The HTML report also offers printing and PDF export.

The app binds to the loopback interface and runs one audit at a time. It keeps no audit history on disk. Use trusted URLs on your own machine. Do not expose the server through a tunnel or a public reverse proxy. The web app inherits the URL restrictions described below, including the optional `--proxy-dns` flag.

## Find local leads

Open [Lead finder](http://127.0.0.1:8765/leads) in the running app. Choose one of 20 industries and enter a city with its state or country. Select a 3, 7 or 15 km radius and a limit of 3, 5 or 10 businesses. **Try bakery sample** uses three fictional businesses without a directory request.

![Lead finder with fictional bakery results, a ranked checklist and an editable outreach draft](examples/lead-finder.png)

1. [Photon](https://photon.komoot.io/) resolves the city. Check the returned location for ambiguous names. An [Overpass](https://overpass-api.de/) query looks for matching businesses with a website near that point. Results may include nearby towns, omit businesses or contain outdated URLs. They are a sample, not a comprehensive directory.
2. LocalRank removes duplicate website hosts and reads one public page per business. **Opportunity** is 100 minus the page score. A larger number means more checklist points were missed. It does not measure revenue or buying intent. A failed or unreadable page has no score or draft.
3. The optional model selects a failed check by ID. It receives issue names and IDs only. Without a model, the highest-weight missed check is used. A template combines the business name, website, city and finding with a specific offer. Pages with all checks passed get no draft.
4. Review the map entry and website. Edit the subject and message, replace the signature and choose **Export CSV** before leaving the page. Nothing is sent. No email addresses are collected.

### Export from the terminal

```sh
localrank leads --demo -o sample.csv
localrank leads --industry Dentist --city "Los Angeles, CA" --radius 7 --limit 3 -o dentists.csv
```

Add `--model` for AI prioritization or `--proxy-dns` if required by your VPN. The command refuses to overwrite existing files. CSV exports include source links and attribution. Values starting with spreadsheet formula characters are prefixed with an apostrophe.

Live searches contact Photon with the city, Overpass with a category and coordinates, and the listed websites. Use the public services for small interactive searches. If the directory is busy, try later. Set `LOCALRANK_OVERPASS_URL` to your own HTTPS interpreter endpoint for a custom setup.

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the Open Database License (ODbL).

## Compare websites

Choose **Competitor sites**, enter up to three URLs for comparable business pages and save. Specify the target city for consistent results. Without one, the primary page’s detected city is used when available. Otherwise each page can use its own location.

![Comparison report showing page scores, shared gaps and listing discrepancies](examples/comparison.png)

[Download the fictional comparison report](https://raw.githubusercontent.com/tetricai/localrank-agent/main/examples/comparison.html) and open it locally. Juniper Bakery scores 75, Clover Bakehouse scores 95 and Oak & Rye scores 70. Expand **Compare all 11 checks** to see exactly where the pages differ.

- Differences measure checklist points relative to the primary page. They do not measure Google rankings or traffic.
- Competitors are supplied by the user. For each missed check, the report counts how many comparison pages passed. The top gap favors more competitors, then higher weight.
- Failed pages are excluded. Pages with the same hostname and path after dropping www, trailing slashes, query and fragment count once. Use distinct paths for branch comparisons.
- Competitor and listing data stay separate from the primary score and the AI prompts.

```sh
localrank audit https://example.org --city Portland --compare https://example.com --compare https://example.net --html -o comparison.html
```

## Check a Google listing

Choose **Google listing** and enter the public name, phone, address or service area, and website. Empty fields remain unverified. The report compares normalized text, phone digits and website hostnames. If the website’s call link conflicts with structured data, review the number even if the listing matches one source. Check abbreviations, country codes and tracking numbers manually.

For the CLI, use a JSON file with any of `name`, `phone`, `address` and `website`.

```sh
localrank audit --file examples/bakery.html --listing examples/listing.json
```

**Optional live lookup.** Set `GOOGLE_PLACES_API_KEY` in the server environment and restart the server. Select **Google Maps · Place ID** in the listing dialog and supply the exact Place ID for that branch, or use `--place-id` in the CLI. Each submitted lookup requests public details through [Google Place Details](https://developers.google.com/maps/documentation/places/web-service/place-details) and may incur charges. Check applicable terms before sharing reports. The server never sends the key to the browser. This feature does not access owner analytics or edit listings. If the lookup fails, the report keeps the website audit and shows a warning.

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

- LocalRank reads initial HTML, up to 2 MB per page. It supports one primary website or saved file plus three optional public competitor URLs. JavaScript rendering, HTTP indexing headers and ranking measurements are outside this version.
- The first recognized local business takes precedence over Organization. Multiple locations, unsupported schema types, relative canonical links in offline files and phone extensions may require manual verification. The city check uses a case-insensitive substring.
- Use trusted input URLs in a local terminal. DNS checks reject nonpublic addresses by default, including on redirects. They do not isolate untrusted clients. Avoid exposing the CLI directly as a public fetch service.
- If your own VPN uses synthetic DNS addresses in `198.18.0.0/15`, add `--proxy-dns` for HTTPS hostnames.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

The tests use saved HTML and simulated model responses. They run offline and verify the sample report, scoring, redirects and model failure handling.
