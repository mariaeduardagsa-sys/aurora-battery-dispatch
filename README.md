# Battery Dispatch Across Two Electricity Markets

## Approach

I built a Python model to find the most profitable way to operate one battery across two electricity markets. Given the prices for the full analysis period, the model uses mixed-integer linear optimization to choose how much power to buy or sell every 30 minutes. It tracks stored energy, accounts for charging and discharging losses, and applies the battery's power limits across both markets. The battery can operate in only one direction at a time, and Market 2 commitments stay fixed for the full hour.

## Setup

The reference run used Python 3.15 on Windows. From the repository root, create a virtual environment and install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "openpyxl==3.1.5" "scipy==1.18.1"
```

Place the two Excel files supplied with the exercise in `data/raw/`:

- `Attachment 1.xlsx` contains the battery specifications.
- `Attachment 2.xlsx` contains the half-hourly and hourly market prices.

## Reproduce the reference run

From the repository root, run:

```powershell
.\.venv\Scripts\python.exe -m src.battery_dispatch.cli --battery-file "data/raw/Attachment 1.xlsx" --prices-file "data/raw/Attachment 2.xlsx" --start 2018-01-01 --end 2018-01-08 --output "outputs/weekly-dispatch.csv"
```

The end date is exclusive, so this command covers 1–7 January 2018. It prints the results for all three market scenarios. With `--output`, it also exports the dispatch for the scenario with both markets available.

## Reference results

| Scenario | Trading profit |
| --- | ---: |
| Market 1 only | £880.62 |
| Market 2 only | £1,048.62 |
| Both markets | £1,239.64 |

Access to both markets increased trading profit by **£191.02 (18.2%)** compared with Market 2 alone, the better single-market scenario. The exported dispatch contains 336 half-hour records. Their profits add up to £1,239.64 when rounded to two decimal places.

In the CSV, positive net power means a sale and negative net power means a purchase. `end_energy_mwh` records the energy stored at the end of the interval, and `profit_gbp` records the interval's contribution to trading profit.

## Model assumptions

- The battery is a price taker and starts and ends the analysis period empty.
- The battery can charge and discharge at up to 2 MW, has 4 MWh of storage, and has 95% efficiency in each direction.
- The solver knows the prices for the full analysis period. The result is a historical benchmark under that assumption.
- Trading profit includes electricity purchases and sales. Capital costs, fixed operating costs, and battery degradation are outside the calculation.