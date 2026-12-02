from datetime import datetime
from math import isclose
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

from .inputs import BatterySpec, PriceInterval, read_battery_spec, read_market_prices


INTERVAL_HOURS = 0.5
CHARGE_M1, CHARGE_M2, DISCHARGE_M1, DISCHARGE_M2, END_ENERGY, CHARGE_MODE = range(6)
VARIABLES_PER_INTERVAL = 6


def calculate_end_energy_mwh(
    start_energy_mwh: float,
    charge_mw: float,
    discharge_mw: float,
    battery: BatterySpec,
) -> float:
    energy_added_mwh = charge_mw * INTERVAL_HOURS * battery.charge_efficiency
    energy_removed_mwh = discharge_mw * INTERVAL_HOURS / battery.discharge_efficiency

    return start_energy_mwh + energy_added_mwh - energy_removed_mwh


def calculate_interval_profit_gbp(
    interval: PriceInterval,
    market_1_net_power_mw: float,
    market_2_net_power_mw: float,
) -> float:
    market_1_energy_mwh = market_1_net_power_mw * INTERVAL_HOURS
    market_2_energy_mwh = market_2_net_power_mw * INTERVAL_HOURS

    return (
        market_1_energy_mwh * interval.market_1_gbp_per_mwh
        + market_2_energy_mwh * interval.market_2_gbp_per_mwh
    )

def build_objective(
    intervals: list[PriceInterval],
) -> np.ndarray:
    costs = np.zeros((len(intervals), VARIABLES_PER_INTERVAL))
    
    for index, interval in enumerate(intervals):
        market_1_cost = interval.market_1_gbp_per_mwh * INTERVAL_HOURS
        market_2_cost = interval.market_2_gbp_per_mwh * INTERVAL_HOURS
        
        costs[index, CHARGE_M1] = market_1_cost
        costs[index, CHARGE_M2] = market_2_cost
        costs[index, DISCHARGE_M1] = -market_1_cost
        costs[index, DISCHARGE_M2] = -market_2_cost
        
    return costs.ravel()

def build_variable_limits(
    interval_count: int,
    battery: BatterySpec,
    *,
    enable_market_1: bool = True,
    enable_market_2: bool = True,
) -> tuple[Bounds, np.ndarray]:
    if interval_count < 1:
        raise ValueError("At least one interval is required")
    
    lower = np.zeros((interval_count, VARIABLES_PER_INTERVAL))
    upper = np.zeros_like(lower)
    integrality = np.zeros(lower.shape, dtype=int)
    
    upper[:, CHARGE_M1] = battery.max_charge_mw
    upper[:, CHARGE_M2] = battery.max_charge_mw
    upper[:, DISCHARGE_M1] = battery.max_discharge_mw
    upper[:, DISCHARGE_M2] = battery.max_discharge_mw
    upper[:, END_ENERGY] = battery.capacity_mwh
    upper[:, CHARGE_MODE] = 1.0
    
    if not enable_market_1:
        upper[:, [CHARGE_M1, DISCHARGE_M1]] = 0.0
    if not enable_market_2:
        upper[:, [CHARGE_M2, DISCHARGE_M2]] = 0.0
    
    integrality[:, CHARGE_MODE] = 1
    
    upper[-1, END_ENERGY] = 0.0
    
    return Bounds(lb=lower.ravel(), ub=upper.ravel()), integrality.ravel()

