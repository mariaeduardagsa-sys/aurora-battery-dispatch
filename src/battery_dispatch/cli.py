import argparse
import csv
from datetime import date, datetime, time
from pathlib import Path

from .inputs import read_battery_spec, read_market_prices
from .optimizer import (
    CHARGE_M1,
    CHARGE_M2,
    DISCHARGE_M1,
    DISCHARGE_M2,
    END_ENERGY,
    calculate_interval_profit_gbp,
    optimize_dispatch,
)

def main() -> None:
    parser = argparse.ArgumentParser(description="Optimize battery dispatch.")
    parser.add_argument(
        "--battery-file", type=Path, required=True
    )
    parser.add_argument("--prices-file", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True, help="End date (exclusive), in YYYY-MM-DD format.")
    
    parser.add_argument(
        "--output", type=Path, help="CSV path for the dispatch when both markets are available."
    )
    
    args = parser.parse_args()
    
    battery = read_battery_spec(args.battery_file)
    intervals = read_market_prices(
        args.prices_file,
        start=datetime.combine(args.start, time.min),
        end=datetime.combine(args.end, time.min)
    )
    
    _, market_1_profit = optimize_dispatch(intervals, battery, enable_market_2=False)
    _, market_2_profit = optimize_dispatch(intervals, battery, enable_market_1=False)
    both_markets_dispatch, both_markets_profit = optimize_dispatch(intervals, battery)
    uplift = both_markets_profit - max(market_1_profit, market_2_profit)
    
    print(f"Half-hour intervals: {len(intervals)}")
    print(f"Market 1 only: {market_1_profit:,.2f} GBP")
    print(f"Market 2 only: {market_2_profit:,.2f} GBP")
    print(f"Both markets: {both_markets_profit:,.2f} GBP")
    print(f"Uplift over the best single market: {uplift:,.2f} GBP")
    
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        
        with args.output.open("w", newline="", encoding="utf-8") as output_file:
            writer = csv.writer(output_file)
            writer.writerow(
                [
                    "interval_start",
                    "market_1_net_power_mw",
                    "market_2_net_power_mw",
                    "end_energy_mwh",
                    "profit_gbp"
                ]
            )
            for interval, row in zip(intervals, both_markets_dispatch):
                market_1_net_mw = row[DISCHARGE_M1] - row[CHARGE_M1]
                market_2_net_mw = row[DISCHARGE_M2] - row[CHARGE_M2]
                profit_gbp = calculate_interval_profit_gbp(
                    interval, market_1_net_mw, market_2_net_mw
                )
                
                writer.writerow([
                    interval.start.isoformat(sep=" ", timespec="minutes"),
                    market_1_net_mw,
                    market_2_net_mw,
                    row[END_ENERGY],
                    profit_gbp
                ])
        
        print(f"Dispatch CSV written to {args.output}")
    
if __name__ == "__main__":
    main()