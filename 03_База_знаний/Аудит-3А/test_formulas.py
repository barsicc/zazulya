"""Численные контрпроверки этапа 3А. Запуск python3 test_formulas.py -v."""

import math
import unittest

G = 9.80665


class MathematicalAudit(unittest.TestCase):
    def test_osmotic_sign_m10(self):
        rt = 8.314462618 * 297.15
        pressure = -rt * math.log(0.80 / 0.90) / 18e-6
        self.assertAlmostEqual(pressure / 1e6, 16.17, places=2)
        self.assertAlmostEqual(18e-6 * pressure + rt * math.log(0.80 / 0.90), 0)

    def test_fann_two_calibrations_m13(self):
        shear_span = 300 * 1.703
        physical_slope = 20 * (0.001 * shear_span) / shear_span
        report_converted_slope = 20 * 0.4788025898 / shear_span
        self.assertAlmostEqual(physical_slope, 0.020)
        self.assertAlmostEqual(report_converted_slope * 1e3, 18.743, places=3)
        self.assertAlmostEqual((2 * 40 - 60) * 0.4788025898, 9.576, places=3)

    def test_alkalinity_is_underdetermined_m21(self):
        def endpoints(oh, carbonate, bicarbonate):
            return oh + carbonate / 2, oh + carbonate + bicarbonate

        self.assertEqual(endpoints(0, 4, 1), (2, 5))
        self.assertEqual(endpoints(1, 2, 2), (2, 5))

    def test_filter_cake_from_two_geometries_m38(self):
        area = 45e-4
        time, pressure = 1800, 100 * 6894.757293168
        filtrate, thickness, viscosity = 10e-6, 2e-3, 1.1e-3
        cake = thickness * area
        permeability = (filtrate / area) * thickness * viscosity / (2 * time * pressure)
        predicted = area * math.sqrt(2 * permeability * pressure * time / (viscosity * cake / filtrate))
        self.assertAlmostEqual(predicted / filtrate, 1)
        self.assertAlmostEqual(permeability / (10 * 9 * 1.1) / 1e-18, 0.0198954, places=7)
        self.assertAlmostEqual(permeability / (10 * 2 * 1.1) / 1e-18, 0.0895295, places=7)

    def test_prokop_reference_pressure_m39(self):
        exponent, ceiling = 0.35, 40_000
        reference_pressure, permeability, viscosity, thickness = 7000, 4e-18, 1.5e-3, 0.002
        # Интегрирование после замены p = ceiling*u**2 сглаживает нижнюю границу.
        points = 20_000
        positions = ((i + 0.5) / points for i in range(points))
        integral = sum(
            permeability * (ceiling * u**2 / reference_pressure) ** -exponent * 2 * ceiling * u
            for u in positions
        ) / points
        flux = integral / (viscosity * thickness)
        predicted = permeability * reference_pressure**exponent * ceiling**(1 - exponent)
        predicted /= viscosity * thickness * (1 - exponent)
        self.assertAlmostEqual(flux / predicted, 1, places=6)

    def test_downhole_table_only_sets_calibration_m40(self):
        area, time = 45, 1800
        for volume, reported in [(10.1, 7.2e4), (10.5, 6.7e4), (0.2, 1.8e8), (4.1, 4.4e5), (4.1, 4.1e5)]:
            c = (volume / area) ** 2 / time
            self.assertLess(abs(2 / c / reported - 1), 0.06)
        area, c, reset_rate = 0.05, 2e-8, 4.0
        complete_reset = area * math.sqrt(c / reset_rate) * reset_rate
        reconstruction = area * math.sqrt(c * reset_rate / 2)
        self.assertAlmostEqual(complete_reset / reconstruction, math.sqrt(2))

    def test_stokes_force_balances_effective_weight_m51(self):
        diameter, density_contrast, viscosity = 60e-6, 1600, 0.020
        weight = math.pi / 6 * diameter**3 * density_contrast * G
        velocity = weight / (3 * math.pi * viscosity * diameter)
        self.assertAlmostEqual(velocity * 1000, 0.157, places=3)
        self.assertLess(1000 * velocity * diameter / viscosity, 0.001)
        equal_mass_diameter = diameter * (2600 / 4200) ** (1 / 3)
        self.assertGreater(equal_mass_diameter**2 * 3200 / (diameter**2 * 1600), 1.4)

    def test_annular_area_has_linear_thin_gap_limit_m54(self):
        outer, inner, length = 0.216, 0.178, 1000
        correct = math.pi / 4 * (outer**2 - inner**2) * length
        wrong = math.pi / 4 * (outer - inner) ** 2 * length
        self.assertAlmostEqual(correct, 11.7589813)
        self.assertAlmostEqual(correct / wrong, (outer + inner) / (outer - inner))
        self.assertAlmostEqual(math.pi * (outer + inner) / 2 * (outer - inner) / 2 * length, correct)

    def test_weighting_fixed_initial_and_final_m61(self):
        volume, initial, target, barite, water = 159, 1678, 1917, 4194, 1000
        for moisture in [0, 0.05, 0.15]:
            specific_volume = (1 - moisture) / barite + moisture / water
            added_mass = volume * (target - initial) / (1 - target * specific_volume)
            if moisture == 0:
                self.assertAlmostEqual(added_mass, 69993.94, places=2)
            dry = added_mass * (1 - moisture)
            liquid = added_mass * moisture
            final = volume + dry / barite + liquid / water
            self.assertAlmostEqual((initial * volume + added_mass) / final, target)
            replacement_mass = volume * (target - initial) / (1 - initial * specific_volume)
            remaining = volume - replacement_mass * specific_volume
            self.assertAlmostEqual((initial * remaining + replacement_mass) / volume, target)
            self.assertGreater(added_mass, replacement_mass)

    def test_retort_reconstruction_m65(self):
        chloride = 50_000
        brine_density = 1000 * (1 + 1.166e-6 * chloride - 8.375e-13 * chloride**2 + 1.338e-18 * chloride**3)
        water_mass, salt_per_brine_volume = 630, 1.6488 * chloride / 1000
        brine = water_mass / (brine_density - salt_per_brine_volume)
        oil, oil_density, heavy_density, light_density = 0.05, 839, 4194, 2600
        mineral = 1 - brine - oil
        heavy = (1918 - brine * brine_density - oil * oil_density - mineral * light_density)
        heavy /= heavy_density - light_density
        light = mineral - heavy
        self.assertAlmostEqual(100 * brine, 64.6861, places=4)
        self.assertAlmostEqual(100 * heavy, 25.3803, places=4)
        self.assertAlmostEqual(100 * light, 4.9335, places=4)
        mass = water_mass + brine * salt_per_brine_volume + oil * oil_density
        self.assertAlmostEqual(mass + heavy * heavy_density + light * light_density, 1918)

    def test_mbt_ambiguity_m66(self):
        mbt, light = 71, 4.9
        reported, calculated = 39.1, 2.968 * mbt / light
        self.assertAlmostEqual(calculated, 43.00571429)
        self.assertAlmostEqual(reported * light / mbt, 2.69845, places=5)
        bentonite = light * (calculated - 10) / (65 - 10)
        self.assertAlmostEqual((bentonite * 65 + (light - bentonite) * 10) / light, calculated)

    def test_power_law_two_point_fit_m69(self):
        for shear_1, shear_2 in [(5.11, 511), (511, 1022)]:
            n, k = 0.64, 0.29
            stress_1, stress_2 = k * shear_1**n, k * shear_2**n
            n_fit = math.log(stress_2 / stress_1) / math.log(shear_2 / shear_1)
            self.assertAlmostEqual(n_fit, n)
            self.assertAlmostEqual(stress_2 / shear_2**n_fit, k)
            self.assertAlmostEqual(math.log(3 * stress_2 / (3 * stress_1)) / math.log(shear_2 / shear_1), n)
            self.assertAlmostEqual(3 * stress_2 / shear_2**n_fit, 3 * k)

    def test_slit_profile_and_critical_inversion_m72_m74(self):
        n, k, density, diameter = 0.63, 0.43, 1250, 0.038
        chi = (2 * n + 1) / (3 * n)
        lower = 3470 - 1370 * n
        velocity = (lower * k * chi**n * (12 / diameter)**(n - 1) / (density * diameter))**(1 / (2 - n))
        wall_rate = chi * 12 * velocity / diameter
        wall_stress = k * wall_rate**n
        self.assertAlmostEqual(12 * density * velocity**2 / wall_stress, lower)
        a = diameter / 4
        # Щель ±a. Интеграл скорости, восстановленной из линейного профиля
        # напряжения, даёт среднюю скорость независимо от инверсии Re.
        points = 5000
        positions = ((i + 0.5) * a / points for i in range(points))
        integral = sum(a * n / (n + 1) * wall_rate * (1 - (y / a)**(1 + 1 / n)) for y in positions)
        self.assertAlmostEqual(integral / points / velocity, 1, places=7)

    def test_transition_matches_separate_fanning_endpoints_m75(self):
        n = 0.6
        lower, upper = 3470 - 1370 * n, 4270 - 1370 * n
        a, b = (math.log10(n) + 3.93) / 50, (1.75 - math.log10(n)) / 7
        for coefficient in [16, 24]:
            def interpolate(reynolds):
                fraction = (reynolds - lower) / (upper - lower)
                return (1 - fraction) * coefficient / lower + fraction * a / upper**b

            self.assertAlmostEqual(interpolate(lower), coefficient / lower)
            self.assertAlmostEqual(interpolate(upper), a / upper**b)
        self.assertAlmostEqual((16 / lower) / (24 / lower), 2 / 3)

    def test_fanning_darcy_and_interval_ecd_m76_m77(self):
        density, viscosity, flow = 1200, 0.11, 0.014
        inner, outer, length = 0.178, 0.216, 1000
        diameter = outer - inner
        velocity = flow / (math.pi / 4 * (outer**2 - inner**2))
        reynolds = density * velocity * diameter / viscosity
        fanning = 24 / reynolds
        pressure = 2 * fanning * density * velocity**2 * length / diameter
        self.assertAlmostEqual(pressure, 12 * viscosity * velocity * length / (diameter / 2)**2)
        self.assertAlmostEqual(pressure, 4 * fanning * (length / diameter) * density * velocity**2 / 2)
        self.assertAlmostEqual(density + pressure / (G * length), 1643.91967, places=5)
        upper, lower, pump_only = 0.5e6, 0.3e6, 2e6
        shallow = density + upper / (G * 500)
        deep = density + (upper + lower) / (G * 800)
        self.assertAlmostEqual(shallow, 1301.9716213)
        self.assertAlmostEqual(deep, 1301.9716213)
        self.assertGreater(density + (upper + lower + pump_only) / (G * 800), 1550)

    def test_parallel_nozzles_m78(self):
        def pressure_for(total_flow, density, sizes, coefficients):
            effective_area = sum(c * math.pi * d**2 / 4 for d, c in zip(sizes, coefficients))
            return density / 2 * (total_flow / effective_area) ** 2

        pressure = pressure_for(0.030, 1200, [0.012] * 3, [0.95] * 3)
        self.assertAlmostEqual(pressure / 1e6, 5.198, places=3)
        self.assertAlmostEqual(pressure / pressure_for(0.030, 1200, [0.024] * 3, [0.95] * 3), 16)
        sizes, coefficients = [0.011, 0.014], [0.95, 0.89]
        pressure = pressure_for(0.030, 1200, sizes, coefficients)
        flows = [c * math.pi * d**2 / 4 * math.sqrt(2 * pressure / 1200) for d, c in zip(sizes, coefficients)]
        self.assertAlmostEqual(sum(flows), 0.030)

    def test_displacement_and_gel_force_m79(self):
        outer, inner, length, velocity = 0.216, 0.178, 1000, 0.5
        area = math.pi / 4 * (outer**2 - inner**2)
        displaced = velocity * math.pi * inner**2 / 4
        self.assertAlmostEqual(displaced / area, velocity * inner**2 / (outer**2 - inner**2))
        stress = 10 * 0.4788025898
        wetted_perimeter = math.pi * (outer + inner)
        pressure = stress * wetted_perimeter * length / area
        self.assertAlmostEqual(pressure, 4 * stress * length / (outer - inner))
        self.assertAlmostEqual(pressure / 1e6, 0.5040, places=4)

    def test_total_solids_includes_old_weighting_material_m85(self):
        initial_volume, barite_added = 0.6, 0.07
        clay, old_barite = initial_volume * 0.08, initial_volume * 0.04
        water = 1 - clay - old_barite - barite_added
        actual = clay + old_barite + barite_added
        self.assertAlmostEqual(actual, 0.142)
        self.assertAlmostEqual(clay + barite_added, 0.118)
        self.assertAlmostEqual(2600 * clay + 4194 * (old_barite + barite_added) + 1000 * water, 1377.036)


    def test_particle_area_from_conserved_volume_chapter_13(self):
        cube_edge = 40
        plate_width, plate_thickness = 1, 0.0001
        volume = cube_edge**3
        plate_count = volume / (plate_width**2 * plate_thickness)
        individual_area = 2 * plate_width**2 + 4 * plate_width * plate_thickness
        area_by_count = plate_count * individual_area
        area_by_ratio = 2 * volume * (1 / plate_thickness + 2 / plate_width)
        self.assertAlmostEqual(area_by_count, area_by_ratio, places=5)
        self.assertAlmostEqual(area_by_count / (6 * cube_edge**2), 133_360)

    def test_literal_permeability_unit_conversion_chapter_18(self):
        # The calculation checks SI only. It cannot establish the historical scale.
        distilled_m2 = 2 * (1e-9)**2
        formation_water_m2 = 0.02 * (1e-6)**2
        self.assertAlmostEqual(distilled_m2 / (1e-6)**2, 2e-6, places=15)
        self.assertAlmostEqual(formation_water_m2 / distilled_m2, 10_000)


if __name__ == "__main__":
    unittest.main()
