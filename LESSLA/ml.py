
import numpy as np

WOOD_ANDERSON = {
    "poles": [
        (-6.283 + 4.7124j),
        (-6.283 - 4.7124j)
    ],
    "zeros": [0j],
    "gain": 1.0,
    "sensitivity": 2080.0
}

def get_amplitude(
    trace,
    inventory,
    start_time=None,
    end_time=None
):

    tr = trace.copy()

    if start_time is not None and end_time is not None:

        t0 = tr.stats.starttime + float(start_time)
        t1 = tr.stats.starttime + float(end_time)

        try:
            tr.trim(t0, t1)
        except Exception:
            return np.nan

    if len(tr.data) == 0:
        return np.nan

    try:


        forced_inventory = inventory.copy()

        for net in forced_inventory:
            for sta in net:
                for cha in sta:
                    cha.start_date = None
                    cha.end_date = None


        tr.remove_response(
            inventory=forced_inventory,
            output="VEL",
            pre_filt=(0.005, 0.01, 20, 25),
            water_level=60
        )


        tr.simulate(
            paz_simulate=WOOD_ANDERSON
        )

    except Exception as e:

        print(f"[ML] Response removal failed: {e}")
        return np.nan

    A_mm = np.max(np.abs(tr.data)) * 1000.0

    return float(A_mm)

def getMl(A_mm, distance_km, depth_km=10.0):

    if (
        A_mm is None
        or not np.isfinite(A_mm)
        or A_mm <= 0
        or distance_km is None
        or not np.isfinite(distance_km)
        or distance_km <= 0
    ):
        return np.nan

    R = np.sqrt(distance_km**2 + depth_km**2)

    Ml = (
        np.log10(A_mm)
        + 1.110 * np.log10(R / 100.0)
        + 0.00189 * (R - 100.0)
        + 3.0
    )

    return float(Ml)


def getMl_from_trace(
    trace,
    distance_km,
    depth_km=15.0,
    start_time=None,
    end_time=None,
):

    A_mm = get_amplitude(
        trace,
        start_time=start_time,
        end_time=end_time,
    )

    return getMl(
        A_mm=A_mm,
        distance_km=distance_km,
        depth_km=depth_km,
    )