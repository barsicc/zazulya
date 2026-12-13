"""Reproduce the narrow Chapter 05–07 checks from the 3A review."""
from math import isclose, log, sqrt


def check(actual, expected):
    assert isclose(actual, expected, rel_tol=1e-6), (actual, expected)


# Independent synthetic instrument inputs. Calibrate stress and then fit the line.
speed_low = 300 * 1.703
speed_high = 600 * 1.703
theta_low, theta_high = 40, 60
for scale, expected_pv, expected_yp in (
    (0.511, 20.00391466, 10.22),
    (0.4788025898, 18.74349637, 9.576051796),
):
    tau_low, tau_high = theta_low * scale, theta_high * scale
    slope = (tau_high - tau_low) / (speed_high - speed_low)
    intercept = tau_low - slope * speed_low
    check(slope * 1000, expected_pv)
    check(intercept, expected_yp)
    check((intercept + slope * speed_high) / scale, theta_high)

# Independent BOR-6966 spring #2 convention. The viscosity and stress scales
# imply 300 per second interval for 300 rpm; FANN's R1/B1 is a different scale.
check(0.3 / (0.001 * (600 - 300)), 1.0)

# Bare filter resistance produces a different early-time limit.
area, permeability, viscosity = 0.0045, 1.5e-17, 0.001
pressure, beta, h0 = 689476.0, 0.4, 0.001
time = 1800.0
h = sqrt(h0 * h0 + 2 * beta * permeability * pressure * time / viscosity)
volume = area * (h - h0) / beta
stationary_equation = viscosity * (h * h - h0 * h0) / (
    2 * beta * permeability * pressure
)
check(stationary_equation, time)
check(volume * 1e6, 33.598829583)
check(area * h0 / beta * 1e6, 11.25)

# Invert the ideal zero-intercept result in two independent volume units.
vol_water, vol_cake = 10e-6, 9e-6
cake_thickness = vol_cake / area
k_from_volume = vol_water * vol_cake * viscosity / (2 * time * pressure * area**2)
k_from_thickness = vol_water * cake_thickness * viscosity / (
    2 * time * pressure * area
)
check(k_from_volume, k_from_thickness)
check(k_from_volume * 1e18, 1.790588215)
check(1.99 * 10 * 9 / (k_from_volume * 1e18), 100.0229969)

# A pressure exponent fitted to the total differs from the exponent of an
# increment in the presence of a positive constant early intercept.
q0, increment, local_exponent = 2.0, 6.0, 0.5
small_log_pressure_change = 1e-5
numerical_log_slope = (
    log(q0 + increment * 1.00001000005**local_exponent)
    - log(q0 + increment * 0.99999000005**local_exponent)
) / (2 * small_log_pressure_change)
check(numerical_log_slope, local_exponent * increment / (q0 + increment))

# Tab. 6 of LEC PDF 278. API area and time values from LEC PDF 250.
for api_volume, printed_c in [(10.1, 7.2e4), (10.5, 6.7e4), (0.2, 1.8e8), (4.1, 4.4e5)]:
    derived_c = 2 * 1800 * (45 / api_volume) ** 2
    assert abs(derived_c / printed_c - 1) < 0.025

# Equal-volume dilution of a sample that contained 10% gas before degassing.
check(2 * (0.9 * 1.4 + 1.0) / 1.9 - 1.0, 1.378947368)
check(100 * (250 - 245) / 50, 10.0)

print("A2 instrument, filtration and sample balance checks passed")
