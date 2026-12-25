# TCG Tracker – AWS Backend

Serverless backend for the **TCG Price Tracker**.  
Saves daily TCG card prices from [TCGCSV](https://tcgcsv.com), stores them in DynamoDB, serves them through REST endpoints, and hosts the website through CloudFront.

The website is at [d27sz834teobgn.cloudfront.net](https://d27sz834teobgn.cloudfront.net). It is built using React, TypeScript, CSS, React Query, React Router, and Recharts.

You can find the frontend source code and documentation here:  
[tcg-tracker-fe](https://github.com/riic10/tcg-tracker-fe)

---

## Architecture

```mermaid
flowchart TD
  A[React Frontend] -->|Site and API Requests| B[CloudFront CDN]
  A -->|Image Requests| I[TCGplayer CDN]

  B -->|Site files| C[S3 - Site Files]
  B -->|"/api/*"| D(API Gateway)

  D --> E[API Lambda]
  E --> F[DynamoDB - single table]

  subgraph Daily Ingest
    G[EventBridge - 21:00 and 23:00 UTC] --> H[Ingest Lambda]
    T[TCGCSV] -->|Products and prices| H
    H --> F
    H -->|On failure| S[SNS - Email Alert]
  end
```

---

## Ingest Workflow

1. **EventBridge** triggers the **ingest Lambda** at 21:00 and 23:00 UTC.
2. The run stops if the latest TCGCSV update is already saved.
3. For each set in `config/tracked_sets.json`:
   - Download products and prices.
   - Drop sealed products and online code cards.
   - Read the prices from 7 days earlier and calculate the change.
   - Write the set row and three rows per card.
4. If a set fails, the rest are still saved. Lambda retries the run twice, then **SNS** sends an email.

Running the same day twice overwrites rows instead of duplicating them.  
Prices from the year before launch were loaded once from TCGCSV's archives with `scripts/backfill.py`.

---

## DynamoDB (single-table)

| Item Type          | PK                   | SK                   | Notes                                    |
| ------------------ | -------------------- | -------------------- | ---------------------------------------- |
| **Game**           | `GAMES`              | `GAME#{category_id}` | game name                                |
| **Set**            | `GAME#{category_id}` | `SET#{group_id}`     | set metadata                             |
| **Card (in set)**  | `SET#{group_id}`     | `CARD#{product_id}`  | card metadata + latest price             |
| **Card (details)** | `CARD#{product_id}`  | `META`               | same data, looked up by card ID          |
| **Card (history)** | `CARD#{product_id}`  | `PRICE#{YYYY-MM-DD}` | price snapshot                           |
| **Ingest status**  | `INGEST`             | `STATUS`             | last TCGCSV update that was fully saved  |

Queries:

- **All games:** PK = `GAMES`
- **All sets in game:** PK = `GAME#{category_id}`
- **All cards in set:** PK = `SET#{group_id}`
- **One card:** PK = `CARD#{product_id}` + SK = `META`
- **Price history of card:** PK = `CARD#{product_id}` + SK = `between('PRICE#{start}', 'PRICE#~')`, or `begins_with('PRICE#')` for `all`

---

## API Endpoints

One Lambda serves every endpoint. The last column is the function in `functions/api/tcg_api/handler.py`.  
Response fields and errors are described in [docs/api.md](docs/api.md).

| Method | Path                                  | Description                            | Function    |
| ------ | ------------------------------------- | -------------------------------------- | ----------- |
| `GET`  | `/api/games`                          | All tracked games                      | **games**   |
| `GET`  | `/api/games/{categoryId}/sets`        | All tracked sets for a game            | **sets**    |
| `GET`  | `/api/sets/{groupId}/cards`           | Latest data for every card in a set    | **cards**   |
| `GET`  | `/api/cards/{productId}`              | Latest data for one card               | **card**    |
| `GET`  | `/api/cards/{productId}/history?range=2w` | Daily prices for a card (`2w`, `3m`, `1y`, or `all`) | **history** |

---

## Site and Images (S3 + CloudFront)

- The site bucket is **private**; CloudFront OAC serves public requests.
- `/api/*` goes to API Gateway. Everything else goes to S3.
- A CloudFront function returns `index.html` for page addresses, so any page can be opened directly.
- Card images are not stored. They load from TCGplayer's CDN.
- The frontend repo deploys itself with GitHub Actions. It signs in to AWS through **OIDC**, so no AWS keys are stored in GitHub, and its role can only list and upload files in the site bucket.

---

## Cost Optimization Highlights

- **Single-table DynamoDB** avoids cross-table queries.
- Only **three writes per card per day** (set listing + details + history).
- The second daily run writes nothing if the first one succeeded with the same update.
- **CloudFront** caches API responses (1 hour); **React Query** caches them on the frontend (30 min).

---

## Tech Stack

| Layer          | Tools                      |
| -------------- | -------------------------- |
| Ingest         | Python 3.14, Requests      |
| Compute        | AWS Lambda                 |
| Data           | DynamoDB, S3               |
| API            | API Gateway                |
| Scheduling     | EventBridge                |
| Alerts         | SNS                        |
| CDN            | CloudFront                 |
| Infrastructure | AWS CDK (TypeScript)       |
| Testing        | pytest, moto, Jest         |
| CI             | GitHub Actions             |

---

## Repo Structure

```
.github/workflows/    # CI
config/
└── tracked_sets.json # Games and sets to save
docs/
└── api.md            # API reference
functions/
├── api/              # Read API
├── ingest/           # Daily price ingest
└── shared/           # Table keys and config
infra/                # CDK stacks and tests
scripts/
└── backfill.py       # One-time load of past prices
tests/                # Python tests
pyproject.toml
README.md
.gitignore
```

---

## Author

**Eric Ko**  
GitHub: [@riic10](https://github.com/riic10)
