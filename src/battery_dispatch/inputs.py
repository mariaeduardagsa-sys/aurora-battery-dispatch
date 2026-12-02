from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook


@dataclass(frozen=True)
class BatterySpec:
    max_charge_mw: float
    max_discharge_mw: float
    capacity_mwh: float
    charge_efficiency: float
    discharge_efficiency: float


@dataclass(frozen=True)
class PriceInterval:
    start: datetime
    market_1_gbp_per_mwh: float
    market_2_gbp_per_mwh: float


def read_battery_spec(workbook_path: Path) -> BatterySpec:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)

    try:
        sheet = workbook["Data"]
        parameters = dict(
            sheet.iter_rows(min_row=2, max_col=2, values_only=True)
        )
    finally:
        workbook.close()

    return BatterySpec(
        max_charge_mw=parameters["Max charging rate"],
        max_discharge_mw=parameters["Max discharging rate"],
        capacity_mwh=parameters["Max storage volume"],
        charge_efficiency=1 - parameters["Battery charging efficiency"],
        discharge_efficiency=1 - parameters["Battery discharging efficiency"],
    )


def read_prices(
    workbook_path: Path,
    sheet_name: str,
    start: datetime,
    end: datetime,
) -> dict[datetime, float]:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    prices = {}

    try:
        sheet = workbook[sheet_name]

        for timestamp, price in sheet.iter_rows(
            min_row=2, max_col=2, values_only=True
        ):
            if timestamp is None or not start <= timestamp < end:
                continue

            if timestamp in prices:
                raise ValueError(f"Duplicate timestamp in {sheet_name}: {timestamp}")

            prices[timestamp] = price
    finally:
        workbook.close()

    return prices


def read_market_prices(
    workbook_path: Path,
    start: datetime,
    end: datetime,
) -> list[PriceInterval]:
    if start >= end:
        raise ValueError("Start must be before end.")

    for boundary in (start, end):
        if boundary != boundary.replace(minute=0, second=0, microsecond=0):
            raise ValueError("Start and end must be on whole-hour boundaries.")

    market_1_prices = read_prices(workbook_path, "Half-hourly data", start, end)
    market_2_prices = read_prices(workbook_path, "Hourly data", start, end)

    intervals = []
    timestamp = start

    while timestamp < end:
        hour_start = timestamp.replace(minute=0)

        if timestamp not in market_1_prices:
            raise ValueError(f"Missing Market 1 price at {timestamp}")
        if hour_start not in market_2_prices:
            raise ValueError(f"Missing Market 2 price at {hour_start}")

        intervals.append(
            PriceInterval(
                start=timestamp,
                market_1_gbp_per_mwh=market_1_prices[timestamp],
                market_2_gbp_per_mwh=market_2_prices[hour_start],
            )
        )
        timestamp += timedelta(minutes=30)

    return intervals


if __name__ == "__main__":
    data_dir = Path("data") / "raw"
    battery = read_battery_spec(data_dir / "Attachment 1.xlsx")

    print(f"Maximum charging power: {battery.max_charge_mw} MW")
    print(f"Maximum discharging power: {battery.max_discharge_mw} MW")
    print(f"Storage capacity: {battery.capacity_mwh} MWh")
    print(f"Charging efficiency: {battery.charge_efficiency:.0%}")
    print(f"Discharging efficiency: {battery.discharge_efficiency:.0%}")

    start = datetime(2018, 1, 1)
    end = datetime(2018, 1, 8)
    intervals = read_market_prices(data_dir / "Attachment 2.xlsx", start, end)

    print(f"Aligned intervals: {len(intervals)}")
    for interval in intervals[:2]:
        print(
            f"{interval.start:%H:%M} | "
            f"Market 1: {interval.market_1_gbp_per_mwh:.2f} GBP/MWh | "
            f"Market 2: {interval.market_2_gbp_per_mwh:.2f} GBP/MWh"
        )