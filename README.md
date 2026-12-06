# TFT Dashboard: Ignition 8.1 Vision

A Teamfight Tactics stats dashboard built in **Inductive Automation Ignition 8.1.36 (Vision module)**.
A gateway script polls the Riot Games API, writes the results into Ignition tags, and a Vision window
displays them the same way a plant HMI displays PLC data.

![Dashboard](com.inductiveautomation.vision/windows/TFT_Dashboard/thumbnail.png)

## Features

- **Ranked stats**: tier, division, LP, average placement, top-4 rate
- **Match history**: last 20 games in a Power Table, rows colored green (top 4) or red (bottom 4) with `configureCell`
- **In-game trait names**: internal trait IDs mapped to display names with Riot's Data Dragon, cached in memory
- **LP graph**: rank converted to a single score (400 per tier, 100 per division, plus LP) and recorded by the **Tag Historian** to a SQLite database, then shown on an Easy Chart
- **Alarms**: "Data Not Updating" (API error) and "Losing Streak" (3+ bottom-4 games), shown in an Alarm Status Table
- **Refresh button**: a One-Shot Button sets a command tag; a gateway Tag Change script runs the update and resets the tag (command/handshake pattern), using `try/finally` so the handshake always completes

## How it is structured

| Layer | Plant equivalent | Here |
|---|---|---|
| Data source | Field devices | Riot Games API |
| Logic | PLC | Gateway Timer + Tag Change scripts (`ignition/script-python/TFT/code.py`) |
| Data | PLC tags | Memory tags in `[default]TFT/` |
| HMI | Operator screen | Vision window `TFT_Dashboard` |
| History | Historian | Tag Historian → SQLite |

## Setup

1. Install Ignition 8.1.36 (Standard Edition trial is fine).
2. Create a project and copy this repo's folders into `data/projects/<your project>/`, or import the resources in the Designer.
3. Tags are **not** stored in the project. Import `tags/TFT_tags.json` in the Designer's Tag Browser (Import Tags → Direct import).
4. Create a SQLite database connection named `History` on the gateway (used by the Tag Historian).
5. Put your Riot development key in `[default]TFT/ApiKey`, and your Riot ID in `GameName` / `TagLine`.
6. Gateway Events:
   - Timer (300000 ms): `import TFT` then `TFT.update()`
   - Tag Change on `[default]TFT/RefreshCmd`: runs the update, then resets the tag in a `finally` block

> The API key is stored only in a gateway tag and is never committed to this repo.
