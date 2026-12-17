from parc_ferme.bench import traction


def test_traction_bench_holds_the_rear_axle_to_its_grip_on_the_synthetic_circuit():
    result = traction.run()
    assert result["passes"]
    assert result["readback_max_ratio"] <= 1 + 1e-9 and result["binding_segments"] > 0
    assert result["point_mass_max_ratio"] > 1.2
    low, high = result["crossover_kph"].values()
    assert low < high
