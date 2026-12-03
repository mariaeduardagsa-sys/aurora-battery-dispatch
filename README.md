# Battery Dispatch Across Two Electricity Markets

## Approach

I built a Python package to estimate how much a battery could earn by trading across two electricity markets. Given the prices for the full analysis period, the model uses mixed-integer linear optimization to choose when to charge or discharge and how much power to trade in each market. It tracks stored energy, accounts for efficiency losses, and applies the battery's power limits across both markets. Market 1 decisions can change every 30 minutes, while Market 2 commitments stay fixed for the full hour.

## Setup

Use Python 3.15 to reproduce the reference run on Windows. From the repository root, create a virtual environment and install the package:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
```

Place the two Excel files supplied with the exercise in `data/raw/`:

- `Attachment 1.xlsx` contains the battery specifications.
- `Attachment 2.xlsx` contains the half-hourly and hourly market prices.

## Reproduce the reference run

From the repository root, run:

```powershell
.\.venv\Scripts\battery-dispatch.exe `
    --battery-file "data/raw/Attachment 1.xlsx" `
    --prices-file "data/raw/Attachment 2.xlsx" `
    --start 2018-01-01 `
    --end 2018-01-08 `
    --output "outputs/weekly-dispatch.csv"
```

The end date is exclusive, so the command covers 1–7 January 2018. It prints trading profit for each market on its own and for both markets together. The optional `--output` flag writes the dispatch for the two-market scenario to CSV.

## Reference results

| Scenario | Trading profit |
| --- | ---: |
| Market 1 only | £880.62 |
| Market 2 only | £1,048.62 |
| Both markets | £1,239.64 |

Access to both markets increased trading profit by **£191.02 (18.2%)** compared with Market 2 alone, the better single-market scenario that week.

The dispatch CSV contains **336 half-hour records**. Positive net power means the battery sold electricity, and negative net power means it bought electricity. `end_energy_mwh` gives the energy stored at the end of each interval. The sum of `profit_gbp` across all intervals rounds to **£1,239.64**.

## Model assumptions

- The battery is a price taker. Its trades leave the input prices unchanged.
- The charge and discharge limits are 2 MW each, shared across both markets. The battery can charge or discharge in any given interval, or remain idle.
- The battery can store up to 4 MWh and has 95% efficiency in each direction. It starts and ends the analysis period empty.
- The solver knows the prices for the full period. The result is a historical benchmark under that assumption.
- Trading profit is electricity sales revenue minus electricity purchase costs. Capital costs, fixed operating costs, and battery degradation are outside the calculation.

## Video walkthrough

[Watch the video on YouTube](https://youtu.be/l2vKttXAfwk)

I explain how the battery trades across the two markets, run the Python model live, and use the exported CSV to walk through the battery’s decisions.
