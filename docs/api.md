# Read API

All endpoints are `GET`, live under `/api` on the same domain as the site, and return JSON. No sign-in is needed.

| Endpoint | Returns |
|---|---|
| `/api/games` | A list of [games](#game) |
| `/api/games/{categoryId}/sets` | A list of [sets](#set) |
| `/api/sets/{groupId}/cards` | A list of [cards](#card) |
| `/api/cards/{productId}` | One [card](#card) |
| `/api/cards/{productId}/history?range=3m` | A list of [daily prices](#daily-price), oldest first |

Apart from the price history, lists come in no particular order. The site sorts them.

## Objects

Fields marked "optional" are left out when there is no value. They are never `null` or zero.

### Game

| Field | Type | |
|---|---|---|
| `categoryId` | number | |
| `name` | string | |

### Set

| Field | Type | |
|---|---|---|
| `groupId` | number | |
| `categoryId` | number | |
| `name` | string | |
| `abbreviation` | string | optional |
| `releaseDate` | string | `YYYY-MM-DD` |

### Card

| Field | Type | |
|---|---|---|
| `productId` | number | |
| `groupId` | number | |
| `categoryId` | number | |
| `name` | string | |
| `number` | string | optional, such as `001/131` |
| `rarity` | string | optional |
| `imageUrl` | string | optional |
| `productUrl` | string | optional, the card's TCGplayer page |
| `prices` | [prices](#prices) | the latest known prices |
| `priceDate` | string | `YYYY-MM-DD`, the day `prices` is from |
| `change7d` | object | optional, percent change in market price by version, such as `{"Normal": 25.0}` |

### Daily price

| Field | Type | |
|---|---|---|
| `date` | string | `YYYY-MM-DD`, in UTC |
| `prices` | [prices](#prices) | |

Days with no prices are left out of the list.

### Prices

Prices in US dollars, by version. Version names come from TCGplayer and differ between games. `market` and `low` are both numbers and both optional.

```json
{
  "Normal": { "market": 0.1, "low": 0.01 },
  "Reverse Holofoil": { "market": 0.13 }
}
```

## History ranges

`range` is required and counts back from today in UTC.

| `range` | Days |
|---|---|
| `2w` | 14 |
| `3m` | 90 |
| `1y` | 365 |
| `all` | Everything saved |

A card that exists but has no prices in the range returns an empty list.

## Errors

Errors return `{ "error": "a short message" }`.

| Status | When |
|---|---|
| 400 | `range` is missing or not one of the values above |
| 404 | The game, set or card does not exist, or its ID is not a number |
| 500 | Something went wrong on the server |
