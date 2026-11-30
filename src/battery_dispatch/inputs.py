from datetime import datetime, timedelta
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

@dataclass(frozen=True)
class BatterySpec:
    max_charge_mw: float
    max_discharge_mw: float
    capacity_mwh: float
    charge_efficiency: float
    discharge_efficiency: float

def read_battery_spec(workbook_path: Path) -> BaterrySpec:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    
    try:
        battery_sheet = workbook['Data']
        parameters = dict(battery_sheet.iter_rows(min_row=2, max_col=2, values_only=True))
    finally:
        workbook.close()
    
    return BatterySpec(
        max_charge_mw= parameters["Max charging rate"],
        max_discharge_mw= parameters["Max discharging rate"],
        capacity_mwh= parameters["Max storage volume"],
        charge_efficiency= 1 - parameters["Battery charging efficiency"],
        discharge_efficiency= 1 - parameters["Battery discharging efficiency"]
    )

def read_prices(
    workbook_path: Path, sheet_name: str, start: datetime, end: datetime
) -> dict[datetime, float]:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    prices = {}
    
    try:
        sheet = workbook[sheet_name]
        
        for timestamp, price in sheet.iter_rows(min_row=2, max_col=2, values_only=True):
            if timestamp is None or not start <= timestamp < end:
                continue
            if timestamp in prices:
                raise ValueError(f"Duplicate timestamp in {sheet_name}: {timestamp}")
            
            prices[timestamp] = price

    finally:
        workbook.close()

    return prices

if __name__ == "__main__":
    workbook_path = Path("data") / "raw" / "Attachment 1.xlsx"
    battery = read_battery_spec(workbook_path)
    
    print(f"Maximum charging power: {battery.max_charge_mw} MW")
    print(f"Maximum discharging power: {battery.max_discharge_mw} MW")
    print(f"Storage capacity: {battery.capacity_mwh} MWh")
    print(f"Charging efficiency: {battery.charge_efficiency:.0%}")
    print(f"Discharging efficiency: {battery.discharge_efficiency:.0%}")
    
    prices_path = Path("data") / "raw" / "Attachment 2.xlsx"
    start = datetime(2018, 1, 1)
    end = datetime(2018, 1, 8)
    
    market_1_prices = read_prices(prices_path, "Half-hourly data", start, end)
    market_2_prices = read_prices(prices_path, "Hourly data", start, end)
    
    timestamp = start
    while timestamp < end:
        hour_start = timestamp.replace(minute=0)
        
        if timestamp not in market_1_prices:
            raise ValueError(f"Missing market 1 price at {timestamp}")
        if hour_start not in market_2_prices:
            raise ValueError(f"Missing market 2 price at {hour_start}")
        
        timestamp += timedelta(minutes=30)
    
    print(f"Market 1 intervals: {len(market_1_prices)}")
    print(f"Market 2 intervals: {len(market_2_prices)}")
    print(f"First market 2 price: {market_2_prices[start]:.2f} GBP/MWh")