def build_power_constraints(
    interval_count: int,
    battery: BatterySpec,
) -> LinearConstraint:
    coefficients = lil_matrix(
        (2 * interval_count, VARIABLES_PER_INTERVAL * interval_count),
    )
    upper = np.zeros(2*interval_count)
    
    for index in range(interval_count):
        offset = index * VARIABLES_PER_INTERVAL
        charge_row = 2 * index
        discharge_row = charge_row + 1
        
        coefficients[charge_row, offset + CHARGE_M1] = 1.0
        coefficients[charge_row, offset + CHARGE_M2] = 1.0
        coefficients[charge_row, offset + CHARGE_MODE] = -battery.max_charge_mw
        
        coefficients[discharge_row, offset + DISCHARGE_M1] = 1.0
        coefficients[discharge_row, offset + DISCHARGE_M2] = 1.0
        coefficients[discharge_row, offset + CHARGE_MODE] = battery.max_discharge_mw
        upper[discharge_row] = battery.max_discharge_mw
    
    return LinearConstraint(coefficients.tocsr(), lb=-np.inf, ub=upper)

def build_energy_balance_constraints(
    interval_count: int,
    battery: BatterySpec,
) -> LinearConstraint:
    coefficients = lil_matrix(
        (interval_count, VARIABLES_PER_INTERVAL * interval_count),
    )
    charge_factor = INTERVAL_HOURS * battery.charge_efficiency
    discharge_factor = INTERVAL_HOURS / battery.discharge_efficiency
    
    for index in range(interval_count):
        offset = index * VARIABLES_PER_INTERVAL
        
        coefficients[index, offset + END_ENERGY] = 1.0
        coefficients[index, offset + CHARGE_M1] = -charge_factor
        coefficients[index, offset + CHARGE_M2] = -charge_factor
        coefficients[index, offset + DISCHARGE_M1] = discharge_factor
        coefficients[index, offset + DISCHARGE_M2] = discharge_factor
        
        if index > 0:
            previous_offset = offset - VARIABLES_PER_INTERVAL
            coefficients[index, previous_offset + END_ENERGY] = -1.0
        
    return LinearConstraint(coefficients.tocsr(), lb=0.0, ub=0.0)

def build_hourly_market_constraints(interval_count: int) -> LinearConstraint:
    if interval_count < 2 or interval_count % 2 != 0:
        raise ValueError("Market 2 requires complete hours of half-hour intervals.")
    
    coefficients = lil_matrix(
        (interval_count, VARIABLES_PER_INTERVAL * interval_count),
    )
    
    for first_interval in range(0, interval_count, 2):
        first_offset = first_interval * VARIABLES_PER_INTERVAL
        second_offset = first_offset + VARIABLES_PER_INTERVAL
        
        charge_row = first_interval
        discharge_row = first_interval + 1
        
        coefficients[charge_row, first_offset + CHARGE_M2] = 1.0
        coefficients[charge_row, second_offset + CHARGE_M2] = -1.0
        
        coefficients[discharge_row, first_offset + DISCHARGE_M2] = 1.0
        coefficients[discharge_row, second_offset + DISCHARGE_M2] = -1.0
        
    return LinearConstraint(coefficients.tocsr(), lb=0.0, ub=0.0)

def optimize_dispatch(
    intervals: list[PriceInterval],
    battery: BatterySpec,
    *,
    enable_market_1: bool = True,
    enable_market_2: bool = True,
) -> tuple[np.ndarray, float]:
    interval_count = len(intervals)
    bounds, integrality = build_variable_limits(interval_count, battery, enable_market_1=enable_market_1, enable_market_2=enable_market_2)
    
    result = milp(
        c=build_objective(intervals),
        integrality=integrality,
        bounds=bounds, constraints=[
            build_power_constraints(interval_count, battery),
            build_energy_balance_constraints(interval_count, battery),
            build_hourly_market_constraints(interval_count)
        ]
    )
    
    if not result.success:
        raise RuntimeError(f"Dispatch optimization failed: {result.message}")
    
    dispatch = result.x.reshape(interval_count, VARIABLES_PER_INTERVAL)
    total_profit_gbp= -float(result.fun)
    
    return dispatch, total_profit_gbp

if __name__ == "__main__":
    battery = BatterySpec(
        max_charge_mw=2.0,
        max_discharge_mw=2.0,
        capacity_mwh=4.0,
        charge_efficiency=0.95,
        discharge_efficiency=0.95,
    )

    after_charging = calculate_end_energy_mwh(0.0, 2.0, 0.0, battery)
    after_discharging = calculate_end_energy_mwh(2.0, 0.0, 2.0, battery)

    assert isclose(after_charging, 0.95)
    assert isclose(after_discharging, 18 / 19)

    print(f"After charging: {after_charging:.3f} MWh")
    print(f"After discharging: {after_discharging:.3f} MWh")

    interval = PriceInterval(
        start=datetime(2018, 1, 1),
        market_1_gbp_per_mwh=50.0,
        market_2_gbp_per_mwh=-20.0,
    )

    profit_from_sale = calculate_interval_profit_gbp(interval, 2.0, 0.0)
    profit_from_purchase = calculate_interval_profit_gbp(interval, 0.0, -2.0)

    assert isclose(profit_from_sale, 50.0)
    assert isclose(profit_from_purchase, 20.0)

    print(f"Sale profit: {profit_from_sale:.2f} GBP")
    print(f"Purchase at negative price: {profit_from_purchase:.2f} GBP")
    
    energy_balance = LinearConstraint(
        [[
            INTERVAL_HOURS * battery.charge_efficiency,
            -INTERVAL_HOURS / battery.discharge_efficiency,
        ]],
        lb=0.0,
        ub=0.0
    )
    
    result = milp(
        c=[50.0 * INTERVAL_HOURS, -100.0 * INTERVAL_HOURS],
        bounds=Bounds(
            lb=[0.0,0.0],
            ub=[battery.max_charge_mw, battery.max_discharge_mw],
        ),
        constraints=[energy_balance],
    )
    
    if not result.success:
        raise RuntimeError(f"Optimization failed: {result.message}")
    
    charge_mw, discharge_mw = result.x
    profit_gbp = -result.fun
    
    assert isclose(charge_mw, 2.0)
    assert isclose(discharge_mw, 1.805)
    assert isclose(profit_gbp, 40.25)
    
    print(f"Optimal charging power: {charge_mw:.3f} MW")
    print(f"Optimal discharging power: {discharge_mw:.3f} MW")
    print(f"Optimal profit: {profit_gbp:.2f} GBP")
    
    objetive = build_objective([interval])
    
    np.testing.assert_allclose(
        objetive,
        [25.0, -10.0, -25.0, 10.0, 0.0, 0.0],
    )
    print(f"Objective function coefficients: {objetive.tolist()}")
    
    bounds, integrality = build_variable_limits(2, battery)
    
    np.testing.assert_allclose(
        bounds.ub.reshape(2, VARIABLES_PER_INTERVAL),
        [
            [2.0, 2.0, 2.0, 2.0, 4.0, 1.0],
            [2.0, 2.0, 2.0, 2.0, 0.0, 1.0],
        ]
    )
    
    np.testing.assert_array_equal(
        integrality,
        [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1],
    )
    
    print("Variable limits verified.")
    
    power_constraints = build_power_constraints(1, battery)
    
    shared_charge = [1.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    excessive_charge = [1.5, 1.0, 0.0, 0.0, 0.0, 1.0]
    mixed_charge = [1.0, 0.0, 0.0, 1.0, 1.0, 1.0]
    
    assert np.all(power_constraints.A @ shared_charge <= power_constraints.ub)
    assert np.any(power_constraints.A @ excessive_charge > power_constraints.ub)
    assert np.any(power_constraints.A @ mixed_charge > power_constraints.ub)
    
    print("Power constraints verified.")
    
    energy_constraints = build_energy_balance_constraints(2, battery)
    dispatch = np.array([
        [2.0, 0.0, 0.0, 0.0, 0.95, 1.0],
        [0.0, 0.0,1.805, 0.0, 0.0, 0.0]
    ])
    
    np.testing.assert_allclose(
        energy_constraints.A @ dispatch.ravel(),
        [0.0, 0.0],
        atol=1e-9
    )
    
    print("Energy balance verified.")
    
    hourly_constraints = build_hourly_market_constraints(2)
    
    dispatch = np.zeros((2, VARIABLES_PER_INTERVAL))
    dispatch[:, CHARGE_M2] = [1.0, 1.0]
    dispatch[:, CHARGE_M1] = [0.0, 0.5]
    
    np.testing.assert_allclose(
        hourly_constraints.A @ dispatch.ravel(),
        [0.0, 0.0],
    )
    
    dispatch[1, CHARGE_M2] = 0.5
    
    np.testing.assert_allclose(
        hourly_constraints.A @ dispatch.ravel(),
        [0.5, 0.0]
    )
    
    print("Hourly Market 2 commitment verified.")
    
    test_intervals = [
        PriceInterval(
            start=datetime(2018, 1, 1, 0, 0),
            market_1_gbp_per_mwh=50.0,
            market_2_gbp_per_mwh=75.0,
        ),
        PriceInterval(
            start=datetime(2018, 1, 1, 0, 30),
            market_1_gbp_per_mwh=100.0,
            market_2_gbp_per_mwh=75.0,
        ),
    ]
    
    dispatch, total_profit_gbp = optimize_dispatch(test_intervals, battery)
    
    np.testing.assert_allclose(
        dispatch[:, [CHARGE_M1, CHARGE_M2, DISCHARGE_M1, DISCHARGE_M2, END_ENERGY]],
        [
            [2.0, 0.0, 0.0, 0.0, 0.95],
            [0.0, 0.0, 1.805, 0.0, 0.0],
        ],
        atol=1e-8
    )
    assert isclose(total_profit_gbp, 40.25)
    
    print(f"Integrated dispatch profit: {total_profit_gbp:.2f} GBP")
    
    data_dir = Path("data") / "raw"
    weekly_battery = read_battery_spec(data_dir / "Attachment 1.xlsx")
    weekly_intervals = read_market_prices(data_dir / "Attachment 2.xlsx",
                                          start=datetime(2018, 1, 1),
                                          end=datetime(2018, 1, 8))
    
    weekly_dispatch, weekly_profit_gbp = optimize_dispatch(weekly_intervals, weekly_battery)
    
    profit_from_dispatch_gbp = sum(
        calculate_interval_profit_gbp(interval, row[DISCHARGE_M1] - row[CHARGE_M1], row[DISCHARGE_M2] - row[CHARGE_M2]
                                      ) for interval, row in zip(weekly_intervals, weekly_dispatch, strict=True))
    
    assert isclose(weekly_profit_gbp, profit_from_dispatch_gbp, abs_tol=1e-8)
    assert isclose(weekly_dispatch[-1, END_ENERGY], 0.0, abs_tol=1e-6)
    
    print(f"Weekly intervals: {len(weekly_intervals)}")
    print(f"Weekly profit (both markets): {weekly_profit_gbp:.2f} GBP")
    print(f"Final stored energy: {weekly_dispatch[-1, END_ENERGY]:.3f} MWh")
    
    _, market_1_profit_gbp = optimize_dispatch(weekly_intervals, weekly_battery, enable_market_2=False)
    _, market_2_profit_gbp = optimize_dispatch(weekly_intervals, weekly_battery, enable_market_1=False)
    
    best_single_market_profit_gbp = max(market_1_profit_gbp, market_2_profit_gbp)
    uplift_gbp = weekly_profit_gbp - best_single_market_profit_gbp
    
    print(f"Weekly profit (market 1 only): {market_1_profit_gbp:.2f} GBP")
    print(f"Weekly profit (market 2 only): {market_2_profit_gbp:.2f} GBP")
    print(f"Uplift over the best single market: {uplift_gbp:.2f} GBP")